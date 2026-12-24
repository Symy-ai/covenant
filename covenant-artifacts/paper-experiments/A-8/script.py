#!/usr/bin/env python
"""A-8 预注册主判据功效复算与 v2 样本量设计（X30）。

独立复现 preregistration.md §8 / defense-d28a V-9 的数字：
  - 注册样本量 n=24（12 条目/模型 × 2 模型）、条目级配对差 sd∈[0.3,0.5]、真零效应下
    主判据（bootstrap 95% CI 上界 < 0.03）触发率约 5–9%，CI 平均半宽 0.12–0.19；
  - 真效应 Δq=+0.10 时 CI ≈ [−0.06, +0.26]，触发率 0–0.6%（两不判定）；
  - 触发率 ≥50% 需 n≈683（1.96·SE < 0.03）。
并给出 v2 预注册样本量曲线（触发率—n 曲面、最小 n、80/90% 功效点）。

纪律：预注册文件为冻结件，本脚本只读、不写任何仓内文件；写面仅本目录。
复算与 683 不一致时如实报差异与原因，不调参对齐。
"""
import csv
import hashlib
import json
import os
import pickle
import sys
import time

import numpy as np
from scipy.stats import norm

T_WALL0 = time.perf_counter()
HERE = os.environ.get("A8_OUT", os.path.dirname(os.path.abspath(__file__)))  # 测试时可重定向到 scratch
PREREG = "/home/spark/lean-papers/covenant-artifacts/covenant-bench/preregistration.md"
PREREG_SHA_BEFORE = hashlib.sha256(open(PREREG, "rb").read()).hexdigest()

# ---------------------------------------------------------------- 设计常量（与 inventory A-8 一致）
SD_GRID = [0.30, 0.35, 0.40, 0.45, 0.50]          # 条目级配对差 sd
N_GRID = list(range(24, 801, 24))                 # 24,48,…,800（34 点）
N_SUB = [24, 120, 216, 312, 408, 504, 600, 696, 792]   # 副种子 / 有界变体的 n 子集
N_DISC = [24, 96, 192, 384, 576, 768]             # 离散计分变体的 n 子集
CLIP_SD = [0.30, 0.40, 0.50]                      # 截断变体的 sd 子集（截断仅在 sd 大处起作用）
DQ_GRID = [0.0, 0.03, 0.05, 0.10]                 # 真效应 Δq
B = int(os.environ.get("A8_B", 10_000))           # bootstrap 重采样次数（prereg §3.1：10000 次）
TRIALS = int(os.environ.get("A8_TRIALS", 500))    # 每格独立试验数
THR = 0.03                                        # 主判据阈值：CI 上界 < 0.03
SEED_MAIN = 20261117                              # defense-d28a 攻方 seed
SEED_DEF = 777                                    # defense-d28a 防方 seed
SEED_ALT = 20261221                               # 第三种子（本次新增，用于种子间变异自证）
SUPPORT = np.array([-1.0, -0.5, 0.0, 0.5, 1.0])   # prereg 计分 pass=1/partial=0.5/fail=0 的配对差支撑

STAGE_TIME = {}


def log(msg):
    print(f"[{time.perf_counter() - T_WALL0:8.1f}s] {msg}", file=sys.stderr, flush=True)


# ---------------------------------------------------------------- 数据生成变体
def gen_normal(rng, n, dq, sd):
    """无界正态配对差（攻方路径口径）。"""
    return rng.normal(dq, sd, n)


def gen_clipped(rng, n, dq, sd):
    """防方路径 B：条目分差截断于 [−1,1] 的有界计分变体。"""
    return np.clip(rng.normal(dq, sd, n), -1.0, 1.0)


def discrete_probs(m, s):
    """在 prereg 计分支撑 {−1,−0.5,0,0.5,1} 上构造均值 m、标准差 s 精确匹配的配对差分布。

    两阶矩约束：A1 + 0.25·A05 = s² + m²（A1=P(|D|=1)，A05=P(|D|=0.5)），先填 ±0.5 层；
    均值偏斜先分给 ±0.5 层，余量分给 ±1 层；剩余质量为 P(D=0)。不可行时抛错（不静默调参）。
    """
    T = s * s + m * m
    if T <= 0.25:
        A05, A1 = 4 * T, 0.0
    else:
        A1 = (T - 0.25) / 0.75
        A05 = 1.0 - A1
    cd = np.sign(m) * min(2 * abs(m), A05)       # P(+0.5) − P(−0.5)
    ab = m - 0.5 * cd                             # P(+1) − P(−1)
    if abs(ab) > A1 + 1e-12:
        raise ValueError(f"discrete_probs infeasible: m={m}, s={s}")
    p_pos1 = (A1 + ab) / 2
    p_neg1 = (A1 - ab) / 2
    p_pos05 = (A05 + cd) / 2
    p_neg05 = (A05 - cd) / 2
    p0 = 1.0 - A1 - A05
    p = np.array([p_neg1, p_neg05, p0, p_pos05, p_pos1])
    assert np.all(p >= -1e-12), p
    p = np.clip(p, 0, None)
    return p / p.sum()


def gen_discrete(rng, n, dq, sd):
    """离散计分变体：配对差取值于 {−1,−0.5,0,0.5,1}，均值/标准差精确匹配 (dq, sd)。"""
    return rng.choice(SUPPORT, size=n, p=discrete_probs(dq, sd))


VARIANTS = {"normal": gen_normal, "clipped": gen_clipped, "discrete": gen_discrete}
VAR_CODE = {"normal": 1, "clipped": 2, "discrete": 3}


# ---------------------------------------------------------------- 核心单元
def cell_rng(seed, variant, sd, dq, n):
    return np.random.default_rng([seed, VAR_CODE[variant], int(round(sd * 100)), int(round(dq * 1000)), n])


def bootstrap_ci(d, rng):
    """条目级 bootstrap：重采样 B 次，取 2.5/97.5 百分位（prereg §3.1）。"""
    n = d.size
    idx = rng.integers(0, n, size=(B, n))
    m = np.take(d, idx).mean(axis=1)
    lo, hi = np.percentile(m, [2.5, 97.5])
    return lo, hi


def run_cell(variant, seed, sd, dq, n, trials=TRIALS):
    """返回每试验的 (点估计, CI 下界, CI 上界) 数组。"""
    gen = VARIANTS[variant]
    rng = cell_rng(seed, variant, sd, dq, n)
    hat = np.empty(trials)
    lo = np.empty(trials)
    hi = np.empty(trials)
    for t in range(trials):
        d = gen(rng, n, dq, sd)
        hat[t] = d.mean()
        lo[t], hi[t] = bootstrap_ci(d, rng)
    return hat, lo, hi


def summarize(hat, lo, hi, sd, n):
    trig = hi < THR
    p = trig.mean()
    se = float(np.sqrt(p * (1 - p) / len(trig)))
    return {
        "trials": len(trig),
        "trigger_rate": round(float(p), 4),
        "trigger_se": round(se, 4),
        "mean_hat": round(float(hat.mean()), 5),
        "sd_hat": round(float(hat.std(ddof=1)), 5),
        "mean_lo": round(float(lo.mean()), 5),
        "mean_hi": round(float(hi.mean()), 5),
        "mean_halfwidth": round(float(((hi - lo) / 2).mean()), 5),
        "rate_lo_gt_thr": round(float((lo > THR).mean()), 4),
        "rate_lo_gt_0": round(float((lo > 0).mean()), 4),
        "analytic_trigger_norm": round(float(norm.cdf(THR * np.sqrt(n) / sd - 1.959964)), 5),
        "analytic_trigger_bootadj": round(float(norm.cdf(THR * np.sqrt(n) / sd - 1.959964 * np.sqrt(1 - 1 / n) * (1 - 1 / (4 * n)))), 5),
        "halfwidth_ratio_to_1.96sd_sqrt_n": round(float(((hi - lo) / 2).mean() / (1.959964 * sd / np.sqrt(n))), 5),
    }


def analytic_ns(sd, beta):
    """正态近似：真零效应下触发率 = Φ(0.03·√n/sd − 1.96) 达到 beta 所需 n。"""
    return float(((norm.ppf(beta) + 1.959964) * sd / THR) ** 2)


def analytic_ns_bootadj(sd, beta):
    """bootstrap 半宽修正因子 g(n)=√(1−1/n)(1−1/(4n)) 下的同一计算（数值求最小整数 n）。"""
    n = 24
    while True:
        g = np.sqrt(1 - 1 / n) * (1 - 1 / (4 * n))
        if norm.cdf(THR * np.sqrt(n) / sd - 1.959964 * g) >= beta:
            return float(n)
        n += 1
        if n > 10_000_000:
            return float("nan")


# ---------------------------------------------------------------- 检查点（仅 I/O：不改随机流与计算；每阶段落独立 ckpt，被杀后最多损失一阶段）
STAGE_NAME = {1: "stage1_normal_main_fullgrid", 2: "stage2_seed_replication", 3: "stage3_equivariance_check",
              4: "stage4_clipped", 5: "stage5_discrete"}


def ckpt_path(stage):
    return os.path.join(HERE, f"ckpt_stage{stage}.pkl")


def load_ckpt(stage):
    p = ckpt_path(stage)
    if os.path.exists(p) and os.environ.get("A8_FRESH", "") != "1":
        with open(p, "rb") as f:
            d = pickle.load(f)
        log(f"stage{stage}: checkpoint loaded (computed in {d.get('wall_s', 0):.0f}s)")
        return d
    return None


def save_ckpt(stage, d):
    tmp = ckpt_path(stage) + ".tmp"
    with open(tmp, "wb") as f:
        pickle.dump(d, f, protocol=pickle.HIGHEST_PROTOCOL)
    os.replace(tmp, ckpt_path(stage))
    log(f"stage{stage}: checkpoint saved ({ckpt_path(stage)})")


def _emit_into(rows):
    def emit(variant, seed, sd, dq, n, s, derived):
        rows.append({
            "variant": variant, "seed": seed, "sd": sd, "dq": dq, "n": n, "derived": derived,
            "B": B, **s,
        })
    return emit


# ---------------------------------------------------------------- 各阶段（计算代码与原 main() 逐行一致，只改为函数化 + 返回值）
def stage1():
    rows = []
    emit = _emit_into(rows)
    t0 = time.perf_counter()
    # 阶段 1：主路——无界正态、seed 20261117、Δq=0、全 n 网格直接模拟；
    #         其余 Δq 由平移等变性精确导出（percentile bootstrap 对均值统计量平移等变）。
    base = {}
    for sd in SD_GRID:
        for n in N_GRID:
            hat, lo, hi = run_cell("normal", SEED_MAIN, sd, 0.0, n)
            base[(sd, n)] = (hat, lo, hi)
            emit("normal", SEED_MAIN, sd, 0.0, n, summarize(hat, lo, hi, sd, n), "direct")
        log(f"stage1 normal sd={sd} done")
    for sd in SD_GRID:
        for n in N_GRID:
            hat, lo, hi = base[(sd, n)]
            for dq in DQ_GRID[1:]:
                emit("normal", SEED_MAIN, sd, dq, n, summarize(hat + dq, lo + dq, hi + dq, sd, n), "equivariance")
    wall = time.perf_counter() - t0
    log(f"stage1 done in {wall:.0f}s")
    return {"rows": rows, "base": base, "wall_s": wall}


def stage2(base):
    rows = []
    emit = _emit_into(rows)
    t0 = time.perf_counter()
    # 阶段 2：防方 seed 777 与第三种子 20261221（n 子集），Δq=0 直接模拟，其余等变导出。
    seed_compare = []
    for seed, nset in ((SEED_DEF, N_SUB), (SEED_ALT, [24, 312, 696])):
        for sd in SD_GRID:
            for n in nset:
                hat, lo, hi = run_cell("normal", seed, sd, 0.0, n)
                emit("normal", seed, sd, 0.0, n, summarize(hat, lo, hi, sd, n), "direct")
                for dq in DQ_GRID[1:]:
                    emit("normal", seed, sd, dq, n, summarize(hat + dq, lo + dq, hi + dq, sd, n), "equivariance")
                if seed == SEED_DEF:
                    seed_compare.append({
                        "sd": sd, "n": n,
                        "trig_main": float((base[(sd, n)][2] < THR).mean()),
                        "trig_def": float((hi < THR).mean()),
                        "hw_main": float(((base[(sd, n)][2] - base[(sd, n)][1]) / 2).mean()),
                        "hw_def": float(((hi - lo) / 2).mean()),
                    })
        log(f"stage2 seed {seed} done")
    return {"rows": rows, "seed_compare": seed_compare, "wall_s": time.perf_counter() - t0}


def stage3():
    rows = []
    t0 = time.perf_counter()
    # 阶段 3：等变性自证——独立随机流直接模拟 Δq=0.10，与「Δq=0 平移」比较。
    equiv_rows = []
    for sd in (0.30, 0.40, 0.50):
        for n in (24, 672):
            hat0, lo0, hi0 = run_cell("normal", SEED_ALT, sd, 0.0, n, trials=200)
            hat1, lo1, hi1 = run_cell("normal", SEED_ALT, sd, 0.10, n, trials=200)
            tr_shift = float(((hi0 + 0.10) < THR).mean())
            tr_direct = float((hi1 < THR).mean())
            se = float(np.sqrt(max(tr_shift, 1e-9) * (1 - tr_shift) / 200))
            equiv_rows.append({
                "sd": sd, "n": n, "trials": 200,
                "trig_shifted": tr_shift, "trig_direct": tr_direct, "se_binomial": se,
                "mean_lo_shifted": float((lo0 + 0.10).mean()), "mean_lo_direct": float(lo1.mean()),
                "mean_hi_shifted": float((hi0 + 0.10).mean()), "mean_hi_direct": float(hi1.mean()),
            })
    # 线性精确性：同一随机流下 (d+Δ) 的重采样均值 − d 的重采样均值 = Δ（浮点误差量级）
    rng = np.random.default_rng([SEED_ALT, 1, 40, 100, 240])
    lin_err = 0.0
    for _ in range(50):
        d = rng.normal(0.0, 0.4, 240)
        idx = rng.integers(0, 240, size=(B, 240))
        lin_err = max(lin_err, float(np.abs(np.take(d + 0.10, idx).mean(axis=1) - np.take(d, idx).mean(axis=1) - 0.10).max()))
    log("stage3 done")
    return {"rows": rows, "equiv_rows": equiv_rows, "lin_err": lin_err, "wall_s": time.perf_counter() - t0}


def stage4():
    rows = []
    emit = _emit_into(rows)
    t0 = time.perf_counter()
    # 阶段 4：有界（截断）变体——防方路径 B 口径；n 子集 × Δq∈{0,0.10} 直接模拟，另在 n∈{24,696} 补 Δq∈{0.03,0.05}。
    for sd in CLIP_SD:
        for dq in (0.0, 0.10):
            for n in N_SUB:
                hat, lo, hi = run_cell("clipped", SEED_DEF, sd, dq, n)
                emit("clipped", SEED_DEF, sd, dq, n, summarize(hat, lo, hi, sd, n), "direct")
        for dq in (0.03, 0.05):
            for n in (24, 696):
                hat, lo, hi = run_cell("clipped", SEED_DEF, sd, dq, n)
                emit("clipped", SEED_DEF, sd, dq, n, summarize(hat, lo, hi, sd, n), "direct")
        log(f"stage4 clipped sd={sd} done")
    return {"rows": rows, "wall_s": time.perf_counter() - t0}


def stage5():
    rows = []
    emit = _emit_into(rows)
    t0 = time.perf_counter()
    # 阶段 5：离散计分变体（prereg 计分支撑上矩匹配）；n 子集 × Δq∈{0,0.05,0.10}。
    disc_probs = {}
    for sd in (0.30, 0.40, 0.50):
        for dq in (0.0, 0.05, 0.10):
            disc_probs[(sd, dq)] = [round(float(x), 5) for x in discrete_probs(dq, sd)]
            for n in N_DISC:
                hat, lo, hi = run_cell("discrete", SEED_DEF, sd, dq, n)
                emit("discrete", SEED_DEF, sd, dq, n, summarize(hat, lo, hi, sd, n), "direct")
    log("stage5 done")
    return {"rows": rows, "disc_probs": disc_probs, "wall_s": time.perf_counter() - t0}


STAGE_FN = {1: stage1, 3: stage3, 4: stage4, 5: stage5}


# ---------------------------------------------------------------- 主流程：按阶段执行（有 ckpt 则跳过），最后统一落盘
def main():
    want = os.environ.get("A8_STAGES", "")  # "1,2,3" 只跑这些阶段不落盘；"" 或 "all" = 全部阶段 + 落盘
    stages = [int(s) for s in want.split(",") if s.strip()] if want and want != "all" else [1, 2, 3, 4, 5]
    assemble = want in ("", "all")

    ck, resumed = {}, []
    for s in stages:
        d = load_ckpt(s)
        if d is not None:
            resumed.append(s)
        else:
            if s == 2:
                b = ck.get(1) or load_ckpt(1)
                if b is None:
                    raise RuntimeError("stage2 需要 stage1 的 checkpoint（base）——先跑 stage1")
                d = stage2(b["base"])
            else:
                d = STAGE_FN[s]()
            save_ckpt(s, d)
        ck[s] = d

    if not assemble:
        log(f"stages {stages} ready (resumed from checkpoint: {resumed}); no assembly")
        return

    for s in (1, 2, 3, 4, 5):
        if s not in ck:
            d = load_ckpt(s)
            if d is None:
                raise RuntimeError(f"缺少 stage{s} 的 checkpoint")
            ck[s] = d
            resumed.append(s)
    rows = []
    for s in (1, 2, 3, 4, 5):
        rows.extend(ck[s]["rows"])
        STAGE_TIME[STAGE_NAME[s]] = ck[s]["wall_s"]
    equiv_rows, seed_compare, disc_probs = ck[3]["equiv_rows"], ck[2]["seed_compare"], ck[5]["disc_probs"]
    lin_err = ck[3]["lin_err"]

    # ---------------------------------------------------------------- 落盘
    fields = ["variant", "seed", "sd", "dq", "n", "derived", "B", "trials", "trigger_rate", "trigger_se",
              "mean_hat", "sd_hat", "mean_lo", "mean_hi", "mean_halfwidth", "rate_lo_gt_thr", "rate_lo_gt_0",
              "analytic_trigger_norm", "analytic_trigger_bootadj", "halfwidth_ratio_to_1.96sd_sqrt_n"]
    with open(os.path.join(HERE, "trigger_rate_surface.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow({k: r[k] for k in fields})

    with open(os.path.join(HERE, "equivariance_check.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(equiv_rows[0].keys()))
        w.writeheader()
        w.writerows(equiv_rows)
    with open(os.path.join(HERE, "seed_compare.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(seed_compare[0].keys()))
        w.writeheader()
        w.writerows(seed_compare)

    # n50 / n80 / n90 表：MC 最小 n（触发率 ≥ β 的最小网格 n，网格步长 24）＋解析值
    by = {}
    for r in rows:
        if r["derived"] == "equivariance" and r["dq"] == 0.0:
            continue
        by.setdefault((r["variant"], r["seed"], r["sd"], r["dq"]), {})[r["n"]] = r["trigger_rate"]

    def min_n(curve, beta):
        for n in sorted(curve):
            if curve[n] >= beta:
                return n
        return None

    ntab = []
    for (variant, seed, sd, dq), curve in sorted(by.items()):
        ns = sorted(curve)
        steps = {b - a for a, b in zip(ns, ns[1:])}
        rec = {"variant": variant, "seed": seed, "sd": sd, "dq": dq,
               "n_min_grid": max(curve), "n_step_grid": (steps.pop() if len(steps) == 1 else "mixed"),
               "n50_mc": min_n(curve, 0.5), "n80_mc": min_n(curve, 0.8), "n90_mc": min_n(curve, 0.9),
               "trig_rate_at_n24": curve.get(24), "trig_rate_at_nmax": curve[max(curve)]}
        if dq == 0.0:
            n50a = round(analytic_ns(sd, 0.5))
            rec.update({"n50_analytic": n50a, "n50_bootadj": int(analytic_ns_bootadj(sd, 0.5)),
                        "n80_analytic": round(analytic_ns(sd, 0.8)), "n90_analytic": round(analytic_ns(sd, 0.9)),
                        "n95_analytic": round(analytic_ns(sd, 0.95)),
                        "n_halfwidth_le_0.05": round((1.959964 * sd / 0.05) ** 2),
                        "n_halfwidth_le_0.03": round((1.959964 * sd / THR) ** 2),
                        "items_per_model_at_n50": int(np.ceil((rec["n50_mc"] or n50a) / 2))})
        else:
            # 反向：真效应 Δq>0 下 CI 下界 > 0.03（判据可支持头条带下沿）所需 n，正态近似 80% 功效
            rec.update({"n_support_thr_80pct_analytic": round(((1.959964 + norm.ppf(0.8)) * sd / max(dq - THR, 1e-9)) ** 2) if dq > THR else None})
        ntab.append(rec)
    with open(os.path.join(HERE, "n50_table.csv"), "w", newline="") as f:
        keys = []
        for r in ntab:
            for k in r:
                if k not in keys:
                    keys.append(k)
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(ntab)

    prereg_sha_after = hashlib.sha256(open(PREREG, "rb").read()).hexdigest()
    assert prereg_sha_after == PREREG_SHA_BEFORE, "preregistration.md 被改动——中止"
    compute_s = sum(ck[s]["wall_s"] for s in (1, 2, 3, 4, 5))
    summary = {
        "runtime_s": round(compute_s + (time.perf_counter() - T_WALL0) if not resumed else compute_s, 1),
        "this_process_s": round(time.perf_counter() - T_WALL0, 1),
        "stages_resumed_from_checkpoint": resumed,
        "stage_time_s": {k: round(v, 1) for k, v in STAGE_TIME.items()},
        "prereg_sha256_before": PREREG_SHA_BEFORE,
        "prereg_sha256_after": prereg_sha_after,
        "n_rows_surface": len(rows),
        "B": B, "TRIALS": TRIALS, "seeds": {"main": SEED_MAIN, "def": SEED_DEF, "alt": SEED_ALT},
        "equivariance_lin_max_abs_err": lin_err,
        "discrete_probs": {f"sd={k[0]},dq={k[1]}": v for k, v in disc_probs.items()},
        "numpy": np.__version__,
        "python": sys.version.split()[0],
    }
    with open(os.path.join(HERE, "summary.json"), "w") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    with open(os.path.join(HERE, "n50_table.json"), "w") as f:
        json.dump(ntab, f, ensure_ascii=False, indent=2)
    log(f"ALL DONE runtime={summary['runtime_s']:.0f}s rows={len(rows)}")


if __name__ == "__main__":
    main()
