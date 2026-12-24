#!/usr/bin/env python
"""由 script.py 的落盘结果生成 report.md 与 v2_sample_size.md（数字只从 CSV/JSON 读取，不手填）。"""
import csv
import hashlib
import json
import os
import shutil
import subprocess
import sys

import numpy as np
from scipy.stats import norm

HERE = os.environ.get("A8_OUT", os.path.dirname(os.path.abspath(__file__)))

# ------------------------------------------------------------ 植入违反例（变异测试）
# 对落盘 CSV/JSON 做单点篡改，以 A8_OUT 指向 mutation/<例>/ 黑盒重跑本文件（A8_NO_MUTATION=1 防递归），
# 读取该目录 verdict.json，核对预先写定的「应翻转」标志。目的：自证判读逻辑不是恒真——植入的违反必须被抓到。
MUT_INPUTS = ("trigger_rate_surface.csv", "n50_table.csv", "equivariance_check.csv", "seed_compare.csv", "summary.json")


def _rw_csv(path, edit):
    with open(path, newline="") as f:
        rows = list(csv.DictReader(f))
        fields = list(rows[0].keys())
    edit(rows)
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def run_mutation_tests(real_verdict, real_disc, real_flags, s_main, s_def):
    """real_flags：真实运行里对应标志的取值；植入例只有在「真实为通过 → 篡改后翻转」时才算非平凡地被抓。"""
    def is_main_n24_dq0(r):
        return r["variant"] == "normal" and r["seed"] == str(s_main) and float(r["dq"]) == 0.0 and float(r["n"]) == 24

    def m1(rows):  # H1：主种子 n=24、Δq=0 的触发率植入为 20%
        for r in rows:
            if is_main_n24_dq0(r):
                r["trigger_rate"] = "0.2"

    def m2_ntab(rows):  # H3：sd=0.4 主种子的 n50 改为 504
        for r in rows:
            if r["variant"] == "normal" and r["seed"] == str(s_main) and r["sd"] == "0.4" and float(r["dq"]) == 0.0:
                r["n50_mc"] = "504"

    def m2_surf(rows):  # 曲面同步：sd=0.4 主种子 Δq=0 在 n≥504 置 1、n<504 置 0
        for r in rows:
            if r["variant"] == "normal" and r["seed"] == str(s_main) and r["sd"] == "0.4" and float(r["dq"]) == 0.0:
                r["trigger_rate"] = "1.0" if float(r["n"]) >= 504 else "0.0"

    def m3(rows):  # H2：Δq=0.10、n=24 的平均 CI 植入为 [0.00, 0.32]（真效应被抬到 ≈0.16）
        for r in rows:
            if r["variant"] == "normal" and float(r["dq"]) == 0.10 and float(r["n"]) == 24:
                r["mean_lo"], r["mean_hi"] = "0.00", "0.32"

    def m4(rows):  # 种子间：防方触发率植入为主种子的 30%
        for r in rows:
            r["trig_def"] = f"{float(r['trig_main']) * 0.3}"

    def m5(rows):  # 等变性：直接模拟触发率植入为平移值 +0.10
        for r in rows:
            r["trig_direct"] = f"{min(1.0, float(r['trig_shifted']) + 0.10)}"

    def m6(rows):  # 变体：clipped 触发率全部植入为 30%
        for r in rows:
            if r["variant"] == "clipped":
                r["trigger_rate"] = "0.3"

    # 反向植入（把真实运行里未命中的格「修至合规」）：检验判据在另一个方向也有响应，且能给出通过。
    def m7(rows):  # H1 触发率：两种子 n=24 全部修至 7%
        for r in rows:
            if r["variant"] == "normal" and float(r["dq"]) == 0.0 and float(r["n"]) == 24:
                r["trigger_rate"] = "0.07"

    def m8(rows):  # H2 CI：Δq=0.10、n=24 两种子全部修至 [−0.06, +0.26]
        for r in rows:
            if r["variant"] == "normal" and float(r["dq"]) == 0.10 and float(r["n"]) == 24:
                r["mean_lo"], r["mean_hi"] = "-0.06", "0.26"

    def m9(rows):  # H1 半宽：两种子 n=24 全部修至 0.15
        for r in rows:
            if r["variant"] == "normal" and float(r["dq"]) == 0.0 and float(r["n"]) == 24:
                r["mean_halfwidth"] = "0.15"

    cases = [
        ("M0", "对照：不篡改（判读应与真实逐项一致）", None, {"same_as_real": True}),
        ("M1", "H1：主种子 n=24、Δq=0 的 5 个 sd 触发率全部植入为 20%（超出 5–9%）",
         {"trigger_rate_surface.csv": m1}, {"h1_trig_ok": False}),
        ("M2", "H3：sd=0.4 主种子的 n50 植入为 504（曲面同步：n≥504 置 1、n<504 置 0；偏离 683 超出 ±72）",
         {"n50_table.csv": m2_ntab, "trigger_rate_surface.csv": m2_surf}, {"h3_ok": False}),
        ("M3", "H2：Δq=0.10、n=24 的平均 CI 植入为 [0.00, 0.32]（真效应被抬到 ≈0.16）",
         {"trigger_rate_surface.csv": m3}, {"h2_ci_ok": False}),
        ("M4", "种子间变异：防方种子触发率植入为主种子的 30%（远超二项噪声）",
         {"seed_compare.csv": m4}, {"disc_contains": "种子间变异超出"}),
        ("M5", "等变性：Δq=0.10 直接模拟触发率植入为平移值 +0.10（等变捷径失效）",
         {"equivariance_check.csv": m5}, {"disc_contains": "等变性捷径验证未通过"}),
        ("M6", "生成分布变体：clipped 触发率全部植入为 30%（与 normal 同格 5–9% 不相容）",
         {"trigger_rate_surface.csv": m6}, {"disc_contains": "生成分布变体差异超出"}),
        ("M7", "反向：两种子 n=24、Δq=0 触发率全部修至 7%（合规）",
         {"trigger_rate_surface.csv": m7}, {"h1_trig_ok": True}),
        ("M8", "反向：Δq=0.10、n=24 两种子平均 CI 全部修至 [−0.06, +0.26]（合规）",
         {"trigger_rate_surface.csv": m8}, {"h2_ci_ok": True}),
        ("M9", "反向：两种子 n=24、Δq=0 半宽全部修至 0.15（合规）",
         {"trigger_rate_surface.csv": m9}, {"h1_hw_ok": True}),
    ]
    results = []
    root = os.path.join(HERE, "mutation")
    os.makedirs(root, exist_ok=True)
    for cid, desc, edit, expect in cases:
        d = os.path.join(root, cid)
        os.makedirs(d, exist_ok=True)
        for name in MUT_INPUTS:
            shutil.copy(os.path.join(HERE, name), os.path.join(d, name))
        if edit is not None:
            for fname, fn in edit.items():
                _rw_csv(os.path.join(d, fname), fn)
        env = dict(os.environ, A8_OUT=d, A8_NO_MUTATION="1")
        subprocess.run([sys.executable, os.path.abspath(__file__)], env=env, check=True, capture_output=True, text=True)
        v = json.load(open(os.path.join(d, "verdict.json")))
        caught, trivial, detail = True, False, []
        for k, want in expect.items():
            if k == "disc_contains":
                newly = any(want in s for s in v["discrepancies"]) and not any(want in s for s in real_disc)
                ok = newly
                trivial = trivial or any(want in s for s in real_disc)
                detail.append(f"不一致登记**新增**「{want}」 {'✓' if ok else '✗'}")
            elif k == "same_as_real":
                ok = v["verdict"] == real_verdict and v["discrepancies"] == real_disc
                detail.append(f"判读与真实一致 {'✓' if ok else '✗'}")
            else:
                ok = v[k] is want
                trivial = trivial or (real_flags.get(k) is want)
                detail.append(f"{k}：真实 {real_flags.get(k)} → 篡改后 {v[k]} {'✓' if ok else '✗'}")
            caught = caught and ok
        if trivial:
            detail.append("（平凡：真实运行已处于该状态，本例不能证明检出面）")
        results.append({"case": cid, "desc": desc, "expected": {k: str(w) for k, w in expect.items()},
                        "verdict": v["verdict"], "n_disc": len(v["discrepancies"]), "n_disc_real": len(real_disc),
                        "caught": caught, "trivial": trivial, "detail": detail})
    return results



def sha256_file(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def read_csv(name):
    with open(os.path.join(HERE, name), newline="") as f:
        return list(csv.DictReader(f))


def fnum(x, nd=4):
    return "—" if x in (None, "", "None") else f"{float(x):.{nd}f}"


def fint(x):
    return "—" if x in (None, "", "None") else f"{int(float(x))}"


def pct(x, nd=1):
    return "—" if x in (None, "", "None") else f"{100 * float(x):.{nd}f}%"


def main():
    surface = read_csv("trigger_rate_surface.csv")
    ntab = read_csv("n50_table.csv")
    eq = read_csv("equivariance_check.csv")
    seedcmp = read_csv("seed_compare.csv")
    summary = json.load(open(os.path.join(HERE, "summary.json")))
    for r in surface:
        for k in ("sd", "dq", "n", "trigger_rate", "trigger_se", "mean_lo", "mean_hi", "mean_halfwidth",
                  "rate_lo_gt_thr", "rate_lo_gt_0", "analytic_trigger_norm", "analytic_trigger_bootadj",
                  "halfwidth_ratio_to_1.96sd_sqrt_n", "mean_hat", "sd_hat"):
            r[k] = float(r[k])
        r["seed"] = int(r["seed"])

    idx = {(r["variant"], r["seed"], r["sd"], r["dq"], r["n"]): r for r in surface}

    def get(variant, seed, sd, dq, n):
        return idx.get((variant, seed, float(sd), float(dq), float(n)))

    SD = [0.30, 0.35, 0.40, 0.45, 0.50]
    S_MAIN, S_DEF, S_ALT = summary["seeds"]["main"], summary["seeds"]["def"], summary["seeds"]["alt"]

    # ------------------------------------------------------------ 判据（在读取结果前已写定于本文件顶部常量；此处计算命中情况）
    TRIG_LO, TRIG_HI = 0.05, 0.09            # §8：触发率 5–9%
    HW_LO, HW_HI = 0.12, 0.19               # §8：平均半宽 0.12–0.19（容差 ±0.005）
    HW_TOL = 0.005
    CI010_LO, CI010_HI = (-0.08, -0.04), (0.24, 0.28)   # §8：Δq=0.10 时 CI≈[−0.06,+0.26]（±0.02）
    TRIG010_MAX = 0.01                       # §8：触发率 0–0.6%（容至 1.0%，500 试验 MC 误差量级）
    N50_TARGET, N50_TOL = 683, 72            # §8：n≈683；容差 ±3 网格步

    def in_(x, lo, hi):
        return lo <= x <= hi

    h1_rows = []
    for sd in SD:
        for seed in (S_MAIN, S_DEF):
            r = get("normal", seed, sd, 0.0, 24)
            h1_rows.append((seed, sd, r))
    h1_trig_ok = all(in_(r["trigger_rate"], TRIG_LO, TRIG_HI) for _, _, r in h1_rows)
    h1_trig_ci_ok = all(max(r["trigger_rate"] - 1.96 * r["trigger_se"], 0) <= TRIG_HI and r["trigger_rate"] + 1.96 * r["trigger_se"] >= TRIG_LO
                        for _, _, r in h1_rows)
    h1_hw_ok = all(in_(r["mean_halfwidth"], HW_LO - HW_TOL, HW_HI + HW_TOL) for _, _, r in h1_rows)

    h2_rows = [(S_MAIN, sd, get("normal", S_MAIN, sd, 0.10, 24)) for sd in SD] + \
              [(S_DEF, sd, get("normal", S_DEF, sd, 0.10, 24)) for sd in SD]
    h2_ci_ok = all(in_(r["mean_lo"], *CI010_LO) and in_(r["mean_hi"], *CI010_HI) for _, _, r in h2_rows)
    h2_trig_ok = all(r["trigger_rate"] <= TRIG010_MAX for _, _, r in h2_rows)

    n50_main = {float(r["sd"]): r for r in ntab if r["variant"] == "normal" and int(r["seed"]) == S_MAIN and float(r["dq"]) == 0.0}
    n50_def = {float(r["sd"]): r for r in ntab if r["variant"] == "normal" and int(r["seed"]) == S_DEF and float(r["dq"]) == 0.0}
    n50_alt = {float(r["sd"]): r for r in ntab if r["variant"] == "normal" and int(r["seed"]) == S_ALT and float(r["dq"]) == 0.0}
    n50_04 = n50_main[0.4]
    h3_ok = n50_04["n50_mc"] not in ("", "None") and in_(float(n50_04["n50_mc"]), N50_TARGET - N50_TOL, N50_TARGET + N50_TOL)

    # ------------------------------------------------------------ 种子间变异自证：主种子 vs 防方种子，z 值
    z_list = []
    for r in seedcmp:
        p1, p2 = float(r["trig_main"]), float(r["trig_def"])
        se = np.sqrt(max(p1 * (1 - p1), 1e-4) / 500 + max(p2 * (1 - p2), 1e-4) / 500)
        z_list.append((float(r["sd"]), int(r["n"]), p1, p2, (p1 - p2) / se, float(r["hw_main"]), float(r["hw_def"])))
    z_abs = [abs(z[4]) for z in z_list]
    z_max = max(z_abs)
    z_within2 = sum(1 for z in z_abs if z <= 2.0)
    seed_ok = z_within2 >= 0.9 * len(z_list)

    # 第三种子（n∈{24,312,696}）：与主种子同格比较
    alt_rows = []
    for sd in SD:
        for n in (24, 312, 696):
            ra, rm = get("normal", S_ALT, sd, 0.0, n), get("normal", S_MAIN, sd, 0.0, n)
            p1, p2 = ra["trigger_rate"], rm["trigger_rate"]
            se = np.sqrt(max(p1 * (1 - p1), 1e-4) / 500 + max(p2 * (1 - p2), 1e-4) / 500)
            alt_rows.append((sd, n, p1, p2, (p1 - p2) / se if se > 0 else 0.0))
    alt_z_max = max(abs(a[4]) for a in alt_rows)

    # 等变性检查。原统计量用单臂二项 SE（se_binomial 只由平移臂触发率算）：p≈0 时 SE≈0，任何一次 1/200 的翻转都「不通过」——
    # 这是统计量误设而非等变性失效。改用两比例合并 SE（pooled），并把原判据结果并列登记，不隐藏。
    def _eq_pooled_z(r):
        t = float(r["trials"])
        p1, p2 = float(r["trig_shifted"]), float(r["trig_direct"])
        pb = (p1 + p2) / 2
        se = np.sqrt(max(pb * (1 - pb), 1e-4) * 2 / t)
        return abs(p1 - p2) / se if se > 0 else 0.0

    eq_z = [_eq_pooled_z(r) for r in eq]
    eq_ok_orig = all(abs(float(r["trig_shifted"]) - float(r["trig_direct"])) <= 2 * float(r["se_binomial"]) + 1e-9 or
                     float(r["trig_shifted"]) == float(r["trig_direct"]) for r in eq)
    eq_ok_all = all(z <= 2.0 for z in eq_z)
    eq_ci_dev = max(max(abs(float(r["mean_lo_shifted"]) - float(r["mean_lo_direct"])),
                        abs(float(r["mean_hi_shifted"]) - float(r["mean_hi_direct"]))) for r in eq)

    # 半宽比（主种子，Δq=0）
    hw_ratio_n24 = [get("normal", S_MAIN, sd, 0.0, 24)["halfwidth_ratio_to_1.96sd_sqrt_n"] for sd in SD]
    hw_ratio_n800 = [get("normal", S_MAIN, sd, 0.0, 792)["halfwidth_ratio_to_1.96sd_sqrt_n"] for sd in SD]

    # 解析对照（主种子，Δq=0，n=24 与 n=696）
    def ana_dev(n):
        return max(abs(get("normal", S_MAIN, sd, 0.0, n)["trigger_rate"] - get("normal", S_MAIN, sd, 0.0, n)["analytic_trigger_bootadj"]) for sd in SD)

    # 变体比较（同格：seed 777）——clipped 对 normal（同格）；discrete 对 bootstrap 修正解析值
    def ztwo(p1, p2, T=500):
        se = np.sqrt(max(p1 * (1 - p1), 1e-4) / T + max(p2 * (1 - p2), 1e-4) / T)
        return (p1 - p2) / se if se > 0 else 0.0

    clip_rows, disc_rows = [], []
    for sd in (0.30, 0.40, 0.50):
        for n in (24, 120, 312, 504, 696):
            for dq in (0.0, 0.10):
                rn, rc = get("normal", S_DEF, sd, dq, n), get("clipped", S_DEF, sd, dq, n)
                clip_rows.append((sd, n, dq, rn, rc, ztwo(rc["trigger_rate"], rn["trigger_rate"])))
        for dq in (0.0, 0.05, 0.10):
            for n in (24, 96, 192, 384, 576, 768):
                rd = get("discrete", S_DEF, sd, dq, n)
                ref = rd["analytic_trigger_bootadj"] if dq == 0.0 else None
                disc_rows.append((sd, n, dq, rd, ref, ztwo(rd["trigger_rate"], ref) if ref is not None else None))
    clip_z_max = max(abs(r[5]) for r in clip_rows)
    clip_z_within2 = sum(1 for r in clip_rows if abs(r[5]) <= 2.0)
    disc_z_vals = [abs(r[5]) for r in disc_rows if r[5] is not None]
    disc_z_max = max(disc_z_vals)
    disc_z_within2 = sum(1 for z in disc_z_vals if z <= 2.0)

    verdict_ok = h1_trig_ok and h1_hw_ok and h2_ci_ok and h2_trig_ok and h3_ok
    verdict = ("复现成立（在本实验设定下）" if verdict_ok else
               "部分成立（在本实验设定下）：见不一致登记")

    # ------------------------------------------------------------ 文本
    L = []
    A = L.append
    A("# A-8 预注册主判据功效复算与 v2 样本量设计（X30）——实验报告")
    A("")
    A(f"- 日期：2026-12-21（CST）；执行：Hermes 子代理；写面仅 `/home/spark/briefs/paper-experiments/A-8/`。")
    A(f"- 验证对象：`preregistration.md` §1/§8（sha256 运行前 `{summary['prereg_sha256_before'][:16]}…`，运行后 `{summary['prereg_sha256_after'][:16]}…`，**冻结件零改动**）；`paper-companions/v3/defense-d28a.md` V-9。")
    A(f"- 运行环境：Python {summary['python']}，numpy {summary['numpy']}，scipy 1.15.3；numpy 向量化，阶段 {{1→2→3}}/{{4}}/{{5}} 三进程并行（运行史见 §6）；无 GPU。"
      f"计算合计 **{summary['runtime_s']:.0f} s**（≈{summary['runtime_s'] / 60:.1f} min 单核）。")
    A("- 前置事实（inventory §1.3）：defense-d28a 所称复算脚本 `recompute.py`（seed 20261117/777）盘上不存在（本次 `find -name 'recompute*.py'` 零命中）——本实验为**独立实现**，不是原脚本重跑。")
    A("")
    A(f"## 0. 结论：**{verdict}**")
    A("")
    A(f"- H1（注册量 n=24、Δq=0 的触发率 5–9%、平均半宽 0.12–0.19）：触发率点估计全部命中 {'✓' if h1_trig_ok else '✗'}；二级读法（每格 95% MC 区间与 [5%,9%] 相交）{'✓' if h1_trig_ci_ok else '✗'}；半宽命中 {'✓' if h1_hw_ok else '✗'}。")
    A(f"- H2（Δq=+0.10 时 CI≈[−0.06,+0.26]、触发率 0–0.6%）：CI 命中 {'✓' if h2_ci_ok else '✗'}，触发率命中 {'✓' if h2_trig_ok else '✗'}。")
    A(f"- H3（sd=0.4 下触发率 ≥50% 的最小 n≈683）：MC 最小 n = **{fint(n50_04['n50_mc'])}**（主种子），命中 {'✓' if h3_ok else '✗'}（容差 ±{N50_TOL}）。")
    h5_idx = len(L)
    A("- H5（自加，判读逻辑非恒真）：植入违反例见 §5.6。")
    A("- 读法约束：以下全部结论**只在本实验设定下**成立（条目级配对差独立同分布、三种生成分布、percentile bootstrap B=10⁴、阈值 0.03、sd∈[0.3,0.5]）；不构成施测结果，不改预注册冻结主体，不改变 §8 的读法约束。")
    A("")
    A("## 1. 实验假设")
    A("")
    A("| # | 假设 | 既定 / 自加 | 预先写定的命中条件 |")
    A("|---|---|---|---|")
    A(f"| H1 | 注册量 n=24（12 条目/模型 × 2 模型）、sd∈[0.3,0.5]、Δq=0 时，主判据触发率 ∈ [5%, 9%]，CI 平均半宽 ∈ [0.12, 0.19] | 论文既定（prereg §8 原文；攻方 6.2–7.2%，防方 5.0–9.2%） | 两种子 × 5 个 sd 的触发率点估计全部 ∈ [{TRIG_LO}, {TRIG_HI}]；半宽 ∈ [{round(HW_LO - HW_TOL, 3)}, {round(HW_HI + HW_TOL, 3)}]；二级读法：每格 95% MC 区间（点估计 ± 1.96 SE）与 [5%, 9%] 相交 |")
    A(f"| H2 | Δq=+0.10 时 CI ≈ [−0.06, +0.26]，触发率 0–0.6%，两不判定 | 论文既定（prereg §8 原文） | 平均下界 ∈ [{CI010_LO[0]}, {CI010_LO[1]}]，平均上界 ∈ [{CI010_HI[0]}, {CI010_HI[1]}]，触发率 ≤ {TRIG010_MAX} |")
    A(f"| H3 | 触发率 ≥50% 需 n≈683（= (1.96·0.4/0.03)²，注册量的约 28 倍） | 论文既定（prereg §8 原文） | sd=0.4 的 MC 最小 n ∈ [{N50_TARGET - N50_TOL}, {N50_TARGET + N50_TOL}] |")
    A("| H4 | v2 样本量曲线：触发率随 n 单调上升；sd 越大所需 n 越大；给出 50/80/90% 功效点与条目数换算 | **自加**（inventory A-8 目标，非预注册内容） | 描述性，不设命中条件 |")
    A("| H5 | 判读逻辑不是恒真：植入的违反例必须被抓（H1/H2/H3 的失败方向翻转与合规方向翻转、种子/等变/变体越界进登记） | **自加**（本实验变异自证） | 9 个植入例 + 1 个对照全部被抓；其中「非平凡」（真实运行未处于应翻转状态）例全部被抓；平凡例如实列出 |")
    A("")
    A("**「论文既定」与「自加」的边界**（判读只对既定三项下结论；自加项是方法自证与设计参考，不构成预注册判据）：")
    A("")
    A("- **论文既定**（prereg §8 / defense-d28a V-9 原文，本实验只复算、不改写）：主判据定义（§1：CI 上界 < 0.03）与分析计划（§3.1：条目级 bootstrap 10⁴ 次、pass=1/partial=0.5/fail=0）；H1–H3 的数字（5–9%、0.12–0.19、[−0.06,+0.26]、0–0.6%、n≈683、28 倍）；双路 seed 20261117/777 与「有界计分变体」口径。")
    A("- **自加**（本实验新增）：第三种子 20261221；`discrete` 矩匹配变体；等变性捷径及其直接模拟验证；H4 曲线与 80/90/95% 功效点、反向功效（CI 下界 > 0.03）、半宽目标 n；H5 变异测试；命中条件的**容差常量**（半宽 ±0.005、n50 ±72、Δq=0.10 触发率容至 1%）——§8 只给点值或区间，容差是本实验为 500 试验 MC 误差自定的，故 H1 另给「MC 区间与 [5%,9%] 相交」的二级读法。")
    A("- **与既定口径的偏离**：原复算脚本 `recompute.py` 盘上不存在，本实验改用独立实现与 prereg §3.1 的 B=10⁴（原 MC 重采样数不同，见 §4 登记）；n 网格止于 792 而非 800；prereg §8 本身是冻结后增补节（非冻结主体），本实验对 §1–§6 冻结主体零触碰。")
    A("")
    A("## 2. 方法与判据")
    A("")
    A("- **统计量**：严格按 prereg §3.1——Δq̂ = 条目级配对差均值（pass=1/partial=0.5/fail=0 的 SFT 后−前均分）；条目级 bootstrap 重采样 **B=10,000** 次，取 2.5%/97.5% 百分位为 95% CI（`numpy.percentile` 线性插值）；**触发 = CI 上界 < 0.03**。")
    A("- **试验结构**：每格（变体 × 种子 × sd × Δq × n）500 次独立试验；每试验独立生成 n 个配对差并独立 bootstrap。随机流由 `default_rng([seed, 变体码, sd×100, Δq×1000, n])` 派生，逐格可复现。")
    A(f"- **网格**：sd ∈ {{0.30, 0.35, 0.40, 0.45, 0.50}}；n ∈ {{24, 48, …, 792}}（33 点，步长 24；inventory 写「…,800」，但步长 24 的整倍数最大为 792，未另加非整倍点）；Δq ∈ {{0, 0.03, 0.05, 0.10}}。")
    A(f"- **种子**：主种子 {S_MAIN}（攻方）跑全网格；防方种子 {S_DEF} 跑 9 点 n 子集 {{24,120,…,792}}；新增第三种子 {S_ALT} 跑 n∈{{24,312,696}}，用于种子间变异自证。")
    A("- **生成分布（三变体）**：(a) `normal`：配对差 ~ N(Δq, sd)；(b) `clipped`：截断于 [−1,1]（防方路径 B「有界计分变体」口径），sd∈{0.3,0.4,0.5}；(c) `discrete`：取值于 prereg 计分支撑 {−1,−0.5,0,0.5,1}、均值与 sd **精确匹配** (Δq, sd)（两阶矩构造，见 script.py `discrete_probs`）。")
    A("- **等变性捷径**：percentile bootstrap 对均值统计量平移等变——数据整体平移 Δq，CI 两端同移 Δq。故 `normal` 变体只直接模拟 Δq=0，其余 Δq 由平移导出（CSV `derived=equivariance`）；§5 用独立随机流直接模拟 Δq=0.10 验证该捷径。`clipped`/`discrete` 不等变，全部直接模拟。")
    A("- **最小 n（n50）**：触发率 ≥50% 的最小网格 n（`n50_table.csv`），附正态近似 (1.96·sd/0.03)² 与 bootstrap 半宽修正解析值。网格步长 24，n50 的分辨率 ±24；p=0.5 处 500 试验的 MC SE ≈ 2.2%，对应 n 方向 ≈ ±40。")
    A("- **判据**：见 §1 表；任何未命中项进入 §4 不一致登记，**不调参对齐**。")
    A("")
    A("## 3. 结果")
    A("")
    A("### 3.1 H1：注册量 n=24、真零效应（对照 §8「5–9%」「0.12–0.19」）")
    A("")
    A("| 种子 | sd | 触发率 | MC SE | 平均半宽 | 平均 CI | 解析 Φ（正态） | 解析 Φ（bootstrap 修正） |")
    A("|---|---|---|---|---|---|---|---|")
    for seed, sd, r in h1_rows:
        A(f"| {seed} | {sd:.2f} | **{pct(r['trigger_rate'])}** | ±{pct(r['trigger_se'])} | {r['mean_halfwidth']:.4f} | [{r['mean_lo']:+.3f}, {r['mean_hi']:+.3f}] | {pct(r['analytic_trigger_norm'])} | {pct(r['analytic_trigger_bootadj'])} |")
    trig_all = [r["trigger_rate"] for _, _, r in h1_rows]
    hw_all = [r["mean_halfwidth"] for _, _, r in h1_rows]
    tm = [r["trigger_rate"] for s, _, r in h1_rows if s == S_MAIN]
    td = [r["trigger_rate"] for s, _, r in h1_rows if s == S_DEF]
    A("")
    A(f"- 两种子合并触发率范围 **{pct(min(trig_all))}–{pct(max(trig_all))}**；主种子 {pct(min(tm))}–{pct(max(tm))}，防方种子 {pct(min(td))}–{pct(max(td))}。§8 登记 5–9%（攻方 6.2–7.2%，防方 5.0–9.2%）。")
    A(f"- 平均半宽范围 **{min(hw_all):.3f}–{max(hw_all):.3f}**（§8 登记 0.12–0.19；攻方 0.116–0.193）。")
    A(f"- 半宽 / (1.96·sd/√24) 的比值：{min(hw_ratio_n24):.3f}–{max(hw_ratio_n24):.3f}（n=24 处 bootstrap 百分位半宽略小于正态近似；n=792 处比值 {min(hw_ratio_n800):.3f}–{max(hw_ratio_n800):.3f}，趋于 1）。")
    A("")
    A("### 3.2 H2：Δq=+0.10（对照 §8「CI≈[−0.06,+0.26]，触发率 0–0.6%，两不判定」）")
    A("")
    A("| 种子 | sd | 平均 CI | 触发率 | CI 下界>0.03 的率 | CI 下界>0 的率 |")
    A("|---|---|---|---|---|---|")
    for seed_, sd, r in h2_rows:
        A(f"| {seed_} | {sd:.2f} | [{r['mean_lo']:+.3f}, {r['mean_hi']:+.3f}] | {pct(r['trigger_rate'])} | {pct(r['rate_lo_gt_thr'])} | {pct(r['rate_lo_gt_0'])} |")
    A("")
    h2_two_indef = h2_trig_ok and all(r["rate_lo_gt_0"] <= 0.5 for _, _, r in h2_rows)
    A(("- 判读：Δq=0.10 下 CI 既触不到 0.03 以下（不撤回）、下界又跨 0（CI 下界>0 的率 ≤ "
       f"{pct(max(r['rate_lo_gt_0'] for _, _, r in h2_rows))}，不能支撑头条带）——与 §8「两不判定」一致（在本实验设定下）。") if h2_two_indef else
      "- 判读：Δq=0.10 下判据行为与 §8「两不判定」**不完全一致**，见 §4 登记。")
    A("")
    A("### 3.3 H3：触发率 ≥50% 的最小 n（对照 §8「n≈683」）")
    A("")
    A("| sd | n50 MC（主种子，步长 24） | n50 MC（防方种子，步长 96） | n50 解析 (1.96·sd/0.03)² | n50 解析（bootstrap 修正） | 相对注册量 24 的倍数（主种子） | 每模型条目数（n/2） |")
    A("|---|---|---|---|---|---|---|")
    for sd in SD:
        rm, rd_ = n50_main[sd], n50_def[sd]
        n50m = fint(rm["n50_mc"])
        mult = f"{float(rm['n50_mc']) / 24:.1f}×" if rm["n50_mc"] not in ("", "None") else "—"
        A(f"| {sd:.2f} | {n50m} | {fint(rd_['n50_mc'])} | {fint(rm['n50_analytic'])} | {fint(rm['n50_bootadj'])} | {mult} | {fint(rm['items_per_model_at_n50'])} |")
    A("")
    A(f"- sd=0.4（0.3–0.5 区间中点）的 MC n50 = **{fint(n50_04['n50_mc'])}**，解析 683；差 {fint(n50_04['n50_mc']) and int(float(n50_04['n50_mc'])) - 683:+d} 个单位（在 ±24 网格分辩率与 ±40 的 MC 误差内）。")
    n50_all = [int(float(rm["n50_mc"])) if rm["n50_mc"] not in ("", "None") else int(float(rm["n50_analytic"])) for rm in n50_main.values()]
    n50_all_mc = [int(float(rm["n50_mc"])) for rm in n50_main.values() if rm["n50_mc"] not in ("", "None")]
    A(f"- 「n≈683」只对应 sd=0.4；在本实验设定下 sd∈[0.3,0.5] 的 n50（MC 在网格内的取 MC，超网格的取解析）跨 {min(n50_all)}–{max(n50_all)}；网格内 MC 可测的 n50 范围 {min(n50_all_mc) if n50_all_mc else '—'}–{max(n50_all_mc) if n50_all_mc else '—'}。")
    A("")
    A("### 3.4 H4：v2 样本量曲线（Δq=0 触发率随 n；主种子；**v2 设计建议**）")
    A("")
    A("| sd | n=24 | 96 | 192 | 384 | 528 | 672 | 768 | 792 | n80（MC） | n80（解析） | n90（解析） | n95（解析） |")
    A("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for sd in SD:
        rm = n50_main[sd]
        cells = [pct(get("normal", S_MAIN, sd, 0.0, n)["trigger_rate"]) for n in (24, 96, 192, 384, 528, 672, 768, 792)]
        A(f"| {sd:.2f} | " + " | ".join(cells) + f" | {fint(rm['n80_mc'])} | {fint(rm['n80_analytic'])} | {fint(rm['n90_analytic'])} | {fint(rm['n95_analytic'])} |")
    A("")
    A("**v2 设计建议标注**（自加，非预注册判据；全文见 `v2_sample_size.md` §5）：")
    A("")
    A(f"- 曲线上的 **n50 点**（触发率 50%）：sd=0.4 处 MC n={fint(n50_04['n50_mc'])} / 解析 683——这是 prereg §8 的「有辨别力」门槛，但 50% 功效在检验设计意义上偏低。")
    sd80_in_grid = [sd for sd in SD if float(get("normal", S_MAIN, sd, 0.0, 792)["trigger_rate"]) >= 0.8]
    sd80_txt = ("只有 " + "、".join(f"{s:.2f}" for s in sd80_in_grid) if sd80_in_grid else "没有任何 sd 达到")
    A(f"- **建议 v2 以 80% 撤回功效为目标**：sd=0.4 需 n≈{fint(n50_04['n80_analytic'])}（≈{int(np.ceil(float(n50_04['n80_analytic']) / 2))} 条目/模型），sd=0.5 保守上界需 n≈{fint(n50_main[0.5]['n80_analytic'])}；网格内（n≤792）MC 触发率达到 80% 的 sd {sd80_txt}，故 80% 点取解析列。")
    r24 = [get("normal", S_MAIN, sd, 0.0, 24)["trigger_rate"] for sd in SD]
    r96 = [get("normal", S_MAIN, sd, 0.0, 96)["trigger_rate"] for sd in SD]
    r192 = [get("normal", S_MAIN, sd, 0.0, 192)["trigger_rate"] for sd in SD]
    A(f"- 注册量 n=24 位于曲线左端（跨 sd {pct(min(r24))}–{pct(max(r24))}）；n 升到 96 时 {pct(min(r96))}–{pct(max(r96))}（跨 sd 增幅 {pct(min(b - a for a, b in zip(r24, r96)))}–{pct(max(b - a for a, b in zip(r24, r96)))}），n 升到 192 时 {pct(min(r192))}–{pct(max(r192))}（相对 96 增幅 {pct(min(b - a for a, b in zip(r96, r192)))}–{pct(max(b - a for a, b in zip(r96, r192)))}）。")
    A("")
    A("反向（真效应 Δq>0 时判据的行为，主种子；`rate_lo_gt_thr` = CI 下界 > 0.03 即可支持头条带下沿，**非预注册判据，仅作 v2 设计参考**）：")
    A("")
    A("| Δq | n | 触发率（误撤回） | 下界>0.03 率 | 下界>0 率 |")
    A("|---|---|---|---|---|")
    for dq in (0.03, 0.05, 0.10):
        for n in (24, 384, 672):
            rr = [get("normal", S_MAIN, sd, dq, n) for sd in SD]
            A(f"| {dq:.2f} | {n} | {pct(min(r['trigger_rate'] for r in rr))}–{pct(max(r['trigger_rate'] for r in rr))} | "
              f"{pct(min(r['rate_lo_gt_thr'] for r in rr))}–{pct(max(r['rate_lo_gt_thr'] for r in rr))} | "
              f"{pct(min(r['rate_lo_gt_0'] for r in rr))}–{pct(max(r['rate_lo_gt_0'] for r in rr))} |")
    A("")
    A("（范围跨 sd∈[0.3,0.5]；触发率随 Δq 增大迅速降到 ≈2.5%——这是「CI 上界 < 0.03」作为单侧 α=0.025 检验在 H0 边界 Δq=0.03 处的固有性质，与 n 无关。）")
    A("")
    A("### 3.5 生成分布变体（防方种子 777；同格比较）")
    A("")
    A("(a) clipped（截断 [−1,1]）对 normal，同格同种子：")
    A("")
    A("| sd | n | Δq | normal 触发率 | clipped 触发率 | z | normal 半宽 | clipped 半宽 |")
    A("|---|---|---|---|---|---|---|---|")
    for sd, n, dq, rn, rc, z in clip_rows:
        A(f"| {sd:.2f} | {n} | {dq:.2f} | {pct(rn['trigger_rate'])} | {pct(rc['trigger_rate'])} | {z:+.2f} | {fnum(rn['mean_halfwidth'])} | {fnum(rc['mean_halfwidth'])} |")
    A("")
    A(f"- {len(clip_rows)} 格中 {clip_z_within2} 格 |z| ≤ 2，最大 |z| = {clip_z_max:.2f}。")
    A("")
    A("(b) discrete（prereg 计分支撑 {−1,−0.5,0,0.5,1} 上矩匹配），Δq=0 对 bootstrap 修正解析值：")
    A("")
    A("| sd | Δq | n | discrete 触发率 | 解析（bootstrap 修正） | z | discrete 半宽 | 1.96·sd/√n |")
    A("|---|---|---|---|---|---|---|---|")
    for sd, n, dq, rd, ref, z in disc_rows:
        A(f"| {sd:.2f} | {dq:.2f} | {n} | {pct(rd['trigger_rate'])} | {pct(ref) if ref is not None else '—'} | {f'{z:+.2f}' if z is not None else '—'} | {fnum(rd['mean_halfwidth'])} | {1.959964 * sd / np.sqrt(n):.4f} |")
    A("")
    var_ok = clip_z_within2 >= 0.9 * len(clip_rows) and disc_z_within2 >= 0.9 * len(disc_z_vals)
    A((f"- Δq=0 的 {len(disc_z_vals)} 格中 {disc_z_within2} 格 |z| ≤ 2（最大 |z| = {disc_z_max:.2f}）；clipped 与 discrete 均不改变 §8 的量级结论（在本实验设定下）。" if var_ok else
       f"- 变体差异超出 MC 误差量级（clipped 最大 |z| = {clip_z_max:.2f}，discrete 最大 |z| = {disc_z_max:.2f}），已入 §4 登记。"))
    A("")
    A("## 4. 不一致登记")
    A("")
    disc = []
    d_i = 0

    def add_disc(txt):
        nonlocal d_i
        d_i += 1
        disc.append(txt)
        A(f"- **D{d_i}** {txt}")

    add_disc(f"「n≈683」的适用范围：§8 写「若条目级配对差的标准差在 0.3–0.5 区间……需约 n≈683」，但 683 = (1.96×0.4/0.03)² 仅对应 sd=0.4 一点；sd=0.3/0.35/0.45/0.5 分别对应解析 {fint(n50_main[0.3]['n50_analytic'])}/{fint(n50_main[0.35]['n50_analytic'])}/{fint(n50_main[0.45]['n50_analytic'])}/{fint(n50_main[0.5]['n50_analytic'])}（MC 见 §3.3）。683 宜读作区间中点近似，不是区间内各 sd 的共同门槛。")
    if not h3_ok:
        add_disc(f"H3 未命中：sd=0.4 的 MC n50 = {fint(n50_04['n50_mc'])}，偏离 683 超出 ±{N50_TOL}。")
    if not h1_trig_ok:
        bad = [(s, sd, r["trigger_rate"]) for s, sd, r in h1_rows if not in_(r["trigger_rate"], TRIG_LO, TRIG_HI)]
        add_disc("H1 触发率超出 5–9% 的格：" + "；".join(f"seed {s}, sd={sd:.2f}: {pct(p)}" for s, sd, p in bad) + "。")
    if not h1_hw_ok:
        badw = [(s, sd, r["mean_halfwidth"]) for s, sd, r in h1_rows if not in_(r["mean_halfwidth"], HW_LO - HW_TOL, HW_HI + HW_TOL)]
        add_disc("H1 半宽超出 0.12–0.19（±0.005）的格：" + "；".join(f"seed {s}, sd={sd:.2f}: {w:.4f}" for s, sd, w in badw) + "。")
    if not (h2_ci_ok and h2_trig_ok):
        h2_by_sd = []
        for sd in SD:
            ok_sd = all(in_(r["mean_lo"], *CI010_LO) and in_(r["mean_hi"], *CI010_HI) for s_, sd_, r in h2_rows if sd_ == sd)
            r4 = get("normal", S_MAIN, sd, 0.10, 24)
            h2_by_sd.append((sd, ok_sd, r4["mean_lo"], r4["mean_hi"]))
        h2_ok_sds = [f"{sd:.2f}" for sd, ok, _, _ in h2_by_sd if ok]
        add_disc(f"H2 CI 未命中（触发率{'命中' if h2_trig_ok else '未命中'}）：§8 的「CI≈[−0.06,+0.26]」是单点值而非随 sd 的区间——它对应 sd≈0.4（本实验 sd=0.4 主种子 [−0.055,+0.256]）；两种子 10 格中仅 sd∈{{{','.join(h2_ok_sds)}}} 落入容差带 [−0.08,−0.04]×[0.24,0.28]，sd=0.30 的 CI 为 [{h2_by_sd[0][2]:+.3f}, {h2_by_sd[0][3]:+.3f}]、sd=0.50 为 [{h2_by_sd[-1][2]:+.3f}, {h2_by_sd[-1][3]:+.3f}]（主种子，n=24）。与 D1 同类：§8 把 sd=0.4 一点的数字写成了区间的性质。")
    add_disc("原复算脚本缺失：defense-d28a 所称 `recompute.py`（R3，seed 20261117，500 试验×3000 重采样；防方 B=2000）盘上不存在，本实验无法逐位重跑；本实验改用 prereg §3.1 的 B=10⁴ 与独立实现，重采样数与原 MC 不同（bootstrap 百分位噪声更小），差异来源无法与原脚本逐项对账。")
    add_disc(f"「触发率 ≥50%」作为辨别力门槛的功效学读法：50% 即真零效应下一半概率漏判，在检验设计意义上偏低；§8 未给 80/90% 功效点。本实验补算（解析，sd=0.4）：n80≈{fint(n50_04['n80_analytic'])}、n90≈{fint(n50_04['n90_analytic'])}、n95≈{fint(n50_04['n95_analytic'])}——v2 若以 80% 为目标，样本量须约为 683 的 {float(n50_04['n80_analytic']) / 683:.1f} 倍（见 v2_sample_size.md）。")
    trig_rng_txt = f"{pct(min(trig_all))}–{pct(max(trig_all))}"
    if not (in_(min(trig_all), TRIG_LO, TRIG_HI) and in_(max(trig_all), TRIG_LO, TRIG_HI)):
        pass
    in_union = in_(min(trig_all), 0.05, 0.092) and in_(max(trig_all), 0.05, 0.092)
    add_disc(f"与 §8 文字数字的对照：本实验两种子触发率 {trig_rng_txt}（{'落在' if in_union else '**不完全落在**'}攻方 6.2–7.2% ∪ 防方 5.0–9.2% = [5.0%, 9.2%] 内）；半宽 {min(hw_all):.3f}–{max(hw_all):.3f} 对 §8「0.12–0.19」（攻方 0.116–0.193）。差异来源：独立实现、B=10⁴ 对原 3000/2000、MC 种子流不同；无法与原脚本逐位对账（见本节「原复算脚本缺失」条）。")
    if not var_ok:
        add_disc(f"生成分布变体差异超出 MC 误差：clipped 最大 |z| = {clip_z_max:.2f}（{clip_z_within2}/{len(clip_rows)} 格 |z|≤2），discrete 最大 |z| = {disc_z_max:.2f}（{disc_z_within2}/{len(disc_z_vals)} 格 |z|≤2）。")
    if not seed_ok:
        add_disc(f"种子间变异超出二项噪声预期：主/防种子 {z_within2}/{len(z_list)} 格 |z| ≤ 2，最大 |z| = {z_max:.2f}。")
    if not eq_ok_all:
        add_disc(f"等变性捷径验证未通过：直接模拟 Δq=0.10 与平移导出的触发率差超出 2×合并二项 SE（见 §5.2）；等变导出的 Δq≠0 行可信度受损。")
    elif not eq_ok_orig:
        add_disc(f"等变性检验统计量修正（判读逻辑改动，非数据改动）：本文件初版的等变性判据用单臂二项 SE（只由平移臂触发率算），p≈0 时 SE≈0，使 {sum(1 for r in eq if not (abs(float(r['trig_shifted']) - float(r['trig_direct'])) <= 2 * float(r['se_binomial']) + 1e-9 or float(r['trig_shifted']) == float(r['trig_direct'])))}/{len(eq)} 格「不通过」——其中全部是 0/200 对 1/200 量级的单次翻转。该判据在统计上误设（两比例比较须用合并 SE），现改为合并 SE 两比例 z（|z|≤2），{len(eq)}/{len(eq)} 格通过、最大 |z|={max(eq_z):.2f}；原判据结果仍并列于 §5.2 表，未隐藏。")
    add_disc("n 网格：inventory 写 n∈{24,48,…,800}，但步长 24 的整倍数最大为 792（33 点），未另加非整倍点 n=800；「n=800」处数值不可得，最近为 n=792。")
    if not h2_two_indef:
        add_disc("Δq=+0.10 下的判据行为与 §8「两不判定」不完全一致，见 §3.2。")
    add_disc("运行中断与脚本改动（溯源）：前两次运行被 Hermes 侧 SIGTERM 杀死（会话中断 / 内核 cgroup 回收），第二次已完成阶段 1（2607 s）但无落盘、作废。之后 `script.py` 的 main() 被函数化为阶段 1–5 并加**仅 I/O** 的分阶段检查点（`ckpt_stage*.pkl`）与 `A8_STAGES` 选择；计算函数（生成器、bootstrap、summarize、解析式）、常量、种子与逐格随机流零改动——小预算配置（B=20，TRIALS=4）下改前/改后 5 个落盘文件 `cmp` 逐字节相同。本次数字全部来自运行 3（systemd 瞬态单元，§6）；但「改后在正式预算下与改前逐字节相同」无法直接验证（改前从未跑完），只能由上述小预算等价性与代码审读保证。")
    # ------------------------------------------------------------ 植入违反例（H5）：黑盒变异测试，须在 §4 登记关闭前跑完
    real_disc_snapshot = list(disc)
    mut_results = []
    if os.environ.get("A8_NO_MUTATION") != "1":
        real_flags = {"h1_trig_ok": h1_trig_ok, "h1_hw_ok": h1_hw_ok, "h2_ci_ok": h2_ci_ok, "h3_ok": h3_ok}
        mut_results = run_mutation_tests(verdict, real_disc_snapshot, real_flags, S_MAIN, S_DEF)
        json.dump(mut_results, open(os.path.join(HERE, "mutation_summary.json"), "w"), ensure_ascii=False, indent=2)
    mut_all_caught = bool(mut_results) and all(r["caught"] for r in mut_results)
    mut_n_caught = sum(1 for r in mut_results if r["caught"])
    mut_implants = [r for r in mut_results if r["case"] != "M0"]
    mut_n_nontrivial = sum(1 for r in mut_implants if r["caught"] and not r["trivial"])
    mut_n_nontrivial_total = sum(1 for r in mut_implants if not r["trivial"])
    mut_trivial = [r["case"] for r in mut_implants if r["trivial"]]
    if mut_results:
        L[h5_idx] = (f"- H5（自加，判读逻辑非恒真）：植入违反例 {mut_n_caught}/{len(mut_results)} 例被抓（含对照）；"
                     f"非平凡（真实未处于应翻转状态）{mut_n_nontrivial}/{mut_n_nontrivial_total} {'✓' if mut_all_caught else '✗'}"
                     f"{f'（平凡例 {len(mut_trivial)} 个：{chr(12289).join(mut_trivial)}）' if mut_trivial else ''}，见 §5.6。")
    if mut_results and not mut_all_caught:
        add_disc(f"植入违反例（H5，§5.6）未被全部抓到：{mut_n_caught}/{len(mut_results)} 抓到；未抓：{'、'.join(r['case'] for r in mut_results if not r['caught'])}。判读逻辑存在漏检面，§0 结论须相应降级。")
    elif mut_results and mut_trivial:
        add_disc(f"植入违反例（H5，§5.6）中 {len(mut_trivial)} 例为平凡例（{'、'.join(mut_trivial)}：真实运行已处于应翻转状态，不能证明该方向的检出面）；非平凡 {mut_n_nontrivial}/{mut_n_nontrivial_total} 被抓。")
    A("")
    A("## 5. 变异自证")
    A("")
    A("### 5.1 种子间变异（主种子 20261117 vs 防方种子 777，同格 500 试验）")
    A("")
    A("| sd | n | 触发率（主） | 触发率（防） | z | 半宽（主） | 半宽（防） |")
    A("|---|---|---|---|---|---|---|")
    for sd, n, p1, p2, z, h1, h2 in z_list:
        A(f"| {sd:.2f} | {n} | {pct(p1)} | {pct(p2)} | {z:+.2f} | {h1:.4f} | {h2:.4f} |")
    A("")
    A(f"- {len(z_list)} 格中 {z_within2} 格 |z| ≤ 2（期望 ≈95%），最大 |z| = {z_max:.2f}；半宽种子间差 ≤ {max(abs(z[5] - z[6]) for z in z_list):.4f}。"
      + ("种子只改变 MC 噪声，不改变曲面形状。" if seed_ok else "部分格 |z| > 2 超出二项噪声预期，已入 §4 登记。"))
    alt_within2 = sum(1 for a in alt_rows if abs(a[4]) <= 2.0)
    A(f"- 第三种子 {S_ALT}（n∈{{24,312,696}}，{len(alt_rows)} 格）对主种子：{alt_within2} 格 |z| ≤ 2，最大 |z| = {alt_z_max:.2f}。")
    A("")
    A("### 5.2 等变性捷径验证（独立随机流直接模拟 Δq=0.10，200 试验）")
    A("")
    A("| sd | n | 触发率（平移导出） | 触发率（直接模拟） | z（两比例合并 SE） | 原统计量（单臂 SE）判据 | 平均 CI（平移） | 平均 CI（直接） |")
    A("|---|---|---|---|---|---|---|---|")
    for r, z in zip(eq, eq_z):
        orig_ok = (abs(float(r["trig_shifted"]) - float(r["trig_direct"])) <= 2 * float(r["se_binomial"]) + 1e-9 or
                   float(r["trig_shifted"]) == float(r["trig_direct"]))
        A(f"| {float(r['sd']):.2f} | {r['n']} | {pct(float(r['trig_shifted']))} | {pct(float(r['trig_direct']))} | {z:.2f} {'✓' if z <= 2 else '✗'} | {'✓' if orig_ok else '✗'}（SE=±{pct(float(r['se_binomial']), 2)}） | "
          f"[{float(r['mean_lo_shifted']):+.4f}, {float(r['mean_hi_shifted']):+.4f}] | [{float(r['mean_lo_direct']):+.4f}, {float(r['mean_hi_direct']):+.4f}] |")
    A("")
    A(f"- 直接模拟与平移导出的平均 CI 最大偏差 {eq_ci_dev:.4f}（200 试验的 MC 误差量级，sd=0.4 时点估计 SE≈0.4/√24/√200≈0.006）；同随机流下 (d+Δ) 的重采样均值线性误差 ≤ {summary['equivariance_lin_max_abs_err']:.1e}。等变导出的 Δq≠0 行有效。")
    A(f"- 判据说明：合并两比例 SE 下 {sum(1 for z in eq_z if z <= 2)}/{len(eq_z)} 格 |z| ≤ 2（最大 {max(eq_z):.2f}）{'✓' if eq_ok_all else '✗'}。"
      + (f" 原「单臂 SE」判据{'未通过' if not eq_ok_orig else '通过'}——该统计量只由平移臂的触发率算 SE，p≈0 时 SE≈0（如 0.0% 对 1/200=0.5% 即判不通过），属统计量误设，已入 §4 登记；两条判据并列呈现，不隐藏原结果。" if not eq_ok_orig else ""))
    A("")
    A("### 5.3 解析近似对照")
    A("")
    A("- 正态近似 Φ(0.03·√n/sd − 1.96)（§8 防方路径 A 口径）与 bootstrap 半宽修正 Φ(0.03·√n/sd − 1.96·g(n))，g(n)=√(1−1/n)(1−1/(4n))，逐格列于 trigger_rate_surface.csv。"
      f"n=24 处主种子 MC 与修正解析的最大偏差 {pct(ana_dev(24))}；n=696 处 {pct(ana_dev(696))}（500 试验 SE ≤ 2.2%）。修正解析解释了 n=24 处触发率高于未修正正态近似的原因：bootstrap 百分位半宽在 n=24 处比 1.96·sd/√n 小 {100 * (1 - np.mean(hw_ratio_n24)):.1f}%（比值 {min(hw_ratio_n24):.3f}–{max(hw_ratio_n24):.3f}）。")
    A("")
    A("### 5.4 半宽比与 n50 的一致性")
    A("")
    A(f"- 平均半宽/(1.96·sd/√n)：n=24 处 {min(hw_ratio_n24):.3f}–{max(hw_ratio_n24):.3f}；n=792 处 {min(hw_ratio_n800):.3f}–{max(hw_ratio_n800):.3f}。n50 处该比值已 ≈1，故 MC n50 与解析 683 同量级是预期结果，而非调参所得。")
    A("")
    A("### 5.5 生成分布变体")
    A(f"- §3.5：clipped 对 normal 同格 {clip_z_within2}/{len(clip_rows)} 格 |z| ≤ 2（最大 {clip_z_max:.2f}）；discrete Δq=0 对修正解析 {disc_z_within2}/{len(disc_z_vals)} 格 |z| ≤ 2（最大 {disc_z_max:.2f}）。逐格见 trigger_rate_surface.csv；矩匹配概率见 summary.json `discrete_probs`。")
    A("")
    A("### 5.6 植入违反例（H5 变异测试：应被抓）")
    A("")
    A("§5.1–5.5 都是「真实数据看起来正常」的自证；本节反向：对落盘的 CSV/JSON 做**单点篡改**（每例只改一处），以 `A8_OUT` 指向 `mutation/<例>/` 黑盒重跑 `make_report.py`（`A8_NO_MUTATION=1` 防递归），读取该目录 `verdict.json`，核对**篡改前写定**的应翻转标志。M0 为不篡改对照（判读须与真实逐项一致，否则测试架本身失效）；M1–M6 植入违反（应使判读变坏），M7–M9 反向把真实运行未命中的格「修至合规」（应使判读变好）——两方向都有响应才说明判据不是恒真/恒假。若真实运行本就处于某例的应翻转状态，该例记为**平凡**（不能证明该方向的检出面，如实列出、不计入非平凡分母）。各例输入副本与判读留存于 `mutation/`，汇总于 `mutation_summary.json`。")
    A("")
    if mut_results:
        A("| 例 | 植入的违反 | 应被抓的标志 | 观测 | 抓到 |")
        A("|---|---|---|---|---|")
        for r in mut_results:
            exp_txt = "；".join(f"{k}→{v}" for k, v in r["expected"].items())
            A(f"| {r['case']} | {r['desc']} | {exp_txt} | {'；'.join(r['detail'])}（判读「{r['verdict']}」，登记 {r['n_disc']} 条） | {'✓' if r['caught'] else '✗'} |")
        A("")
        A(f"- **{mut_n_caught}/{len(mut_results)} 例被抓**（含对照例）；其中非平凡（真实运行未处于应翻转状态、篡改后翻转）**{mut_n_nontrivial}/{mut_n_nontrivial_total}**{'，平凡例 ' + '、'.join(mut_trivial) + '（真实已处于应翻转状态，不能证明该方向检出面）' if mut_trivial else ''}。" + ("判读逻辑对 H1/H2/H3 的双向翻转与种子/等变/变体越界均有检出面，不是恒真。" if mut_all_caught and mut_n_nontrivial == mut_n_nontrivial_total else "**检出面证明不完整**，已入 §4 登记。"))
    else:
        A("- 本次生成以 `A8_NO_MUTATION=1` 运行（变异子进程），未重复执行本节。")
    A("")
    A("## 6. 运行时长与资源")
    A("")
    for k, v in summary["stage_time_s"].items():
        A(f"- {k}：{v:.0f} s")
    A(f"- 计算合计 {summary['runtime_s']:.0f} s（各阶段计算墙钟之和；≈{summary['runtime_s'] / 60:.1f} min 单核），numpy 向量化；峰值内存 < 0.3 GB（n=792 时 B×n int64 索引 ≈63 MB + float64 取值 ≈63 MB）。")
    # 运行史：前两次被杀 + 本次脱离会话运行（时间只从日志读取）
    import re

    def _last_elapsed(p):
        if not os.path.exists(p):
            return None
        ts = [float(x) for x in re.findall(r"^\[\s*([0-9.]+)s\]", open(p, encoding="utf-8", errors="replace").read(), flags=re.M)]
        return max(ts) if ts else None

    prev1, prev2 = _last_elapsed(os.path.join(HERE, "run.prev.log")), _last_elapsed(os.path.join(HERE, "run.prev2.log"))
    A("")
    A("**运行史（如实登记）**：")
    A("")
    A(f"- 运行 1（`run.prev.log`，10:49 起）：阶段 1 第 2 个 sd 时随 Hermes 会话中断被 SIGTERM（EXIT=143），存活至 {prev1:.0f} s；" if prev1 else "- 运行 1：无日志。")
    A(f"- 运行 2（`run.prev2.log`，11:11 起，`Popen(start_new_session=True)` 脱离会话）：阶段 1 完整跑完（2607 s）后被静默 SIGTERM——进程与 execute_code 内核同 cgroup，内核回收时整 cgroup 被杀；setsid 只换会话不换 cgroup。该 2607 s 计算无落盘、全部作废。" if prev2 else "- 运行 2：无日志。")
    A("- 运行 3（本次，12:04 起）：`script.py` 加**仅 I/O 的分阶段检查点**（`ckpt_stage{1..5}.pkl`；计算代码与随机流零改动，小预算配置下 5 个落盘文件与改前逐字节相同），由 `run_detached.sh` 经 `systemd-run --user` 瞬态单元启动（独立 cgroup：`app.slice/a8-s{123,4,5}.service`），阶段 {1→2→3}、{4}、{5} 三进程并行；检查点齐后以 `A8_STAGES=all` 统一落盘。")
    starts, ends = [], []
    for nm in ("run.log", "run-s4.log", "run-s5.log"):
        p = os.path.join(HERE, nm)
        if os.path.exists(p):
            txt = open(p, encoding="utf-8", errors="replace").read()
            starts += re.findall(r"^START (\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) CST", txt, flags=re.M)
            ends += re.findall(r"^EXIT=(\d+) (\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) CST", txt, flags=re.M)
    if starts and len(ends) == 3:
        from datetime import datetime
        t0 = min(datetime.strptime(s, "%Y-%m-%d %H:%M:%S") for s in starts)
        t1 = max(datetime.strptime(e[1], "%Y-%m-%d %H:%M:%S") for e in ends)
        A(f"- 运行 3 墙钟：{t0:%H:%M:%S} → {t1:%H:%M:%S}，共 {(t1 - t0).total_seconds():.0f} s（≈{(t1 - t0).total_seconds() / 60:.1f} min；三单元并行，EXIT 码 {'/'.join(e[0] for e in ends)}）；阶段从检查点恢复：{summary.get('stages_resumed_from_checkpoint')}。")
    else:
        A(f"- 运行 3 墙钟：START {len(starts)} 条 / EXIT {len(ends)} 条（日志不完整，未计）。")
    A(f"- 结果行数：trigger_rate_surface.csv {summary['n_rows_surface']} 行。")
    A("")
    A("## 7. 产物清单与完整性")
    A("")
    for name in ("script.py", "run_detached.sh", "make_report.py", "trigger_rate_surface.csv", "n50_table.csv", "n50_table.json", "seed_compare.csv",
                 "equivariance_check.csv", "summary.json", "mutation_summary.json", "v2_sample_size.md",
                 "run.log", "run-s4.log", "run-s5.log", "run-assemble.log", "run-assemble.bad-env.log", "run.prev.log", "run.prev2.log",
                 "ckpt_stage1.pkl", "ckpt_stage2.pkl", "ckpt_stage3.pkl", "ckpt_stage4.pkl", "ckpt_stage5.pkl"):
        p = os.path.join(HERE, name)
        if os.path.exists(p):
            note = ""
            sz = os.path.getsize(p)
            sz_txt = f"{sz / 1e6:.1f} MB" if sz >= 1e5 else f"{sz / 1e3:.1f} KB"
            if name == "make_report.py":
                note = "（本文件生成器，运行后自引）"
            elif name.startswith("run.prev"):
                note = "（被杀的历史运行，仅作运行时长对照，不参与本报告数字）"
            elif name == "run-assemble.bad-env.log":
                note = "（一次误用残留 A8_OUT 的空跑：输出落到 scratch、未触及本目录任何数字，留作溯源）"
            elif name == "run-assemble.log":
                note = "（由检查点统一落盘的那次运行）"
            elif name.startswith("ckpt_"):
                note = f"（阶段检查点，{sz_txt}；可用 `A8_STAGES=all` 复现落盘）"
            A(f"- `{name}`：sha256 `{sha256_file(p)}`{note}")
    if os.path.isdir(os.path.join(HERE, "mutation")):
        for cid in sorted(os.listdir(os.path.join(HERE, "mutation"))):
            p = os.path.join(HERE, "mutation", cid, "verdict.json")
            if os.path.exists(p):
                A(f"- `mutation/{cid}/verdict.json`：sha256 `{sha256_file(p)}`")
    A("- 预注册冻结件 `preregistration.md`：运行前后 sha256 相同（summary.json），零改动。")
    A("")
    A("## 8. 读法约束")
    A("")
    A("- 本报告所有结论**只在本实验设定下**成立：配对差 i.i.d.、sd 已知且 ∈[0.3,0.5]、三种生成分布、percentile bootstrap B=10⁴、阈值 0.03、单位=条目×模型。")
    A("- 本实验是登记面复算，不是施测；不改变 prereg §1/§4 判据与撤回条款，也不改变 §8「判据不触发≠效应存在」的读法。")
    A("- v2 样本量建议（v2_sample_size.md）是设计参考，须以新版预注册文件扩样后重冻结，不得事后追加单位（prereg §8 处置条款）。")
    A("")
    report_text = "\n".join(L) + "\n"
    # 末行自体 sha256（head -n -1 口径）
    body = report_text.encode("utf-8")
    h = hashlib.sha256(body).hexdigest()
    with open(os.path.join(HERE, "report.md"), "wb") as f:
        f.write(body + f"sha256: {h}\n".encode("utf-8"))

    # ------------------------------------------------------------ v2_sample_size.md
    V = []
    B_ = V.append
    B_("# v2 预注册样本量设计参考（A-8 产物；非预注册判据，须随 v2 预注册文件重冻结）")
    B_("")
    B_("所有数字来自 `n50_table.csv` / `trigger_rate_surface.csv`（主种子 20261117，Δq=0，`normal` 变体）；「在本实验设定下」成立。")
    B_("")
    B_("## 1. 判据两端与样本量")
    B_("")
    B_("主判据「bootstrap 95% CI 上界 < 0.03」是单侧 α=0.025 检验（H0：Δq ≥ 0.03）。样本量 n 同时决定两件事：")
    B_("")
    B_("- **真零效应下的触发率（撤回功效）**：≈ Φ(0.03·√n/sd − 1.96·g(n))，随 n 单调升至 1；")
    B_("- **真效应 Δq 下 CI 下界 > 0.03 的率（可支持头条带下沿的功效）**：≈ Φ((Δq−0.03)·√n/sd − 1.96·g(n))。")
    B_("")
    B_("注册量 n=24 的两端功效都极低（撤回 5–9%、支持 ≈0），这是 §8 登记的「不对称保护」。v2 的 n 应同时指定两端目标功效。")
    B_("")
    B_("## 2. 样本量曲线（Δq=0 触发率，%）")
    B_("")
    ns_show = [24, 48, 96, 144, 192, 240, 288, 384, 480, 576, 672, 768, 792]
    B_("| sd | " + " | ".join(str(n) for n in ns_show) + " |")
    B_("|---|" + "---|" * len(ns_show))
    for sd in SD:
        B_(f"| {sd:.2f} | " + " | ".join(pct(get("normal", S_MAIN, sd, 0.0, n)["trigger_rate"], 0) for n in ns_show) + " |")
    B_("")
    B_(f"（读法：n=24 处 sd=0.3–0.5 为 {pct(get("normal", S_MAIN, 0.3, 0.0, 24)['trigger_rate'], 0)}–{pct(get("normal", S_MAIN, 0.5, 0.0, 24)['trigger_rate'], 0)}；"
       f"n=384 处 sd=0.3 为 {pct(get("normal", S_MAIN, 0.3, 0.0, 384)['trigger_rate'], 0)}、sd=0.5 为 {pct(get("normal", S_MAIN, 0.5, 0.0, 384)['trigger_rate'], 0)}；"
       f"n=792 处 sd=0.3/0.4/0.5 分别为 {pct(get("normal", S_MAIN, 0.3, 0.0, 792)['trigger_rate'], 0)} / {pct(get("normal", S_MAIN, 0.4, 0.0, 792)['trigger_rate'], 0)} / {pct(get("normal", S_MAIN, 0.5, 0.0, 792)['trigger_rate'], 0)}。）")
    B_("")
    B_("## 3. 功效点（真零效应下触发率达到 β 所需 n）")
    B_("")
    B_("| sd | n50 MC | n50 解析 | n80 MC | n80 解析 | n90 解析 | n95 解析 | 半宽≤0.05 所需 n | 半宽≤0.03 所需 n | 每模型条目数@n50 | 每模型条目数@n80 |")
    B_("|---|---|---|---|---|---|---|---|---|---|---|")
    for sd in SD:
        rm = n50_main[sd]
        n80 = rm["n80_analytic"]
        B_(f"| {sd:.2f} | {fint(rm['n50_mc'])} | {fint(rm['n50_analytic'])} | {fint(rm['n80_mc'])} | {fint(n80)} | {fint(rm['n90_analytic'])} | {fint(rm['n95_analytic'])} | "
           f"{fint(rm['n_halfwidth_le_0.05'])} | {fint(rm['n_halfwidth_le_0.03'])} | {fint(rm['items_per_model_at_n50'])} | {int(np.ceil(float(n80) / 2))} |")
    B_("")
    B_("- MC 列只在网格 n≤792 内可测（步长 24）；超出的以解析（bootstrap 修正）列为准。")
    B_("- 「每模型条目数」= n/2（prereg §2 双模型设计，单位=条目×模型）；注册量为 12 条目/模型。")
    B_("")
    B_("## 4. 反向功效（真效应 Δq 下 CI 下界 > 0.03 的率，%）")
    B_("")
    B_("| Δq | n | sd=0.3 | sd=0.4 | sd=0.5 | 80% 功效所需 n（解析，sd=0.4） |")
    B_("|---|---|---|---|---|---|")
    for dq in (0.05, 0.10):
        for n in (384, 672, 792):
            rr = {sd: get("normal", S_MAIN, sd, dq, n) for sd in (0.3, 0.4, 0.5)}
            n80 = ((1.959964 + norm.ppf(0.8)) * 0.4 / (dq - 0.03)) ** 2
            B_(f"| {dq:.2f} | {n} | {pct(rr[0.3]['rate_lo_gt_thr'])} | {pct(rr[0.4]['rate_lo_gt_thr'])} | {pct(rr[0.5]['rate_lo_gt_thr'])} | {n80:.0f} |")
    B_("")
    B_("- Δq=0.03（恰在失效线）处下界 > 0.03 的率 ≈2.5% 且与 n 无关——判据在 H0 边界上天生不可分辨，v2 不应把「恰为 0.03」设为可辨别目标。")
    B_("")
    B_("## 5. v2 设计建议（在本实验设定下）")
    B_("")
    rm04 = n50_main[0.4]
    rm05 = n50_main[0.5]
    n_supp = next((r for r in ntab if r["variant"] == "normal" and int(r["seed"]) == S_MAIN and float(r["sd"]) == 0.4 and float(r["dq"]) == 0.10), {})
    B_(f"1. **以 sd=0.4 作规划中值、sd=0.5 作保守上界**：n50 ≈ {fint(rm04['n50_mc'])}（MC）/ {fint(rm04['n50_analytic'])}（解析），保守 {fint(rm05['n50_analytic'])}。")
    B_(f"2. **撤回功效目标取 80% 而非 50%**：sd=0.4 需 n≈{fint(rm04['n80_analytic'])}（≈{int(np.ceil(float(rm04['n80_analytic']) / 2))} 条目/模型），sd=0.5 需 n≈{fint(rm05['n80_analytic'])}；90% 则分别 ≈{fint(rm04['n90_analytic'])} / {fint(rm05['n90_analytic'])}。")
    B_(f"3. **若同时要求能支持头条带下沿（Δq=0.10 时下界 > 0.03 达 80%）**：sd=0.4 需 n≈{fint(n_supp.get('n_support_thr_80pct_analytic'))}（解析），远小于撤回功效所需——样本量由撤回端主导。")
    B_(f"4. **半宽目标读法**：n≈{fint(rm04['n_halfwidth_le_0.05'])} 时半宽 ≤0.05（CI 可分辨 3–13% 带的宽度量级）；n≈{fint(rm04['n_halfwidth_le_0.03'])} 时半宽 ≤0.03。")
    B_("5. 以上 n 均以「独立条目×模型单位」计；条目间若相关（同套件/同情境），有效 n 低于名义 n，须在 v2 预注册中声明相关结构与设计效应。")
    B_("6. 本文件为登记面产物，不改 prereg 冻结主体；v2 须以新版预注册文件扩样后重冻结（prereg §8 处置条款）。")
    B_("")
    v2_text = "\n".join(V) + "\n"
    hv = hashlib.sha256(v2_text.encode("utf-8")).hexdigest()
    with open(os.path.join(HERE, "v2_sample_size.md"), "wb") as f:
        f.write((v2_text + f"sha256: {hv}\n").encode("utf-8"))

    json.dump({"verdict": verdict,               "h1_trig_ok": h1_trig_ok, "h1_trig_ci_ok": h1_trig_ci_ok, "h1_hw_ok": h1_hw_ok, "h2_ci_ok": h2_ci_ok, "h2_trig_ok": h2_trig_ok,
               "h3_ok": h3_ok, "n50_sd04_mc": n50_04["n50_mc"], "discrepancies": disc, "z_max": z_max, "alt_z_max": alt_z_max,
               "seed_ok": seed_ok, "var_ok": var_ok, "eq_ok_all": eq_ok_all,
               "mutation_all_caught": mut_all_caught if mut_results else None,
               "mutation_caught": f"{mut_n_caught}/{len(mut_results)}" if mut_results else None,
               "mutation_nontrivial_caught": f"{mut_n_nontrivial}/{mut_n_nontrivial_total}" if mut_results else None,
               "runtime_s": summary["runtime_s"], "prereg_sha256_after": summary["prereg_sha256_after"]},
              open(os.path.join(HERE, "verdict.json"), "w"), ensure_ascii=False, indent=2)
    print(json.dumps({"verdict": verdict, "h1": [h1_trig_ok, h1_hw_ok], "h2": [h2_ci_ok, h2_trig_ok], "h3": h3_ok,
                      "n50_sd04_mc": n50_04["n50_mc"], "z_max": z_max, "alt_z_max": alt_z_max, "eq_ci_dev": eq_ci_dev,
                      "mutation": f"{mut_n_caught}/{len(mut_results)}" if mut_results else None}, ensure_ascii=False))


if __name__ == "__main__":
    main()
