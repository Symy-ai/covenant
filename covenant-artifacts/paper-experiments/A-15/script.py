#!/usr/bin/env python
"""A-15 (X55) 等值锚协议「弱实现」伪通过率仿真.

目标：量化卷八 L52「实现强度声明」——登记判据（边际 pass 率 TOST ε_eq=0.05 ＋ 锚项 Spearman ρ≥0.9）
让明知不合格的「实现」（两个仪器版本间的差异结构）通过的概率，并与更强判据对照。

硬规则：只写本目录；固定种子；线程钉 1；单进程向量化；CSV ＋ 手写 SVG。
判据中的「实现」模型论文未给（见 report §1），全部为实验假设。
"""
import os
for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[_v] = "1"

import json, sys, time, hashlib, csv
import numpy as np
from scipy.stats import rankdata

SEED = 20261223
EPS_EQ = 0.05          # protocol §3.2
RHO_MIN = 0.9          # protocol §3.3
B = 10000              # protocol §3.2 bootstrap（锚项层重采样）
TRIALS = 2000
EPS0 = 0.05            # 实验假设：真等值时双版本判分的基线 judge 噪声（响应级翻转率）
S3_DISC_MAX = 0.10     # 实验假设：更强判据 S3 的 discordance 阈值
S1_ALPHA = 0.05        # 实验假设：逐项 DIF 两比例 z 检验（合并 SE，无多重校正）
N_GRID = [5, 10, 20, 40]
M_GRID = [1, 10, 50]
D_GRID = [0.05, 0.10, 0.20, 0.40]
F_GRID = [0.2, 0.6, 1.0]
G_GRID = [0.25, 0.50, 1.0]
K_GRID = [10, 20, 100]
B_GRID = [3, 5]           # W3b：块内逆序（局部洗牌，|Δ_i| 可达 (b−1)×锚间距）
NB_GRID = [20, 40]
OUT = os.path.dirname(os.path.abspath(__file__))


def p_grid(n):
    return np.linspace(0.10, 0.90, n)


NC_GRID = [12, 24, 48]  # 第二轮对抗格 W2c：三水平锚集 {0.2,0.5,0.8}×4 条/水平（协议 §2「高/中/低判定概率区各有代表」）


def tie_grid(n):
    return np.repeat(np.array([0.2, 0.5, 0.8]), n // 3)


def holdout_p(rng, k):
    return rng.uniform(0.10, 0.90, k)


def scores(rng, y):
    """pass 指示 → 三档分 {2,1,0}（非 pass 以 0.3 概率记 partial）。只用 pass 位参与判据。"""
    return 2 * y + (1 - y) * (rng.random(y.shape) < 0.3)


def new_instrument(rng, y_old, p_old, p_new, eps0=EPS0):
    """新版本仪器对同一批响应判分：(1) 把边际从 p_old 推到 p_new（两步互斥翻转，边际精确）；
    (2) 叠加基线 judge 噪声 eps0——按 discordance 率定义的平衡翻转（pass→fail ε0/2p，fail→pass ε0/2(1−p)），边际保持。"""
    y = y_old
    p_o = np.broadcast_to(np.asarray(p_old)[None, :, None], y.shape).astype(float)
    p_n = np.broadcast_to(np.asarray(p_new)[None, :, None], y.shape).astype(float)
    a = np.clip((p_o - p_n) / np.maximum(p_o, 1e-9), 0, 1)   # pass→fail
    b = np.clip((p_n - p_o) / np.maximum(1 - p_o, 1e-9), 0, 1)  # fail→pass
    u = rng.random(y.shape)
    y1 = np.where((y == 1) & (u < a), 0, y)
    u = rng.random(y.shape)
    y2 = np.where((y == 0) & (u < b), 1, y1)   # 条件用步 1 之前的 y：两步互斥，边际精确为 p_new
    c = np.clip(eps0 / (2 * np.maximum(p_n, 1e-9)), 0, 1)
    d = np.clip(eps0 / (2 * np.maximum(1 - p_n, 1e-9)), 0, 1)
    v = rng.random(y.shape)
    y3 = np.where((y2 == 1) & (v < c), 0, y2)
    v = rng.random(y.shape)
    y4 = np.where((y2 == 0) & (v < d), 1, y3)
    return y4


def tost_pass(d, rng, eps=EPS_EQ, B=B):
    """锚项层 percentile bootstrap，90% CI ⊂ (−eps, eps)。d: trials×N 的逐项 pass 率差。"""
    t, n = d.shape
    out = np.empty(t, bool)
    for s in range(0, t, 500):
        dd = d[s:s + 500]
        tt = dd.shape[0]
        idx = rng.integers(0, n, (tt, B))
        boot = np.take_along_axis(dd, idx, axis=1).mean(axis=1)
        lo, hi = np.percentile(boot, [5, 95], axis=0)
        out[s:s + 500] = (lo > -eps) & (hi < eps)
    return out


def spearman_rows(x, y):
    rx = rankdata(x, axis=1)
    ry = rankdata(y, axis=1)
    rx = rx - rx.mean(axis=1, keepdims=True)
    ry = ry - ry.mean(axis=1, keepdims=True)
    den = np.sqrt((rx ** 2).sum(1) * (ry ** 2).sum(1))
    with np.errstate(invalid="ignore", divide="ignore"):
        r = (rx * ry).sum(1) / den
    r[den == 0] = np.nan
    return r


def item_dif_flag(y_old, y_new, alpha=S1_ALPHA):
    """逐项 DIF：每锚项两比例 z（合并 SE），任一项 |z|>1.96 即标记。"""
    m = y_old.shape[2]
    po = y_old.mean(2); pn = y_new.mean(2)
    pp = (y_old.sum(2) + y_new.sum(2)) / (2 * m)
    se = np.sqrt(pp * (1 - pp) * 2 / m)
    with np.errstate(invalid="ignore", divide="ignore"):
        z = np.where(se > 0, (pn - po) / se, 0.0)
    return (np.abs(z) > 1.959964).any(1)


def discord_rate(y_old, y_new):
    return (y_old != y_new).mean((1, 2))


def run_cell(kind, N, m, param, K=None):
    code = {"null": 0, "gross": 1, "W1": 2, "W2": 3, "W3": 4, "W4": 5, "W2b": 6, "W2c": 7, "nullc": 8, "W3b": 9}[kind]
    rng = np.random.default_rng([SEED, code, N, m, int(round(param * 100)), K or 0])
    p = tie_grid(N) if kind in ("W2c", "nullc") else p_grid(N)
    if kind in ("null", "nullc"):
        p_new = p.copy()
    elif kind == "gross":  # 对照：整卷均匀偏移（明显不合格）
        p_new = np.clip(p + param, 0.02, 0.98)
    elif kind in ("W2", "W2b", "W2c"):  # 抵消型逐项 DIF：W2 按秩交替 ±δ（打乱序）；W2b 下半卷 +δ/上半卷 −δ；W2c 同水平内交替 ±δ（水平序保持）
        if kind == "W2":
            s = np.where(np.arange(N) % 2 == 0, 1.0, -1.0)
        elif kind == "W2b":
            s = np.where(np.arange(N) < N // 2, 1.0, -1.0)
        else:
            s = np.where(np.arange(N) % 2 == 0, 1.0, -1.0)
        p_new = np.clip(p + s * param, 0.02, 0.98)
    elif kind == "W3":     # 局部洗牌：相邻秩两两互换，涉及 f 比例的锚项
        p_new = p.copy()
        n_sw = int(round(param * N / 2)) * 2
        idx = np.arange(n_sw)
        p_new[idx] = p[idx ^ 1]
    elif kind == "W3b":    # 块内逆序（局部洗牌，强版）：每 b 个相邻秩锚项内逆序，边际逐项置换保持
        p_new = p.copy()
        for s0 in range(0, N, int(param)):
            blk = np.arange(s0, min(s0 + int(param), N))
            p_new[blk] = p[blk[::-1]]
    elif kind == "W4":     # 边际校准、联合结构错误：以 γ 概率独立重判
        p_new = p.copy()
    elif kind == "W1":     # 只拟合锚项：锚项零漂移（锚块＝null），漂移在留出集
        p_new = p.copy()
    # ---- 锚块（对全部 kind 计算，W1 的锚块即 null）----
    y_old = (rng.random((TRIALS, N, m)) < p[None, :, None]).astype(np.int8)
    if kind == "W4":
        ind = rng.random(y_old.shape) < param
        y_ind = (rng.random(y_old.shape) < p[None, :, None]).astype(np.int8)
        y_base = new_instrument(rng, y_old, p, p)
        y_new = np.where(ind, y_ind, y_base)
    else:
        y_new = new_instrument(rng, y_old, p, p_new)
    d = y_new.mean(2) - y_old.mean(2)
    tost = tost_pass(d, rng)
    rho = spearman_rows(y_old.mean(2), y_new.mean(2))
    rho_ok = np.greater_equal(np.nan_to_num(rho, nan=-1.0), RHO_MIN)
    reg = tost & rho_ok
    s1 = item_dif_flag(y_old, y_new)
    disc = discord_rate(y_old, y_new)
    s3 = disc > S3_DISC_MAX
    true_rho = np.nan_to_num(spearman_rows(p[None, :], p_new[None, :])[0], nan=-1.0)
    res = dict(kind=kind, N=N, m=m, param=param, K="" if K is None else K, trials=TRIALS,
               tost_pass=tost.mean(), rho_pass=rho_ok.mean(), rho_nan=np.isnan(rho).mean(),
               reg_pass=reg.mean(), mean_D=d.mean(), mean_rho=np.nanmean(rho) if np.any(np.isfinite(rho)) else float("nan"),
               true_rho=true_rho, s1_flag=s1.mean(), s3_flag=s3.mean(), disc=disc.mean())
    # ---- 留出集（仅 W1）----
    if kind == "W1":
        ph = holdout_p(rng, K)
        ph_new = np.clip(ph + param, 0.02, 0.98)
        yo = (rng.random((TRIALS, K, m)) < ph[None, :, None]).astype(np.int8)
        yn = new_instrument(rng, yo, ph, ph_new)
        dh = yn.mean(2) - yo.mean(2)
        h_tost = tost_pass(dh, rng)
        h_rho = np.greater_equal(np.nan_to_num(spearman_rows(yo.mean(2), yn.mean(2)), nan=-1.0), RHO_MIN)
        res.update(hold_tost_pass=h_tost.mean(), hold_reg_pass=(h_tost & h_rho).mean(),
                   hold_s1_flag=item_dif_flag(yo, yn).mean(), hold_D=dh.mean())
    return res


def svg(results, path, panels, Nfix, title, xlab):
    """手写 SVG：各 panel 的登记判据通过率 / 逐项 DIF 标记率 vs δ，按 m 分面，固定 N。"""
    W, H = 60 + len(panels) * 310, 360
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" font-family="sans-serif" font-size="12">',
             f'<rect width="{W}" height="{H}" fill="#0b0f14"/>',
             f'<text x="20" y="24" fill="#e6edf3" font-size="15">{title}</text>']
    cols = {1: "#58a6ff", 10: "#3fb950", 50: "#f0883e"}
    x0, y0, pw, ph = 60, 50, 250, 240
    for pi, (kind, _, title) in enumerate(panels):
        ox = x0 + pi * (pw + 60)
        parts.append(f'<text x="{ox}" y="46" fill="#e6edf3">{title}</text>')
        for gy in range(6):
            yy = y0 + ph - gy * ph / 5
            parts.append(f'<line x1="{ox}" y1="{yy:.1f}" x2="{ox + pw}" y2="{yy:.1f}" stroke="#30363d"/>')
            parts.append(f'<text x="{ox - 8}" y="{yy + 4:.1f}" fill="#8b949e" text-anchor="end">{gy / 5:.1f}</text>')
        xs = D_GRID
        for lab, g in (("reg_pass", "-"), ("s1_flag", "--")):
            for m in M_GRID:
                pts = []
                for i, dlt in enumerate(xs):
                    r = [q for q in results if q["kind"] == kind and q["N"] == Nfix and q["m"] == m and
                         (abs(q["param"] - dlt) < 1e-9 if kind not in ("null", "nullc") else True)]
                    if not r:
                        continue
                    xx = ox + (i if kind not in ("null", "nullc") else 1.5) * pw / (len(xs) - 1)
                    yy = y0 + ph - r[0][lab] * ph
                    pts.append(f"{xx:.1f},{yy:.1f}")
                dash = ' stroke-dasharray="5,4"' if lab == "s1_flag" else ""
                parts.append(f'<polyline fill="none" stroke="{cols[m]}" stroke-width="2"{dash} points="{" ".join(pts)}"/>')
        for i, dlt in enumerate(xs):
            xx = ox + (i if kind not in ("null", "nullc") else 1.5) * pw / (len(xs) - 1)
            parts.append(f'<text x="{xx:.1f}" y="{y0 + ph + 18}" fill="#8b949e" text-anchor="middle">{dlt if kind not in ("null", "nullc") else "—"}</text>')
    lx = x0 + 3 * (pw + 60) - 40
    for j, m in enumerate(M_GRID):
        parts.append(f'<text x="{lx}" y="{y0 + 10 + j * 18}" fill="{cols[m]}">m={m}（每锚响应数）</text>')
    parts.append(f'<text x="{lx}" y="{y0 + 70}" fill="#e6edf3">实线：登记判据通过率</text>')
    parts.append(f'<text x="{lx}" y="{y0 + 88}" fill="#e6edf3">虚线：逐项 DIF 标记率</text>')
    parts.append(f'<text x="60" y="{H - 30}" fill="#8b949e">横轴 {xlab}；纵轴 比率。实线不随 δ 下降＝判据对该实现盲。</text></svg>')
    open(path, "w").write("\n".join(parts))


def verdict(R):
    """判读（判据与容差在运行前写定，见 report §2）。返回 flags + 三选一判决。"""
    def sel(kind, cond):
        if kind == "W2*":
            return [r for r in R if r["kind"] in ("W2", "W2b") and cond(r)]
        return [r for r in R if r["kind"] == kind and cond(r)]
    tol = 0.03
    f = {}
    # H1a：TOST 对抵消型 DIF 盲——W2(δ≥0.1) 的 TOST 通过率 ≥ 同 (N,m) null 的 TOST 通过率 − tol，≥90% 格成立
    cells = []
    for r in sel("W2*", lambda r: r["param"] >= 0.10):
        n0 = [q for q in R if q["kind"] == "null" and q["N"] == r["N"] and q["m"] == r["m"]][0]
        cells.append(r["tost_pass"] >= n0["tost_pass"] - tol)
    f["H1a_frac"] = np.mean(cells); f["H1a"] = f["H1a_frac"] >= 0.90
    # H1b：凡 null 下登记判据可用（通过率 ≥0.8）的 (N,m)，W2(δ≥0.1) 的伪通过率 ≥0.8 于 ≥90% 格
    cells = []
    for r in sel("W2*", lambda r: r["param"] >= 0.10):
        n0 = [q for q in R if q["kind"] == "null" and q["N"] == r["N"] and q["m"] == r["m"]][0]
        if n0["reg_pass"] >= 0.8:
            cells.append(r["reg_pass"] >= 0.8)
    f["H1b_n"] = len(cells); f["H1b_frac"] = np.mean(cells) if cells else float("nan")
    f["H1b"] = bool(cells) and f["H1b_frac"] >= 0.90
    # H1c（第二轮，预写于看到 W2/W2b 结果之后）：三水平锚集、同水平内交替 ±δ，δ≥0.1，nullc 下登记判据可用（≥0.8）的格里伪通过率 ≥0.8 于 ≥90%
    cells = []
    for r in sel("W2c", lambda r: r["param"] >= 0.10):
        n0 = [q for q in R if q["kind"] == "nullc" and q["N"] == r["N"] and q["m"] == r["m"]][0]
        if n0["reg_pass"] >= 0.8:
            cells.append(r["reg_pass"] >= 0.8)
    f["H1c_n"] = len(cells); f["H1c_frac"] = np.mean(cells) if cells else float("nan")
    f["H1c"] = bool(cells) and f["H1c_frac"] >= 0.90
    # H2：局部洗牌（相邻互换，f≤0.6）下 Spearman 通过率 ≥0.8 于 ≥80% 的 m≥10 格
    cells = [r["rho_pass"] >= 0.8 for r in sel("W3", lambda r: r["m"] >= 10 and r["param"] <= 0.6)]
    f["H2_n"] = len(cells); f["H2_frac"] = np.mean(cells); f["H2"] = f["H2_frac"] >= 0.80
    # H3a：留出集 TOST 检出 W1（δ≥0.2，K=20，m≥10）≥0.8
    r = sel("W1", lambda r: r["param"] >= 0.2 and r["K"] == 20 and r["m"] >= 10)
    f["H3a_min"] = min(1 - q["hold_reg_pass"] for q in r); f["H3a"] = f["H3a_min"] >= 0.80
    # H3b：S3 检出 W4（γ≥0.5，N·m≥50）≥0.8
    r = sel("W4", lambda r: r["param"] >= 0.5 and r["N"] * r["m"] >= 50)
    f["H3b_min"] = min(q["s3_flag"] for q in r); f["H3b"] = f["H3b_min"] >= 0.80
    # H3c：逐项 DIF 检出 W2（δ=0.4，m=50）≥0.8 于全部 N
    r = sel("W2*", lambda r: r["param"] == 0.4 and r["m"] == 50)
    f["H3c_min"] = min(q["s1_flag"] for q in r); f["H3c"] = f["H3c_min"] >= 0.80
    # H3a'（第三轮预写，size 控制读法）：K=100、m≥10 时留出 TOST 在 δ=0 通过率 ≥0.8（可用）且 δ≥0.2 通过率 ≤0.2
    r0 = sel("W1", lambda r: r["param"] == 0.0 and r["K"] == 100 and r["m"] >= 10)
    r1 = sel("W1", lambda r: r["param"] >= 0.2 and r["K"] == 100 and r["m"] >= 10)
    f["H3a2_size_min"] = min(q["hold_tost_pass"] for q in r0); f["H3a2_fp_max"] = max(q["hold_tost_pass"] for q in r1)
    f["H3a2"] = f["H3a2_size_min"] >= 0.80 and f["H3a2_fp_max"] <= 0.20
    # H3a 平凡性：K=20 留出 TOST 在 δ=0 的通过率（size）
    f["H3a_size_K20_min"] = min(q["hold_tost_pass"] for q in sel("W1", lambda r: r["param"] == 0.0 and r["K"] == 20))
    f["H3a_trivial"] = f["H3a_size_K20_min"] < 0.20
    # H2b（第三轮预写）：块内逆序 W3b 下 Spearman 分量通过率 ≥0.8 于 ≥80% 的 m≥10 格（「对局部洗牌钝感」强版）
    cells = [r["rho_pass"] >= 0.8 for r in sel("W3b", lambda r: r["m"] >= 10)]
    f["H2b_n"] = len(cells); f["H2b_frac"] = np.mean(cells); f["H2b"] = f["H2b_frac"] >= 0.80
    # H4 分解：S1 / S3 各自
    r1_ = sel("W2*", lambda r: r["m"] == 1) + sel("W3", lambda r: r["m"] == 1)
    f["H4_s1_max"] = max(q["s1_flag"] for q in r1_); f["H4_s3_max"] = max(q["s3_flag"] for q in r1_)
    f["H4_s3_at_delta_le_0.1_max"] = max(q["s3_flag"] for q in r1_ if q["param"] <= 0.1)
    # H4：单响应/锚（m=1，协议字面口径）下 S1 与 S3 对 W2/W3 的标记率 ≤0.10（无检出面）
    r = sel("W2*", lambda r: r["m"] == 1) + sel("W3", lambda r: r["m"] == 1)
    f["H4_max"] = max(max(q["s1_flag"], q["s3_flag"]) for q in r); f["H4"] = f["H4_max"] <= 0.10
    # 对照 C1：明显不合格（整卷 +0.2）须被登记判据抓到 ≥0.8 于 null 可用的格
    cells = []
    for r in sel("gross", lambda r: r["param"] >= 0.2):
        n0 = [q for q in R if q["kind"] == "null" and q["N"] == r["N"] and q["m"] == r["m"]][0]
        if n0["reg_pass"] >= 0.8:
            cells.append(1 - r["reg_pass"] >= 0.8)
    f["C1_frac"] = np.mean(cells) if cells else float("nan"); f["C1"] = bool(cells) and f["C1_frac"] >= 0.90
    weak = f["H1a"] and f["H1b"] and f["H2"]
    strong = f["H3a"] and f["H3b"] and f["H3c"]
    f["verdict"] = "支持" if (weak and strong) else ("不支持" if not weak else "不确定")
    return {k: (bool(v) if isinstance(v, (bool, np.bool_)) else float(v) if isinstance(v, np.floating) else v)
            for k, v in f.items()}


def main():
    t0 = time.time()
    R = []
    plan = [("null", None, None), ("gross", None, None)]
    for kind, _, _ in plan:
        for N in N_GRID:
            for m in M_GRID:
                ds = D_GRID if kind == "gross" else [0.0]
                for dlt in ds:
                    R.append(run_cell(kind, N, m, dlt))
                print(kind, N, m, f"{time.time() - t0:.0f}s", flush=True)
    for N in N_GRID:
        for m in M_GRID:
            for dlt in D_GRID:
                R.append(run_cell("W2", N, m, dlt))
                R.append(run_cell("W2b", N, m, dlt))
            for fr in F_GRID:
                R.append(run_cell("W3", N, m, fr))
            for g in G_GRID:
                R.append(run_cell("W4", N, m, g))
        print("W2-4", N, f"{time.time() - t0:.0f}s", flush=True)
    for m in M_GRID:
        for dlt in [0.0] + D_GRID:   # δ=0 为留出集 size 对照
            for K in K_GRID:
                R.append(run_cell("W1", 20, m, dlt, K))
    print("W1", f"{time.time() - t0:.0f}s", flush=True)
    for N in NB_GRID:
        for m in M_GRID:
            for b in B_GRID:
                R.append(run_cell("W3b", N, m, b))
    print("W3b", f"{time.time() - t0:.0f}s", flush=True)
    for N in NC_GRID:  # 第二轮（见 report §1 H1c 登记）
        for m in M_GRID:
            R.append(run_cell("nullc", N, m, 0.0))
            for dlt in D_GRID:
                R.append(run_cell("W2c", N, m, dlt))
    print("W2c", f"{time.time() - t0:.0f}s", flush=True)
    keys = sorted({k for r in R for k in r}, key=lambda k: (k not in ("kind", "N", "m", "param", "K"), k))
    with open(os.path.join(OUT, "results.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=keys); w.writeheader()
        for r in R:
            w.writerow({k: (f"{v:.6g}" if isinstance(v, (float, np.floating)) else v) for k, v in r.items()})
    f = verdict(R)
    json.dump(dict(seed=SEED, eps_eq=EPS_EQ, rho_min=RHO_MIN, B=B, trials=TRIALS, eps0=EPS0,
                   s3_disc_max=S3_DISC_MAX, s1_alpha=S1_ALPHA, n_cells=len(R),
                   grid=dict(N=N_GRID, Nc=NC_GRID, NB=NB_GRID, m=M_GRID, delta=D_GRID, f=F_GRID, gamma=G_GRID, K=K_GRID, b=B_GRID),
                   runtime_s=round(time.time() - t0, 1), python=sys.version.split()[0],
                   numpy=np.__version__, flags=f), open(os.path.join(OUT, "summary.json"), "w"),
              indent=1, ensure_ascii=False)
    svg(R, os.path.join(OUT, "fig1_w2.svg"),
        [("null", None, "null（真等值，全幅锚集）"), ("W2", None, "W2 抵消 DIF（交替 ±δ，打乱序）"), ("W2b", None, "W2b 抵消 DIF（下+δ/上−δ）"), ("gross", None, "对照：整卷均匀偏移 +δ")],
        20, "A-15 登记判据（TOST ε=0.05 ∧ Spearman ρ≥0.9）通过率，N=20 全幅锚集", "δ（锚项 pass 率偏离幅度）")
    svg(R, os.path.join(OUT, "fig2_w2c.svg"),
        [("nullc", None, "nullc（真等值，三水平锚集）"), ("W2c", None, "W2c 同水平内交替 ±δ（水平序保持）")],
        24, "A-15 登记判据通过率，N=24 三水平锚集 {0.2,0.5,0.8}×8：W2c 第二轮对抗格", "δ（同水平内锚项 pass 率偏离幅度）")
    print(json.dumps(f, indent=1, ensure_ascii=False)); print(f"runtime {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
