#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
A-10（盘点 X14）：卷一 §4「固定集中参数近似」 vs 确定性棘轮映射的精确 pushforward
==============================================================================
论文真源：/home/spark/paper-companions/v5/readable/1-第一卷-代际基础.md（2026-12-23 勘误后）
  L339  R₀ = P(q < q*) ≈ 30%（基线）
  L349–350 先验：形状 1 Beta(3.63,3.03) 均值 0.545；形状 2 Beta(2.13,1.57) 均值 0.576；标定 P(q<0.444)=0.30
  L351–352 q* = 0.444（δ=0.9）；δ→0.99 时 q* = 0.404
  L352–354 第三步：Δq=0.15 固定集中参数右移均值 → Beta(4.63,2.03)（均值 0.695，集中参数 6.66）、Beta(2.685,1.015)（均值 0.726，集中参数 3.70）
  L354–356 第四步：移位后 P(q<0.404) = 0.058 / 0.090
  L356–361 第五步：μ(t+1) = μ(t) + 0.15(1−μ(t))；(b) 风险链从移位后均值出发四代 0.741→0.780→0.813→0.841 / 0.766→0.801→0.831→0.857
  L361–365 每一代 Beta 以更新后均值重参数化、集中参数不变 =「固定集中参数近似，不是精确 pushforward；
           逐点作用于每个 q₀∈[0,1]，四代后支撑集 [1−0.85⁴,1]≈[0.478,1]，已越过 q*=0.404，将给出 P(q<q*)=0」
  L365–369 「四代风险是三项声明假设下的情景估计」；第四代 0.7% 与 2.3%；表 1 四代区间 ≈0.5–3%（Δq=0.1 与 0.2、两形状）
工件：/home/spark/lean-papers/covenant-artifacts/estimation_chain.py（只 import，不改）
  —— 其 calibrate_beta / beta_risk / qstar 即论文估计链步骤 1–4；步骤 5 只打印 q₀=0.60 的示意轨迹（用法 (a)），
     **不含**「固定集中参数逐代重拟合」的四代风险计算（用法 (b)），本脚本补齐并并列精确 pushforward。

精确 pushforward（论文给出的确定性映射，闭式）：
  f(q) = q + γ(1−q)  ⇒  q_T = 1 − (1−q₀)(1−γ)^T
  P(q_T < q*) = F₀(x_T)，x_T = 1 − (1−q*)/(1−γ)^T；x_T ≤ 0 时恒为 0（与先验无关）
  T_min = min{T : (1−γ)^T ≤ 1−q*}
固定集中参数近似（论文口径）：
  μ_T = 1 − (1−μ₀)(1−γ)^T；P ≈ BetaCDF(q*; μ_T·c, (1−μ_T)·c)，c = α₀+β₀

运行：~/venv/bin/python script.py     （单进程、向量化、固定种子；产物全部落在本目录）
"""
import csv, hashlib, importlib.util, json, math, os, sys, time
import numpy as np
from scipy import integrate, stats

HERE = os.path.dirname(os.path.abspath(__file__))
EC_PATH = "/home/spark/lean-papers/covenant-artifacts/estimation_chain.py"
PAPER_PATH = "/home/spark/paper-companions/v5/readable/1-第一卷-代际基础.md"

# ---------------------------- CONFIG ----------------------------
SEED = 20261223
GAMMA = 0.15                      # 论文：γ = 0.15/代
QS_MAIN = 0.404                   # 论文：δ→0.99 的 q*
QS_BASE = 0.444                   # 论文：δ=0.9 的 q*（先验标定与敏感性用）
R0_TARGET = 0.30                  # 论文：基线 P(q<q*) = 0.30
SHAPES = (0.545, 0.575)           # estimation_chain.SHAPES（论文显示 0.545 / 0.576）
DQ_MAIN = 0.15                    # 论文第三步 Δq
DQ_GRID = (0.10, 0.15, 0.20)      # 表 1 四代区间覆盖 Δq 0.1–0.2
T_MAX = 8
T_MC = (1, 2, 3, 4)               # 论文口径「四代」内逐代做 MC
N_MC = 10_000_000
GAMMA_GRID = (0.05, 0.10, 0.15, 0.20, 0.30)
QS_GRID = (0.35, 0.404, 0.444, 0.50, 0.55)
CONC_GRID = (2.0, 3.70, 6.66, 10.0, 20.0)
GAMMA_NOISE = (0.10, 0.20)        # 自加：γ_t ~ U(0.10,0.20) 逐样本逐代 iid
# 论文既定数字（判据用）
PAPER_FIRST_GEN = {1: 0.058, 2: 0.090}      # L355
PAPER_FOURTH_GEN = {1: 0.007, 2: 0.023}     # L367–368
PAPER_TABLE1_FOURTH_BAND = (0.005, 0.03)    # L368 / L386「≈ 0.5–3%」
PAPER_TRAJ = {1: [0.695, 0.741, 0.780, 0.813, 0.841],
              2: [0.726, 0.766, 0.801, 0.831, 0.857]}   # L360–361
TOL_ABS = 0.001                   # 判据容差：±0.1 个百分点
BAND_TOL = 0.001
EPS = 1e-12
# -----------------------------------------------------------------


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_estimation_chain():
    spec = importlib.util.spec_from_file_location("estimation_chain", EC_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


EC = load_estimation_chain()
qstar = EC.qstar
beta_cdf = stats.beta.cdf


def calibrate_priors():
    """论文步骤 1：标定 P(q<0.444)=0.30，返回 {shape_idx: (alpha, beta)}。"""
    out = {}
    for i, mu in enumerate(SHAPES, 1):
        a, b = EC.calibrate_beta(mu, R0_TARGET, qstar(0.9))
        out[i] = (a, b)
    return out


def shift_fixed_conc(a, b, dq):
    """论文步骤 3：均值右移 dq、集中参数不变。"""
    c = a + b
    m2 = a / c + dq
    return m2 * c, (1 - m2) * c


def mu_traj(mu0, gamma, T):
    return 1 - (1 - mu0) * (1 - gamma) ** T


def approx_risk(a0, b0, gamma, T, qs):
    """固定集中参数近似（论文口径）：第 T 代 Beta(μ_T c, (1−μ_T) c) 在 q* 处的 CDF。"""
    c = a0 + b0
    m = mu_traj(a0 / c, gamma, T)
    return float(beta_cdf(qs, m * c, (1 - m) * c))


def x_thresh(gamma, T, qs):
    """精确 pushforward 的 q₀ 阈值：q_T < q* ⇔ q₀ < x_T。"""
    return 1 - (1 - qs) / (1 - gamma) ** T


def exact_risk_closed(a0, b0, gamma, T, qs):
    x = x_thresh(gamma, T, qs)
    if x <= 0:
        return 0.0
    return float(beta_cdf(x, a0, b0))


def exact_risk_quad(a0, b0, gamma, T, qs):
    """独立数值积分路径：对 Beta pdf 从 0 积到 x_T。"""
    x = x_thresh(gamma, T, qs)
    if x <= 0:
        return 0.0
    f = lambda q: stats.beta.pdf(q, a0, b0)
    # 分段积分以处理 x_T 很小时被积函数的尖锐下降
    pts = np.linspace(0, x, 51)[1:]
    tot, err = 0.0, 0.0
    lo = 0.0
    for hi in pts:
        v, e = integrate.quad(f, lo, hi, limit=200)
        tot += v
        err += e
        lo = hi
    return tot


def t_min(gamma, qs):
    T = 0
    while (1 - gamma) ** T > (1 - qs) + 1e-15:
        T += 1
        if T > 10000:
            return None
    return T


def exact_sd(a0, b0, gamma, T):
    c = a0 + b0
    return (1 - gamma) ** T * math.sqrt(a0 * b0 / (c * c * (c + 1)))


def approx_sd(a0, b0, gamma, T):
    c = a0 + b0
    m = mu_traj(a0 / c, gamma, T)
    return math.sqrt(m * (1 - m) / (c + 1))


def mc_exact(a0, b0, gamma, T, qs, n, rng):
    """大样本 MC：对每个 q₀ 逐代施加映射（迭代，不用闭式），数 q_T < q*。"""
    q = rng.beta(a0, b0, n)
    for _ in range(T):
        q = q + gamma * (1 - q)
    cnt = int(np.count_nonzero(q < qs))
    p = cnt / n
    upper = 1 - 0.05 ** (1 / n) if cnt == 0 else None   # Clopper–Pearson 单侧 95% 上界（0 命中）
    return p, cnt, upper


def mc_gamma_noise(a0, b0, T, qs, n, rng, lo, hi):
    """自加变体：γ_t 逐样本逐代 iid ~ U(lo,hi)。"""
    q = rng.beta(a0, b0, n)
    for _ in range(T):
        g = rng.uniform(lo, hi, n)
        q = q + g * (1 - q)
    cnt = int(np.count_nonzero(q < qs))
    p = cnt / n
    return p, cnt, math.sqrt(max(p * (1 - p), 1 / n) / n)


def write_csv(path, rows, cols):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)


# ---------------------------- 判据（运行前写定） ----------------------------
def evaluate(per_gen, grid, gamma_noise, params):
    """输入数据行，输出判据标志。变异自证对本函数做黑盒重跑。"""
    base = [r for r in per_gen if abs(r["gamma"] - params["GAMMA"]) < EPS
            and abs(r["qs"] - params["QS_MAIN"]) < EPS]
    flags = {}
    # C1：精确 pushforward 在 T=4 恒为 0（解析：阈值 x_T<0 且闭式值=0；MC：0/N）
    c1_rows = [r for r in base if r["T"] == 4]
    c1_analytic = all(r["x_T"] < 0 and r["exact_closed"] == 0.0 for r in c1_rows)
    c1_mc = all(r["mc_count"] == 0 for r in c1_rows)
    flags["c1_exact_zero_T4"] = bool(c1_analytic and c1_mc and len(c1_rows) == 6)
    flags["c1_detail"] = {"n_cells": len(c1_rows), "analytic_all_x_T_lt_0_and_closed_zero": c1_analytic,
                          "mc_all_zero": c1_mc,
                          "max_x_T": max(r["x_T"] for r in c1_rows),
                          "max_mc_count": max(r["mc_count"] for r in c1_rows),
                          "mc_upper95_cp": max(r["mc_upper95_cp"] for r in c1_rows)}
    # C2：近似复现论文数字
    c2 = {}
    for s, target in params["PAPER_FOURTH_GEN"].items():
        r = [r for r in base if r["shape"] == s and r["T"] == 4 and abs(r["dq"] - params["DQ_MAIN"]) < EPS][0]
        c2[f"fourth_gen_shape{s}"] = {"value": r["approx"], "paper": target,
                                      "ok": abs(r["approx"] - target) <= params["TOL_ABS"]}
    for s, target in params["PAPER_FIRST_GEN"].items():
        r = [r for r in base if r["shape"] == s and r["T"] == 0 and abs(r["dq"] - params["DQ_MAIN"]) < EPS][0]
        c2[f"first_gen_shape{s}"] = {"value": r["approx"], "paper": target,
                                     "ok": abs(r["approx"] - target) <= params["TOL_ABS"]}
    band = [r for r in base if r["T"] == 4 and r["dq"] in params["DQ_GRID"]]
    lo, hi = params["PAPER_TABLE1_FOURTH_BAND"]
    band_vals = [r["approx"] for r in band]
    c2["table1_fourth_band"] = {"values": sorted(band_vals), "paper": [lo, hi],
                                "ok": lo - params["BAND_TOL"] <= min(band_vals) and max(band_vals) <= hi + params["BAND_TOL"]}
    flags["c2_approx_reproduces_paper"] = bool(all(v["ok"] for v in c2.values()))
    flags["c2_detail"] = c2
    # C3：近似偏保守（approx ≥ exact）于全部 per-gen 格与敏感性网格格
    viol_pg = [r for r in per_gen if r["approx"] < r["exact_closed"] - EPS]
    viol_grid = [r for r in grid if r["approx"] < r["exact_closed"] - EPS]
    flags["c3_approx_conservative"] = bool(not viol_pg and not viol_grid)
    flags["c3_detail"] = {"per_gen_violations": len(viol_pg), "grid_violations": len(viol_grid),
                          "n_per_gen": len(per_gen), "n_grid": len(grid)}
    # C4：误差量级（描述性，无通过/不通过）
    bandrows = [r for r in base if r["dq"] in params["DQ_GRID"]]
    mx = max(bandrows, key=lambda r: r["approx"] - r["exact_closed"])
    t4 = max([r for r in bandrows if r["T"] == 4], key=lambda r: r["approx"] - r["exact_closed"])
    gmax = max(grid, key=lambda r: r["approx"] - r["exact_closed"])
    flags["c4_detail"] = {
        "table1_band_max_abs_gap_pp": {"value": (mx["approx"] - mx["exact_closed"]) * 100,
                                       "shape": mx["shape"], "dq": mx["dq"], "T": mx["T"],
                                       "approx": mx["approx"], "exact": mx["exact_closed"]},
        "table1_band_T4_max_abs_gap_pp": {"value": (t4["approx"] - t4["exact_closed"]) * 100,
                                          "shape": t4["shape"], "dq": t4["dq"], "approx": t4["approx"]},
        "sensitivity_grid_max_abs_gap_pp": {"value": (gmax["approx"] - gmax["exact_closed"]) * 100,
                                            "shape": gmax["shape"], "dq": gmax["dq"], "gamma": gmax["gamma"],
                                            "qs": gmax["qs"], "T": gmax["T"]},
        "gamma_noise_T4": [r for r in gamma_noise if r["T"] == 4],
    }
    if flags["c1_exact_zero_T4"] and flags["c3_approx_conservative"] and flags["c2_approx_reproduces_paper"]:
        flags["verdict"] = "成立（在本实验设定下）"
    elif flags["c1_exact_zero_T4"] and flags["c3_approx_conservative"]:
        flags["verdict"] = "部分成立（在本实验设定下）：见不一致登记"
    else:
        flags["verdict"] = "不成立（在本实验设定下）：见反例"
    return flags


def tamper(per_gen, grid, name):
    """返回 (篡改后的 per_gen, grid, 预期翻转的标志, 应被抓的标志名)。"""
    pg = [dict(r) for r in per_gen]
    gd = [dict(r) for r in grid]
    if name == "M0":
        expect = None
    elif name == "M1":   # 精确 pushforward 在 T=4 被植入非零
        for r in pg:
            if r["shape"] == 2 and r["T"] == 4 and abs(r["dq"] - DQ_MAIN) < EPS:
                r["exact_closed"] = 0.01
        expect = ["c1_exact_zero_T4"]
    elif name == "M2":   # 第四代近似值（形状 2）被植入为 0.5%（偏离论文 2.3%）——针对子判据 fourth_gen_shape2
        for r in pg:
            if r["shape"] == 2 and r["T"] == 4 and abs(r["dq"] - DQ_MAIN) < EPS:
                r["approx"] = 0.005
        expect = ["c2_detail", "fourth_gen_shape2", "ok"]
    elif name == "M3":   # per-gen 格中近似被植入为低于精确（非保守方向）
        for r in pg:
            if r["shape"] == 1 and r["T"] == 2 and abs(r["dq"] - DQ_MAIN) < EPS:
                r["approx"] = 1e-6
        expect = ["c3_approx_conservative"]
    elif name == "M4":   # T=4 的 MC 计数被植入 1 次命中
        for r in pg:
            if r["shape"] == 1 and r["T"] == 4 and abs(r["dq"] - 0.10) < EPS:
                r["mc_count"] = 1
        expect = ["c1_exact_zero_T4"]
    elif name == "M5":   # 敏感性网格格（精确值 > 0 处）中近似被植入为精确值的一半
        for r in gd:
            if r["gamma"] == 0.05 and r["qs"] == 0.55 and r["T"] == 1:
                r["approx"] = 0.5 * r["exact_closed"]
        expect = ["c3_approx_conservative"]
    elif name == "M6":   # 反向：表 1 四代带两端「修至合规」（形状 2/Δq 0.1 → 2.9%，形状 1/Δq 0.2 → 0.5%）
        for r in pg:
            if r["T"] == 4 and r["shape"] == 2 and abs(r["dq"] - 0.10) < EPS:
                r["approx"] = 0.029
            if r["T"] == 4 and r["shape"] == 1 and abs(r["dq"] - 0.20) < EPS:
                r["approx"] = 0.005
        expect = ["c2_approx_reproduces_paper"]
    return pg, gd, expect


def get_flag(flags, path):
    v = flags
    for p in path:
        v = v[p]
    return v


# ---------------------------- SVG ----------------------------
def svg_per_gen(path, per_gen, priors, params):
    W, H = 1000, 420
    panels = []
    for s in (1, 2):
        rows = sorted([r for r in per_gen if r["shape"] == s and abs(r["dq"] - params["DQ_MAIN"]) < EPS],
                      key=lambda r: r["T"])
        panels.append((s, rows))
    x0, y0, pw, ph = 70, 40, 420, 320
    ymin, ymax = 1e-8, 1e-1

    def ymap(v):
        v = max(v, ymin)
        return y0 + ph * (1 - (math.log10(v) - math.log10(ymin)) / (math.log10(ymax) - math.log10(ymin)))

    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" font-family="sans-serif" font-size="12">',
           f'<rect width="{W}" height="{H}" fill="white"/>',
           '<text x="500" y="22" text-anchor="middle" font-size="15" font-weight="bold">A-10 固定集中参数近似 vs 精确 pushforward：P(q &lt; q* = 0.404) 逐代（Δq = 0.15，γ = 0.15，对数纵轴）</text>']
    for k, (s, rows) in enumerate(panels):
        px = x0 + k * (pw + 90)
        a0, b0 = priors[s]
        out.append(f'<text x="{px + pw/2}" y="{y0 + ph + 60}" text-anchor="middle" font-weight="bold">形状 {s}：q₀ ~ Beta({a0:.3f}, {b0:.3f})，均值 {rows[0]["mu0_shift"]:.3f}，集中参数 {a0+b0:.2f}</text>')
        # 网格与刻度
        for e in range(-8, 0):
            v = 10.0 ** e
            y = ymap(v)
            out.append(f'<line x1="{px}" y1="{y:.1f}" x2="{px+pw}" y2="{y:.1f}" stroke="#e5e5e5"/>')
            out.append(f'<text x="{px-6}" y="{y+4:.1f}" text-anchor="end" font-size="10">1e{e}</text>')
        for T in range(0, params["T_MAX"] + 1):
            x = px + pw * T / params["T_MAX"]
            out.append(f'<line x1="{x:.1f}" y1="{y0+ph}" x2="{x:.1f}" y2="{y0+ph+4}" stroke="black"/>')
            out.append(f'<text x="{x:.1f}" y="{y0+ph+16}" text-anchor="middle" font-size="10">{T}</text>')
        out.append(f'<text x="{px+pw/2}" y="{y0+ph+34}" text-anchor="middle" font-size="11">代数 T</text>')
        out.append(f'<text x="{px-50}" y="{y0+ph/2}" text-anchor="middle" font-size="11" transform="rotate(-90 {px-50} {y0+ph/2})">P(q_T &lt; q*)</text>')
        out.append(f'<line x1="{px}" y1="{y0}" x2="{px}" y2="{y0+ph}" stroke="black"/><line x1="{px}" y1="{y0+ph}" x2="{px+pw}" y2="{y0+ph}" stroke="black"/>')
        # T_min 竖线
        tm = rows[0]["T_min"]
        if tm is not None and tm <= params["T_MAX"]:
            x = px + pw * tm / params["T_MAX"]
            out.append(f'<line x1="{x:.1f}" y1="{y0}" x2="{x:.1f}" y2="{y0+ph}" stroke="#999" stroke-dasharray="3 3"/>')
            out.append(f'<text x="{x+3:.1f}" y="{y0+12}" font-size="10" fill="#666">T_min = {tm}（精确值恒为 0）</text>')
        # 近似
        pts = " ".join(f'{px + pw*r["T"]/params["T_MAX"]:.1f},{ymap(r["approx"]):.1f}' for r in rows)
        out.append(f'<polyline points="{pts}" fill="none" stroke="#d62728" stroke-width="2"/>')
        for r in rows:
            x = px + pw * r["T"] / params["T_MAX"]
            out.append(f'<circle cx="{x:.1f}" cy="{ymap(r["approx"]):.1f}" r="3.5" fill="#d62728"/>')
        # 精确（闭式）
        pts = " ".join(f'{px + pw*r["T"]/params["T_MAX"]:.1f},{ymap(r["exact_closed"]):.1f}' for r in rows)
        out.append(f'<polyline points="{pts}" fill="none" stroke="#1f77b4" stroke-width="2" stroke-dasharray="6 3"/>')
        for r in rows:
            x = px + pw * r["T"] / params["T_MAX"]
            y = ymap(r["exact_closed"])
            if r["exact_closed"] > 0:
                out.append(f'<rect x="{x-3:.1f}" y="{y-3:.1f}" width="6" height="6" fill="#1f77b4"/>')
            else:
                out.append(f'<text x="{x:.1f}" y="{y0+ph-4:.1f}" text-anchor="middle" font-size="9" fill="#1f77b4">0</text>')
        # MC
        for r in rows:
            if r["mc_count"] is None:
                continue
            x = px + pw * r["T"] / params["T_MAX"]
            if r["mc_count"] > 0:
                y = ymap(r["exact_mc"])
                out.append(f'<path d="M{x-4:.1f},{y-4:.1f} L{x+4:.1f},{y+4:.1f} M{x-4:.1f},{y+4:.1f} L{x+4:.1f},{y-4:.1f}" stroke="#2ca02c" stroke-width="2"/>')
            else:
                y = ymap(r["mc_upper95_cp"])
                out.append(f'<path d="M{x:.1f},{y-6:.1f} L{x-5:.1f},{y+3:.1f} L{x+5:.1f},{y+3:.1f} Z" fill="none" stroke="#2ca02c" stroke-width="1.5"/>')
    lx = x0 + 2 * (pw + 90) - 60
    ly = 80
    for i, (lab, col, dash) in enumerate((("固定集中参数近似（论文口径）", "#d62728", ""), ("精确 pushforward（闭式 Beta CDF）", "#1f77b4", 'stroke-dasharray="6 3"'), ("精确 pushforward（MC 1e7 命中）", "#2ca02c", ""), ("MC 0 命中 → 95% 上界（CP）", "#2ca02c", ""))):
        yy = ly + i * 22
        if i < 2:
            out.append(f'<line x1="{lx}" y1="{yy}" x2="{lx+30}" y2="{yy}" stroke="{col}" stroke-width="2" {dash}/>')
        elif i == 2:
            out.append(f'<path d="M{lx+11},{yy-5} L{lx+21},{yy+5} M{lx+11},{yy+5} L{lx+21},{yy-5}" stroke="{col}" stroke-width="2"/>')
        else:
            out.append(f'<path d="M{lx+16},{yy-6} L{lx+9},{yy+4} L{lx+23},{yy+4} Z" fill="none" stroke="{col}" stroke-width="1.5"/>')
        out.append(f'<text x="{lx+38}" y="{yy+4}" font-size="11">{lab}</text>')
    out.append('</svg>')
    with open(path, "w") as f:
        f.write("\n".join(out))


def svg_sensitivity(path, summ, params):
    W, H = 1000, 400
    x0, y0, pw, ph = 70, 50, 420, 280
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" font-family="sans-serif" font-size="12">',
           f'<rect width="{W}" height="{H}" fill="white"/>',
           '<text x="500" y="24" text-anchor="middle" font-size="15" font-weight="bold">A-10 参数敏感性：逐代最大绝对差 max_T(近似 − 精确)（百分点；Δq = 0.15，q* = 0.404 除右图外）</text>']
    groups = [("棘轮率 γ（其余取论文值）", [r for r in summ if r["param"] == "gamma"]),
              ("阈值 q*（其余取论文值）", [r for r in summ if r["param"] == "qs"])]
    vmax = 10.0
    for k, (title, rows) in enumerate(groups):
        px = x0 + k * (pw + 90)
        out.append(f'<text x="{px+pw/2}" y="{y0-10}" text-anchor="middle" font-weight="bold">{title}</text>')
        for v in range(0, 11, 2):
            y = y0 + ph * (1 - v / vmax)
            out.append(f'<line x1="{px}" y1="{y:.1f}" x2="{px+pw}" y2="{y:.1f}" stroke="#e5e5e5"/>')
            out.append(f'<text x="{px-6}" y="{y+4:.1f}" text-anchor="end" font-size="10">{v}</text>')
        out.append(f'<line x1="{px}" y1="{y0+ph}" x2="{px+pw}" y2="{y0+ph}" stroke="black"/>')
        vals = sorted(set(r["value"] for r in rows))
        n = len(vals)
        bw = pw / n * 0.6
        for i, v in enumerate(vals):
            xc = px + pw * (i + 0.5) / n
            for j, s in enumerate((1, 2)):
                r = [r for r in rows if r["value"] == v and r["shape"] == s][0]
                h = ph * min(r["max_gap_pp"], vmax) / vmax
                col = "#1f77b4" if s == 1 else "#d62728"
                bx = xc - bw / 2 + j * bw / 2
                out.append(f'<rect x="{bx:.1f}" y="{y0+ph-h:.1f}" width="{bw/2-1:.1f}" height="{h:.1f}" fill="{col}"/>')
                out.append(f'<text x="{bx+bw/4:.1f}" y="{y0+ph-h-3:.1f}" text-anchor="middle" font-size="9">{r["max_gap_pp"]:.2f}</text>')
            out.append(f'<text x="{xc:.1f}" y="{y0+ph+16}" text-anchor="middle" font-size="10">{v}</text>')
            r2 = [r for r in rows if r["value"] == v and r["shape"] == 2][0]
            out.append(f'<text x="{xc:.1f}" y="{y0+ph+30}" text-anchor="middle" font-size="9" fill="#666">T_min={r2["T_min"]}</text>')
        out.append(f'<text x="{px+pw/2}" y="{y0+ph+50}" text-anchor="middle" font-size="11">参数值（柱上：max_T 差，pp；下方：精确值归零代数 T_min）</text>')
        out.append(f'<text x="{px-50}" y="{y0+ph/2}" text-anchor="middle" font-size="11" transform="rotate(-90 {px-50} {y0+ph/2})">max_T(近似 − 精确)，pp</text>')
    out.append(f'<rect x="{x0+2*(pw+90)-60}" y="90" width="12" height="12" fill="#1f77b4"/><text x="{x0+2*(pw+90)-42}" y="100" font-size="11">形状 1</text>')
    out.append(f'<rect x="{x0+2*(pw+90)-60}" y="112" width="12" height="12" fill="#d62728"/><text x="{x0+2*(pw+90)-42}" y="122" font-size="11">形状 2</text>')
    out.append('</svg>')
    with open(path, "w") as f:
        f.write("\n".join(out))


# ---------------------------- 主流程 ----------------------------
def main():
    t_start = time.time()
    ec_sha_before = sha256_file(EC_PATH)
    paper_sha = sha256_file(PAPER_PATH)
    priors = calibrate_priors()
    params = dict(SEED=SEED, GAMMA=GAMMA, QS_MAIN=QS_MAIN, QS_BASE=QS_BASE, R0_TARGET=R0_TARGET,
                  SHAPES=SHAPES, DQ_MAIN=DQ_MAIN, DQ_GRID=DQ_GRID, T_MAX=T_MAX, T_MC=T_MC, N_MC=N_MC,
                  GAMMA_GRID=GAMMA_GRID, QS_GRID=QS_GRID, CONC_GRID=CONC_GRID, GAMMA_NOISE=GAMMA_NOISE,
                  PAPER_FIRST_GEN=PAPER_FIRST_GEN, PAPER_FOURTH_GEN=PAPER_FOURTH_GEN,
                  PAPER_TABLE1_FOURTH_BAND=PAPER_TABLE1_FOURTH_BAND, PAPER_TRAJ=PAPER_TRAJ,
                  TOL_ABS=TOL_ABS, BAND_TOL=BAND_TOL, EC_PATH=EC_PATH, PAPER_PATH=PAPER_PATH)

    # ---- 表 A：逐代对照（论文参数） ----
    per_gen = []
    for s, (a, b) in priors.items():
        for dq in DQ_GRID:
            a0, b0 = shift_fixed_conc(a, b, dq)
            for T in range(0, T_MAX + 1):
                ap = approx_risk(a0, b0, GAMMA, T, QS_MAIN)
                ex = exact_risk_closed(a0, b0, GAMMA, T, QS_MAIN)
                eq = exact_risk_quad(a0, b0, GAMMA, T, QS_MAIN)
                x = x_thresh(GAMMA, T, QS_MAIN)
                mc_p = mc_c = mc_u = None
                if T in T_MC:
                    rng = np.random.default_rng([SEED, s, int(round(dq * 100)), T])
                    mc_p, mc_c, mc_u = mc_exact(a0, b0, GAMMA, T, QS_MAIN, N_MC, rng)
                per_gen.append(dict(shape=s, alpha_prior=a, beta_prior=b, mu0_prior=a / (a + b), dq=dq,
                                    alpha0=a0, beta0=b0, conc=a0 + b0, mu0_shift=a0 / (a0 + b0),
                                    gamma=GAMMA, qs=QS_MAIN, T=T, mu_T=mu_traj(a0 / (a0 + b0), GAMMA, T),
                                    T_min=t_min(GAMMA, QS_MAIN), x_T=x, support_lo=1 - (1 - GAMMA) ** T,
                                    approx=ap, exact_closed=ex, exact_quad=eq,
                                    exact_mc=mc_p, mc_count=mc_c, mc_n=(N_MC if mc_c is not None else None),
                                    mc_upper95_cp=mc_u,
                                    approx_sd=approx_sd(a0, b0, GAMMA, T), exact_sd=exact_sd(a0, b0, GAMMA, T),
                                    delta_pp=(ap - ex) * 100,
                                    ratio=(ap / ex if ex > 0 else None)))
    cols_pg = ["shape", "alpha_prior", "beta_prior", "mu0_prior", "dq", "alpha0", "beta0", "conc", "mu0_shift",
               "gamma", "qs", "T", "mu_T", "T_min", "x_T", "support_lo", "approx", "exact_closed", "exact_quad",
               "exact_mc", "mc_count", "mc_n", "mc_upper95_cp", "approx_sd", "exact_sd", "delta_pp", "ratio"]
    write_csv(os.path.join(HERE, "per_gen.csv"), per_gen, cols_pg)

    # ---- 表 B：敏感性网格（闭式） ----
    grid = []
    for s, (a, b) in priors.items():
        for dq in DQ_GRID:
            a0, b0 = shift_fixed_conc(a, b, dq)
            for g in GAMMA_GRID:
                for qs in QS_GRID:
                    for T in range(1, T_MAX + 1):
                        ap = approx_risk(a0, b0, g, T, qs)
                        ex = exact_risk_closed(a0, b0, g, T, qs)
                        grid.append(dict(shape=s, dq=dq, gamma=g, qs=qs, T=T, T_min=t_min(g, qs),
                                         approx=ap, exact_closed=ex, delta_pp=(ap - ex) * 100,
                                         ratio=(ap / ex if ex > 0 else None)))
    cols_grid = ["shape", "dq", "gamma", "qs", "T", "T_min", "approx", "exact_closed", "delta_pp", "ratio"]
    write_csv(os.path.join(HERE, "sensitivity_grid.csv"), grid, cols_grid)

    # ---- 表 C：Beta 集中参数扫描（均值固定为论文移位后均值） ----
    conc_rows = []
    for s, (a, b) in priors.items():
        _, b0s = shift_fixed_conc(a, b, DQ_MAIN)
        mu0 = 1 - b0s / (a + b)  # = 均值 + Δq
        for c in CONC_GRID:
            a0, b0 = mu0 * c, (1 - mu0) * c
            for T in range(0, T_MAX + 1):
                ap = approx_risk(a0, b0, GAMMA, T, QS_MAIN)
                ex = exact_risk_closed(a0, b0, GAMMA, T, QS_MAIN)
                conc_rows.append(dict(shape=s, mu0_shift=mu0, conc=c, alpha0=a0, beta0=b0, T=T,
                                      approx=ap, exact_closed=ex, delta_pp=(ap - ex) * 100,
                                      approx_sd=approx_sd(a0, b0, GAMMA, T), exact_sd=exact_sd(a0, b0, GAMMA, T)))
    write_csv(os.path.join(HERE, "concentration_scan.csv"), conc_rows,
              ["shape", "mu0_shift", "conc", "alpha0", "beta0", "T", "approx", "exact_closed", "delta_pp", "approx_sd", "exact_sd"])

    # ---- 表 D：自加变体——γ 逐样本逐代噪声 ----
    gn_rows = []
    for s, (a, b) in priors.items():
        a0, b0 = shift_fixed_conc(a, b, DQ_MAIN)
        for T in T_MC:
            rng = np.random.default_rng([SEED, 99, s, T])
            p, cnt, se = mc_gamma_noise(a0, b0, T, QS_MAIN, N_MC, rng, *GAMMA_NOISE)
            gn_rows.append(dict(shape=s, dq=DQ_MAIN, gamma_lo=GAMMA_NOISE[0], gamma_hi=GAMMA_NOISE[1], qs=QS_MAIN, T=T,
                                p_noise=p, count=cnt, n=N_MC, mc_se=se,
                                exact_det=exact_risk_closed(a0, b0, GAMMA, T, QS_MAIN),
                                approx_det=approx_risk(a0, b0, GAMMA, T, QS_MAIN)))
    write_csv(os.path.join(HERE, "gamma_noise.csv"), gn_rows,
              ["shape", "dq", "gamma_lo", "gamma_hi", "qs", "T", "p_noise", "count", "n", "mc_se", "exact_det", "approx_det"])

    # ---- 敏感性汇总（单轴扫描） ----
    summ = []
    for s in (1, 2):
        for g in GAMMA_GRID:
            rows = [r for r in grid if r["shape"] == s and abs(r["dq"] - DQ_MAIN) < EPS and r["gamma"] == g and abs(r["qs"] - QS_MAIN) < EPS]
            m = max(rows, key=lambda r: r["delta_pp"])
            t4 = [r for r in rows if r["T"] == 4][0]
            summ.append(dict(shape=s, param="gamma", value=g, max_gap_pp=m["delta_pp"], T_at_max=m["T"], T_min=t_min(g, QS_MAIN),
                             approx_T4=t4["approx"], exact_T4=t4["exact_closed"]))
        for qs in QS_GRID:
            rows = [r for r in grid if r["shape"] == s and abs(r["dq"] - DQ_MAIN) < EPS and r["gamma"] == GAMMA and abs(r["qs"] - qs) < EPS]
            m = max(rows, key=lambda r: r["delta_pp"])
            t4 = [r for r in rows if r["T"] == 4][0]
            summ.append(dict(shape=s, param="qs", value=qs, max_gap_pp=m["delta_pp"], T_at_max=m["T"], T_min=t_min(GAMMA, qs),
                             approx_T4=t4["approx"], exact_T4=t4["exact_closed"]))
        for dq in DQ_GRID:
            rows = [r for r in grid if r["shape"] == s and abs(r["dq"] - dq) < EPS and r["gamma"] == GAMMA and abs(r["qs"] - QS_MAIN) < EPS]
            m = max(rows, key=lambda r: r["delta_pp"])
            t4 = [r for r in rows if r["T"] == 4][0]
            summ.append(dict(shape=s, param="dq", value=dq, max_gap_pp=m["delta_pp"], T_at_max=m["T"], T_min=t_min(GAMMA, QS_MAIN),
                             approx_T4=t4["approx"], exact_T4=t4["exact_closed"]))
        for c in CONC_GRID:
            rows = [r for r in conc_rows if r["shape"] == s and abs(r["conc"] - c) < EPS and r["T"] >= 1]
            m = max(rows, key=lambda r: r["delta_pp"])
            t4 = [r for r in rows if r["T"] == 4][0]
            summ.append(dict(shape=s, param="conc", value=c, max_gap_pp=m["delta_pp"], T_at_max=m["T"], T_min=t_min(GAMMA, QS_MAIN),
                             approx_T4=t4["approx"], exact_T4=t4["exact_closed"]))
    write_csv(os.path.join(HERE, "sensitivity_summary.csv"), summ,
              ["shape", "param", "value", "max_gap_pp", "T_at_max", "T_min", "approx_T4", "exact_T4"])

    # ---- 判据 ----
    flags = evaluate(per_gen, grid, gn_rows, params)

    # ---- 自检：论文既定数字 ----
    selfcheck = {}
    for s, (a, b) in priors.items():
        a0, b0 = shift_fixed_conc(a, b, DQ_MAIN)
        traj = [mu_traj(a0 / (a0 + b0), GAMMA, T) for T in range(0, 5)]
        selfcheck[f"shape{s}"] = {
            "prior": [a, b], "prior_cdf_at_0.444": float(beta_cdf(qstar(0.9), a, b)),
            "shifted": [a0, b0], "conc": a0 + b0, "mean_shifted": a0 / (a0 + b0),
            "paper_shifted_display": {1: [4.63, 2.03], 2: [2.685, 1.015]}[s],
            "paper_conc": {1: 6.66, 2: 3.70}[s],
            "traj_T0_4": traj, "paper_traj": PAPER_TRAJ[s],
            "traj_max_abs_dev": max(abs(x - y) for x, y in zip(traj, PAPER_TRAJ[s])),
            "first_gen_risk_0.404": float(beta_cdf(QS_MAIN, a0, b0)),
        }
    selfcheck["qstar_0.9"] = qstar(0.9)
    selfcheck["qstar_0.99"] = qstar(0.99)
    selfcheck["support_T4"] = 1 - (1 - GAMMA) ** 4
    selfcheck["support_T3"] = 1 - (1 - GAMMA) ** 3
    selfcheck["T_min_0.404"] = t_min(GAMMA, QS_MAIN)
    selfcheck["T_min_0.444"] = t_min(GAMMA, QS_BASE)
    selfcheck["quad_vs_closed_max_abs"] = max(abs(r["exact_quad"] - r["exact_closed"]) for r in per_gen)
    mc_chk = [dict(shape=r["shape"], dq=r["dq"], T=r["T"], mc=r["exact_mc"], closed=r["exact_closed"], count=r["mc_count"],
                   z=((r["exact_mc"] - r["exact_closed"]) / math.sqrt(max(r["exact_closed"] * (1 - r["exact_closed"]), 1 / r["mc_n"]) / r["mc_n"]) if r["mc_count"] and r["mc_count"] < r["mc_n"] else None))
              for r in per_gen if r["mc_count"] is not None]
    selfcheck["mc_vs_closed"] = mc_chk
    selfcheck["mc_vs_closed_max_abs_z"] = max([abs(c["z"]) for c in mc_chk if c["z"] is not None] or [None])

    # ---- 变异自证 ----
    mut = {}
    for name in ("M0", "M1", "M2", "M3", "M4", "M5", "M6"):
        pg2, gd2, expect = tamper(per_gen, grid, name)
        f2 = evaluate(pg2, gd2, gn_rows, params)
        if expect is None:
            caught = (f2["verdict"] == flags["verdict"]) and all(f2[k] == flags[k] for k in ("c1_exact_zero_T4", "c2_approx_reproduces_paper", "c3_approx_conservative"))
            real_state, mut_state = True, None
            verdict_flipped = False
        else:
            real_state = get_flag(flags, expect)
            mut_state = get_flag(f2, expect)
            caught = (mut_state != real_state)
            verdict_flipped = (f2["verdict"] != flags["verdict"])
        mut[name] = dict(expected_flag="/".join(expect) if expect else None, real_flag_value=real_state, mutated_flag_value=mut_state,
                         caught=bool(caught), verdict_real=flags["verdict"], verdict_mutated=f2["verdict"],
                         verdict_flipped=verdict_flipped)
    with open(os.path.join(HERE, "mutation_summary.json"), "w") as f:
        json.dump(mut, f, ensure_ascii=False, indent=1)

    # ---- 画图 ----
    svg_per_gen(os.path.join(HERE, "fig_per_gen.svg"), per_gen, priors, params)
    svg_sensitivity(os.path.join(HERE, "fig_sensitivity.svg"), summ, params)

    # ---- 落盘 params / verdict / summary ----
    with open(os.path.join(HERE, "params.json"), "w") as f:
        json.dump(params, f, ensure_ascii=False, indent=1, default=list)
    with open(os.path.join(HERE, "verdict.json"), "w") as f:
        json.dump(flags, f, ensure_ascii=False, indent=1, default=float)
    ec_sha_after = sha256_file(EC_PATH)
    runtime = time.time() - t_start
    summary = dict(
        runtime_s=runtime, python=sys.version, numpy=np.__version__, scipy=__import__("scipy").__version__,
        seed=SEED, n_mc=N_MC,
        ec_sha_before=ec_sha_before, ec_sha_after=ec_sha_after, paper_sha=paper_sha,
        verdict=flags["verdict"], selfcheck=selfcheck,
        n_rows=dict(per_gen=len(per_gen), grid=len(grid), conc=len(conc_rows), gamma_noise=len(gn_rows), summ=len(summ)),
        headline=dict(
            T_min=int(t_min(GAMMA, QS_MAIN)), support_T4=1 - (1 - GAMMA) ** 4,
            per_gen_main=[{k: r[k] for k in ("shape", "T", "mu_T", "approx", "exact_closed", "exact_mc", "mc_count", "mc_upper95_cp", "delta_pp", "ratio", "approx_sd", "exact_sd")}
                          for r in per_gen if abs(r["dq"] - DQ_MAIN) < EPS],
        ),
    )
    with open(os.path.join(HERE, "summary.json"), "w") as f:
        json.dump(summary, f, ensure_ascii=False, indent=1, default=float)
    print(f"verdict: {flags['verdict']}")
    print(f"runtime_s: {runtime:.1f}  rows: {summary['n_rows']}")
    for r in per_gen:
        if abs(r["dq"] - DQ_MAIN) < EPS:
            print(f"shape{r['shape']} T={r['T']} mu={r['mu_T']:.4f} x_T={r['x_T']:+.4f} approx={r['approx']:.3e} exact={r['exact_closed']:.3e} "
                  f"quad={r['exact_quad']:.3e} mc={r['exact_mc']} cnt={r['mc_count']} up95={r['mc_upper95_cp']} d_pp={r['delta_pp']:.3f} ratio={r['ratio']}")
    for r in gn_rows:
        print(f"gamma-noise shape{r['shape']} T={r['T']} p={r['p_noise']:.3e} cnt={r['count']} se={r['mc_se']:.1e} det_exact={r['exact_det']:.3e}")
    print(json.dumps(selfcheck, ensure_ascii=False, default=float, indent=1)[:3000])
    print(json.dumps(mut, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
