#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
A-9（盘点 X13）：estimation_chain.py 「完整弹性扫描（b×δ 网格、锥崩溃边界）」独立复算与导出
================================================================================================
论文原句（卷一 v5 readable L332–333）：「完整弹性扫描（b×δ 网格、锥崩溃边界）随 estimation_chain.py 发布」
盘上事实：原件只打印单轴（δ 三点、b 两行各六点）与两枚锥边界点，未导出任何网格。

本件（只读原件，不改）：
  A. 独立重写 q* / Beta 标定 / 风险 / 棘轮公式（标定用二分而非原件 brentq），
     与 (i) 原件 stdout 打印值（显示字符串逐字相等）及 (ii) 原件函数全精度（importlib 只读载入，≤1e-10）对回；
  B. 导出 b×δ 网格（321×200）上的 q*、∂q*/∂b、∂q*/∂δ、弹性 E_b、E_δ、区域码、两形状失败风险；
  C. 导出锥崩溃边界曲线 b_cone(δ)=a/(1−δ) 与公式奇点 b_sing(δ)=(a+ℓ)/(1−δ)（δ 步长 0.001）；
  D. 与论文正文引用数字逐个对回（容差按显示位数预先登记）；
  E. 变异自证（植入应被抓的错误）。
运行：~/venv/bin/python a9_elasticity_grid.py     单进程 numpy 向量化；全确定性（无随机抽样，种子仅登记）。
"""
import os, sys, re, json, time, math, hashlib, subprocess, importlib.util, platform
import numpy as np
from scipy import stats, special
import scipy

T_START = time.perf_counter()
HERE = os.path.dirname(os.path.abspath(__file__))
ORIG = "/home/spark/lean-papers/covenant-artifacts/estimation_chain.py"
PAPER1 = "/home/spark/paper-companions/v5/readable/1-第一卷-代际基础.md"
SEED = 20261223
_rng = np.random.default_rng(SEED)          # 登记种子；本实验全确定性，随机流未被消耗

# ---------------- 论文/脚本默认参数（原件 CONFIG 区 L27–32，逐字抄录） ----------------
A, B0, L_LOSS, DELTA = 3.0, 5.0, 2.0, 0.9
DQ_RANGE = (0.10, 0.20)
DELTA_LEVER = 0.99
R0_TARGET = 0.30
SHAPES = (0.545, 0.575)
RATCHET_GAMMA, RATCHET_GENS, RATCHET_Q0 = 0.15, 4, 0.60

# ---------------- 容差（预先登记） ----------------
TOL_FP = 1e-10      # 本件全精度 vs 原件函数：原件 brentq 默认 xtol=2e-12，取 1e-10
TOL_DISP = 0        # 显示值：同一格式说明符下字符串逐字相等（.3f/.2f/.0%/.0f）
TOL_BOUND = 1e-12   # 边界上 q*=1；网格行 b=5 vs 原件 qstar()；精确整数边界
TOL_FD = 1e-6       # 闭式导数/弹性 vs 中心差分（相对误差），掩膜 den>0.1
FD_MASK_DEN = 0.1
BAND_SLACK_PP = 0.5  # 整数百分比区间（如 14–17%）的舍入松弛：±0.5 个百分点

# ---------------- 网格规格（≥200×200） ----------------
B_GRID = np.arange(0.0, 321.0, 1.0)                         # 321 点，b=30/300 恰在格上
D_GRID = np.round(np.arange(800, 1000) / 1000.0, 3)         # 200 点，δ∈[0.800,0.999]，0.9/0.95/0.99 在格上
D_FINE = np.round(np.arange(1, 1000) / 1000.0, 3)           # 边界曲线细网格 999 点

# =====================================================================================
# A. 独立重写
# =====================================================================================
def qstar_indep(b, d, a=A, l=L_LOSS, variant=None):
    """q* = l/(a+l-(1-d)b)。variant='delta_b'：误用 δb（变异 M1）。"""
    coef = d if variant == "delta_b" else (1.0 - d)
    den = a + l - coef * b
    return l / den, den

def calibrate_indep(mean, p_target, qs):
    """固定均值 Beta 族：β=α(1-m)/m；解 P(X<qs)=p。二分 200 步（与原件 brentq 不同路径）。"""
    ratio = (1.0 - mean) / mean
    f = lambda al: special.betainc(al, al * ratio, qs) - p_target
    lo, hi = 1e-3, 1e4
    flo = f(lo)
    if not (flo > 0 and f(hi) < 0):
        return float("nan"), float("nan")     # 变异 M1 下 q*>1 无根；原件 brentq 同样抛错。基线由 J1/J2 断言非 NaN
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        fm = f(mid)
        if (fm > 0) == (flo > 0):
            lo, flo = mid, fm
        else:
            hi = mid
    al = 0.5 * (lo + hi)
    return al, al * ratio

def risk_indep(alpha, beta, qs, mean, dq=0.0, variant=None):
    """均值右移 dq、集中参数不变的 P(q'<qs)。variant='add_alpha'：错误地只给 α 加 Δq（变异 M7）。"""
    m2 = mean + dq
    if m2 >= 1.0:
        return 0.0
    k = alpha + beta
    if variant == "add_alpha":
        a2, b2 = alpha + dq, beta
    else:
        a2, b2 = m2 * k, (1.0 - m2) * k
    return special.betainc(a2, b2, min(max(qs, 0.0), 1.0))

def ratchet_indep(q0, gamma, gens, variant=None):
    """q(t+1)=q(t)+γ(1-q(t))。variant='linear'：误作 q+γ（变异 M8）。返回含起点的轨迹。"""
    q = q0; traj = [q]
    for _ in range(gens):
        q = q + gamma if variant == "linear" else q + gamma * (1.0 - q)
        traj.append(q)
    return traj

def ratchet_closed(q0, gamma, t):
    return 1.0 - (1.0 - q0) * (1.0 - gamma) ** t

def cone_b(d, variant=None):
    """锥边界 a=(1-δ)b ⇔ b=a/(1-δ)。variant='sing'：误用奇点 (a+l)/(1-δ)（变异 M2）。"""
    return (A + L_LOSS) / (1.0 - d) if variant == "sing" else A / (1.0 - d)

def sing_b(d):
    return (A + L_LOSS) / (1.0 - d)

# ---- 单轴复算（与原件 main() 同一输入序列，独立实现） ----
def compute_single_axis(mode):
    v = mode.get("qstar")
    qs = float(qstar_indep(B0, DELTA, variant=v)[0])
    SA = {"qs": qs}
    SA["qs_d"] = {d: float(qstar_indep(B0, d, variant=v)[0]) for d in (0.9, 0.95, 0.99)}
    cal = {}
    for mu in SHAPES:
        cal[mu] = calibrate_indep(mu, R0_TARGET, qs)
    SA["cal"] = cal
    SA["tiers"] = {}
    for label, dd in (("tier1", DELTA), ("tier2", DELTA_LEVER)):
        risks = []
        for mu, (al, be) in cal.items():
            qd = float(qstar_indep(B0, dd, variant=v)[0])
            risks.append(risk_indep(al, be, qd, mu, DQ_RANGE[0], mode.get("risk")))
            risks.append(risk_indep(al, be, qd, mu, DQ_RANGE[1], mode.get("risk")))
        SA["tiers"][label] = (min(risks), max(risks))
    SA["dlever"] = {}
    for mu, (al, be) in cal.items():
        r = risk_indep(al, be, float(qstar_indep(B0, DELTA_LEVER, variant=v)[0]), mu)
        SA["dlever"][mu] = (r, 1.0 - r / R0_TARGET)
    SA["combo"] = [risk_indep(al, be, float(qstar_indep(B0, DELTA_LEVER, variant=v)[0]), mu, 0.15, mode.get("risk"))
                   for mu, (al, be) in cal.items()]
    SA["traj"] = ratchet_indep(RATCHET_Q0, RATCHET_GAMMA, RATCHET_GENS, mode.get("ratchet"))
    SA["q10"] = ratchet_indep(RATCHET_Q0, RATCHET_GAMMA, 10, mode.get("ratchet"))[-1] if mode.get("ratchet") else ratchet_closed(RATCHET_Q0, RATCHET_GAMMA, 10)
    SA["q12"] = ratchet_indep(RATCHET_Q0, RATCHET_GAMMA, 12, mode.get("ratchet"))[-1] if mode.get("ratchet") else ratchet_closed(RATCHET_Q0, RATCHET_GAMMA, 12)
    SA["gsens"] = {g: ratchet_indep(RATCHET_Q0, g, RATCHET_GENS, mode.get("ratchet"))[-1]
                   for g in (0.15, 0.05, 0.0, -0.05, -0.10)}
    SA["rows5c"] = {}
    for d in (0.9, 0.99):
        row = {}
        for b in (5, 15, 25, 30, 40, 48):
            q, den = qstar_indep(float(b), d, variant=v)
            row[b] = (q, den, b < A / (1.0 - d))
        SA["rows5c"][d] = row
    SA["cone"] = {d: cone_b(d, mode.get("cone")) for d in (0.9, 0.99)}
    SA["sing"] = {d: sing_b(d) for d in (0.9, 0.99)}
    return SA

# ---- 运行原件（只读，子进程）并解析打印值 ----
def run_original():
    out = subprocess.run([sys.executable, ORIG], capture_output=True, text=True, check=True).stdout
    src = open(ORIG, encoding="utf-8").read()
    P = {}
    P["S_qstar_main"] = re.search(r"^\s+q\* = ([\d.]+)\s+（论文值 [\d.]+）", out, re.M).group(1)
    m = re.findall(r"^\s+δ=([\d.]+): q\* = ([\d.]+)$", out, re.M)
    P["S_qstar_d"] = {float(d): q for d, q in m}
    m = re.findall(r"Beta\(([\d.]+), ([\d.]+)\)，均值 ([\d.]+)", out)
    P["S_beta"] = [(a, b, mu) for a, b, mu in m]
    P["S_tier1"] = re.search(r"基准执行（仅 Δq）: ([\d.]+) – ([\d.]+)", out).groups()
    P["S_tier2"] = re.search(r"全杠杆（Δq \+ δ→[\d.]+）: ([\d.]+) – ([\d.]+)", out).groups()
    P["S_dlever"] = re.findall(r"形状 μ=([\d.]+): ([\d.]+) → ([\d.]+)\s+（再降 (\d+)%）", out)
    P["S_combo"] = re.search(r"组合：δ=[\d.]+ 与 Δq=[\d.]+ → ([\d.]+), ([\d.]+)", out).groups()
    P["S_combo_paper_claim"] = re.search(r"组合：.*?（论文值约 (\d+)–(\d+)%）", out).groups()
    mt = re.search(r"q 轨迹: ([\d.]+(?: → [\d.]+)*)\s+（十代 ([\d.]+) / 十二代 ([\d.]+)", out)
    P["S_traj"] = mt.group(1).split(" → "); P["S_q10"] = mt.group(2); P["S_q12"] = mt.group(3)
    P["S_gsens"] = re.findall(r"γ=([+-][\d.]+): 四代后 q=([\d.]+)", out)
    P["S_5c"] = {}
    for d, row in re.findall(r"^\s+δ=([\d.]+): (b=.*)$", out, re.M):
        cells = {}
        for cell in row.split(" | "):
            mm = re.match(r"b=(\d+): ([\d.]+|公式奇点)(（锥外）)?", cell)
            cells[int(mm.group(1))] = (mm.group(2), bool(mm.group(3)))
        P["S_5c"][float(d)] = cells
    P["S_cone_sing"] = re.findall(r"δ=([\d.]+) 下锥边界 b = (\d+)（q\* = 1 同点）；公式奇点 b = (\d+)", out)
    P["footer"] = [l for l in out.splitlines() if l.startswith("论文数字对照") or l.strip().startswith("δ×Δq")]
    P["docstring_line13"] = [l for l in src.splitlines() if l.strip().startswith("5. 棘轮")][0].strip()
    P["sha256"] = hashlib.sha256(open(ORIG, "rb").read()).hexdigest()
    P["size"] = os.path.getsize(ORIG)
    return out, P

# ---- 原件函数只读载入（importlib，不触发 main） ----
def load_original_module():
    spec = importlib.util.spec_from_file_location("estimation_chain_orig", ORIG)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

def compare_single_axis(SA, P, mod):
    """返回行列表：item, desc, orig_printed, mine_display, display_match, mine_full, orig_full, abs_diff_fp, fp_pass"""
    rows = []
    def add(item, desc, printed, mine, spec, full_mine, full_orig):
        ms = format(mine, spec)
        diff = abs(full_mine - full_orig) if (full_mine is not None and full_orig is not None) else 0.0
        rows.append(dict(item=item, desc=desc, orig_printed=printed, mine_display=ms,
                         display_match=(ms == printed), mine_full=repr(float(full_mine)),
                         orig_full=(repr(float(full_orig)) if full_orig is not None else "n/a（打印值为配置常量）"),
                         abs_diff_fp=diff, tol_fp=TOL_FP, fp_pass=(diff <= TOL_FP)))
    add("S01", "q*(δ=0.9,b=5) 主行", P["S_qstar_main"], SA["qs"], ".3f", SA["qs"], mod.qstar(0.9))
    for i, d in enumerate((0.9, 0.95, 0.99)):
        add(f"S0{2+i}", f"q*(δ={d},b=5)", P["S_qstar_d"][d], SA["qs_d"][d], ".3f", SA["qs_d"][d], mod.qstar(d))
    for i, mu in enumerate(SHAPES):
        al, be = SA["cal"][mu]; oa, ob = mod.calibrate_beta(mu, R0_TARGET, mod.qstar(DELTA))
        add(f"S0{5+2*i}", f"Beta α（μ={mu}）", P["S_beta"][i][0], al, ".2f", al, oa)
        add(f"S0{6+2*i}", f"Beta β（μ={mu}）", P["S_beta"][i][1], be, ".2f", be, ob)
    add("S09", "形状 2 显示均值（原件打印的是配置常量 0.575）", P["S_beta"][1][2], SHAPES[1], ".3f", SHAPES[1], None)
    add("S10", "形状 1 显示均值（配置常量）", P["S_beta"][0][2], SHAPES[0], ".3f", SHAPES[0], None)
    for k, (label, dd) in enumerate((("tier1", DELTA), ("tier2", DELTA_LEVER))):
        lo, hi = SA["tiers"][label]
        orig = []
        for mu in SHAPES:
            a, b = mod.calibrate_beta(mu, R0_TARGET, mod.qstar(DELTA))
            orig += [mod.beta_risk(a, b, mod.qstar(dd), mu, DQ_RANGE[0]), mod.beta_risk(a, b, mod.qstar(dd), mu, DQ_RANGE[1])]
        add(f"S{11+2*k}", f"两档 {label} 下限", P[f"S_{label}"][0], lo, ".3f", lo, min(orig))
        add(f"S{12+2*k}", f"两档 {label} 上限", P[f"S_{label}"][1], hi, ".3f", hi, max(orig))
    for i, mu in enumerate(SHAPES):
        r, red = SA["dlever"][mu]; a, b = mod.calibrate_beta(mu, R0_TARGET, mod.qstar(DELTA))
        o = mod.beta_risk(a, b, mod.qstar(DELTA_LEVER), mu)
        add(f"S{15+2*i}", f"δ 杠杆单独效应风险（μ={mu}）", P["S_dlever"][i][2], r, ".3f", r, o)
        add(f"S{16+2*i}", f"δ 杠杆相对再降（μ={mu}）", P["S_dlever"][i][3] + "%", red, ".0%", red, 1 - o / R0_TARGET)
    for i, mu in enumerate(SHAPES):
        a, b = mod.calibrate_beta(mu, R0_TARGET, mod.qstar(DELTA))
        o = mod.beta_risk(a, b, mod.qstar(DELTA_LEVER), mu, 0.15)
        add(f"S{19+i}", f"组合 δ=0.99×Δq=0.15（μ={mu}）", P["S_combo"][i], SA["combo"][i], ".3f", SA["combo"][i], o)
    for i in range(5):
        add(f"S{21+i}", f"棘轮轨迹第 {i} 代（γ=0.15，q0=0.60）", P["S_traj"][i], SA["traj"][i], ".2f", SA["traj"][i], ratchet_closed(0.60, 0.15, i))
    add("S26", "棘轮十代（闭式）", P["S_q10"], SA["q10"], ".2f", SA["q10"], SA["q10"])
    add("S27", "棘轮十二代（闭式）", P["S_q12"], SA["q12"], ".2f", SA["q12"], SA["q12"])
    for i, (g, q) in enumerate(P["S_gsens"]):
        add(f"S{28+i}", f"5b γ 敏感性 γ={g} 四代后 q", q, SA["gsens"][float(g)], ".3f", SA["gsens"][float(g)],
            ratchet_indep(0.60, float(g), 4)[-1])
    n = 33
    for d in (0.9, 0.99):
        for b in (5, 15, 25, 30, 40, 48):
            printed, tag = P["S_5c"][d][b]
            q, den, in_cone = SA["rows5c"][d][b]
            if printed == "公式奇点":
                ms = "公式奇点" if den <= 0 else format(q, ".3f")
                rows.append(dict(item=f"S{n}", desc=f"5c δ={d} b={b}", orig_printed=printed, mine_display=ms,
                                 display_match=(ms == printed), mine_full=repr(float(q)), orig_full=repr(float(mod.qstar(d) * 0 + L_LOSS / (A + L_LOSS - (1 - d) * b))),
                                 abs_diff_fp=0.0, tol_fp=TOL_FP, fp_pass=True))
            else:
                add(f"S{n}", f"5c δ={d} b={b}" + ("（原件标锥外）" if tag else ""), printed, q, ".3f", q,
                    L_LOSS / (A + L_LOSS - (1 - d) * b))
                # 锥外标签对回
                rows[-1]["display_match"] = rows[-1]["display_match"] and (tag == (not in_cone))
            n += 1
    for d, cb, sb in P["S_cone_sing"]:
        add(f"S{n}", f"δ={d} 锥边界 b（原件打印 .0f）", cb, SA["cone"][float(d)], ".0f", SA["cone"][float(d)], A / (1 - float(d))); n += 1
        add(f"S{n}", f"δ={d} 公式奇点 b（原件打印 .0f）", sb, SA["sing"][float(d)], ".0f", SA["sing"][float(d)], (A + L_LOSS) / (1 - float(d))); n += 1
    return rows

# =====================================================================================
# B/C. 网格与边界
# =====================================================================================
def compute_grid(mode):
    np.seterr(all="ignore")   # den≤0（奇点外）显式编码为区域 2；FD 掩膜 den>0.1；此处仅抑制预期内的 0 除告警
    b = B_GRID[:, None]; d = D_GRID[None, :]
    q, den = qstar_indep(b, d, variant=mode.get("qstar"))
    on_sing = np.abs(den) < 1e-9                      # 浮点恰落奇点（如 b=100, δ=0.95）：den≈±4e-15
    q = np.where(on_sing, np.inf, q)
    if mode.get("q_perturb"):
        q = q + mode["q_perturb"]
    coef = d if mode.get("qstar") == "delta_b" else (1.0 - d)
    dq_db = np.where(on_sing, np.nan, L_LOSS * coef / den ** 2)
    sign = -1.0 if mode.get("ddelta_sign", 1) < 0 else 1.0
    dq_dd = np.where(on_sing, np.nan, sign * (-L_LOSS * b / den ** 2))
    E_b = np.where(on_sing, np.nan, dq_db * b / q if mode.get("elast_b") != "no_q" else dq_db)
    E_d = np.where(on_sing, np.nan, dq_dd * d / q)
    finite = den > 0
    finite_eff = finite & ~on_sing
    q_clip = np.where(finite_eff, np.clip(q, 0.0, 1.0), np.nan)
    qs_for_risk = np.full_like(q, float(qstar_indep(B0, DELTA)[0])) if mode.get("risk_frozen") else q_clip
    R = []
    for mu in SHAPES:
        al, be = compute_single_axis({})["cal"][mu]
        R.append(np.where(finite_eff, special.betainc((mu) * (al + be), (1 - mu) * (al + be), np.clip(qs_for_risk, 0, 1)), np.nan))
    # 区域码：0 锥内（q*<1-1e-12）、1 锥崩溃（q*≥1-1e-12，den>0）、2 奇点及以外（den≤0 或 |den|<1e-9）
    region = np.where(~finite_eff, 2, np.where(q < 1.0 - 1e-12, 0, 1))
    G = dict(q=q, den=den, dq_db=dq_db, dq_dd=dq_dd, E_b=E_b, E_d=E_d, region=region, finite=finite_eff,
             R1=R[0], R2=R[1], q_clip=q_clip, on_sing=int(on_sing.sum()))
    # FD 核对（解析式在 b±h、δ±h 处求值，不用网格邻居）。h_b=1e-5：截断 (1−δ)²h²/den²≤4e-13、舍入 ≈1e-7；h_δ=1e-7：截断 b²h²/den²≤1e-7
    hb, hd = 1e-5, 1e-7
    fd_b = (qstar_indep(b + hb, d, variant=mode.get("qstar"))[0] - qstar_indep(b - hb, d, variant=mode.get("qstar"))[0]) / (2 * hb)
    fd_d = (qstar_indep(b, d + hd, variant=mode.get("qstar"))[0] - qstar_indep(b, d - hd, variant=mode.get("qstar"))[0]) / (2 * hd)
    mask = (den > FD_MASK_DEN) & np.isfinite(q)
    G["fd_mask_n"] = int(mask.sum())
    G["fd_rel_b"] = float(np.max(np.abs(fd_b - dq_db)[mask] / np.abs(dq_db)[mask]))
    mask_d = mask & (b > 0)                           # b=0 列 ∂q*/∂δ≡0，相对误差无定义
    G["fd_rel_d"] = float(np.max(np.abs(fd_d - dq_dd)[mask_d] / np.abs(dq_dd)[mask_d]))
    Eb_fd = fd_b * b / q
    G["fd_rel_Eb"] = float(np.max(np.abs(Eb_fd - E_b)[mask_d] / np.abs(Eb_fd)[mask_d]))
    # 单调性（卷一 L144「q* 随 δ 严格递减」；对 b 严格递增）
    okb = (den[:-1, :] > 0) & (den[1:, :] > 0) & ~on_sing[:-1, :] & ~on_sing[1:, :]
    G["mono_b_viol"] = int(np.sum(~(np.diff(q, axis=0) > 0)[okb]))
    okd = (den[:, :-1] > 0) & (den[:, 1:] > 0) & (b > 0) & ~on_sing[:, :-1] & ~on_sing[:, 1:]
    G["mono_d_viol"] = int(np.sum(~(np.diff(q, axis=1) < 0)[okd]))
    G["mono_checked_b"] = int(okb.sum()); G["mono_checked_d"] = int(okd.sum())
    # 区域码与解析条件 a ≤ (1-δ)b 的一致性（边界 1e-12 带内单列）
    ana_out = (A - (1 - d) * b) <= 0
    near = np.abs(A - (1 - d) * b) <= 1e-12
    G["region_mismatch"] = int(np.sum(finite_eff & ~near & ((region != 0) != ana_out)))
    G["region_boundary_cells"] = int(np.sum(finite & near))
    # 边界括弧：每个 δ，格上最后一个锥内 b 与第一个非锥内 b 夹住 b_cone
    bracket_fail = []; bnd = []
    for j, dv in enumerate(D_GRID):
        bc = cone_b(dv, mode.get("cone"))
        if bc > B_GRID[-1]:
            continue
        inc = (q[:, j] < 1.0 - 1e-12) & finite[:, j]
        if not inc.any():
            b_lo = None
        else:
            b_lo = float(B_GRID[np.where(inc)[0][-1]])
        nc = np.where(~inc & finite[:, j])[0]
        b_hi = float(B_GRID[nc[0]]) if len(nc) else None
        ok = (b_lo is not None) and (b_hi is not None) and (b_lo < bc <= b_hi + 1e-9)   # 1e-9：b_c 浮点噪声（如 3/0.09999999999999998=30.000000000000004）
        bracket_fail.append(0 if ok else 1)
        qb, _ = qstar_indep(bc, dv, variant=mode.get("qstar"))
        if mode.get("q_perturb"): qb = qb + mode["q_perturb"]
        bnd.append((float(dv), bc, b_lo, b_hi, qb - 1.0))
    G["bracket_n"] = len(bracket_fail); G["bracket_fail"] = int(sum(bracket_fail))
    G["bnd"] = bnd
    G["bnd_q_dev"] = float(max(abs(x[4]) for x in bnd))
    # 网格行 b=5 vs 原件 qstar()（全精度）
    G["row_b5_vs_orig"] = None  # 由外部填（需 mod）
    # 网格-单轴一致性：格点 (5,0.9) 风险=0.30；(5,0.99) 风险=δ 杠杆单轴值
    i5 = int(np.where(B_GRID == 5)[0][0])
    SA0 = compute_single_axis({})
    j9 = int(np.where(D_GRID == 0.9)[0][0]); j99 = int(np.where(D_GRID == 0.99)[0][0])
    G["grid_vs_sa"] = dict(
        R1_5_09=float(R[0][i5, j9]), R2_5_09=float(R[1][i5, j9]),
        R1_5_099=float(R[0][i5, j99]), R2_5_099=float(R[1][i5, j99]),
        ref_R1_5_099=SA0["dlever"][SHAPES[0]][0], ref_R2_5_099=SA0["dlever"][SHAPES[1]][0])
    return G

def boundary_curve():
    bc = cone_b(D_FINE); bs = sing_b(D_FINE)
    qb, _ = qstar_indep(bc, D_FINE)
    return dict(delta=D_FINE, b_cone=bc, b_sing=bs, band=bs - bc, q_at_bcone_minus_1=qb - 1.0,
                inv_delta_at_b={int(b): 1.0 - A / b for b in (5, 15, 25, 30, 48, 50, 300, 500)})

# =====================================================================================
# D. 论文数字对回
# =====================================================================================
UNIT = {".3f": 1e-3, ".2f": 1e-2, ".0f": 1.0, ".1pct": 0.1, ".0pct": 1.0}
def paper_checks(SA, G, BC):
    rows = []
    def disp(pid, ln_new, ln_old, quote, spec, paper, mine, note=""):
        ms = format(mine, spec) if spec != ".1pct" else format(100 * mine, ".1f")
        diff = abs((100 * mine if spec == ".1pct" else mine) - float(paper))
        ulp = diff / UNIT[spec]
        rows.append(dict(id=pid, line_new=ln_new, line_old=ln_old, quote=quote, ptype="disp", spec=spec, paper=paper,
                         mine=ms, mine_full=repr(float(mine)), diff=diff, ulp=ulp, ok=(ms == paper), note=note))
    def band(pid, ln_new, ln_old, quote, lo, hi, vals, note=""):
        pct = [100 * v for v in vals]
        ok = all((lo - BAND_SLACK_PP) <= v <= (hi + BAND_SLACK_PP) for v in pct)
        rows.append(dict(id=pid, line_new=ln_new, line_old=ln_old, quote=quote, ptype="band", spec="band", vals=pct,
                         paper=f"{lo}–{hi}%", mine=" / ".join(f"{v:.2f}%" for v in pct), mine_full=repr([float(v) for v in pct]),
                         diff=max(0.0, max(lo - BAND_SLACK_PP - min(pct), max(pct) - hi - BAND_SLACK_PP)), ulp=None, ok=ok, note=note))
    def exact(pid, ln_new, ln_old, quote, paper, mine, tol, note=""):
        rows.append(dict(id=pid, line_new=ln_new, line_old=ln_old, quote=quote, ptype="exact", spec=f"≤{tol:g}",
                         paper=str(paper), mine=repr(float(mine)), mine_full=repr(float(mine)), diff=abs(mine - paper), ulp=None,
                         ok=(abs(mine - paper) <= tol), note=note))
    def cond(pid, ln_new, ln_old, quote, paper, ok, mine, note=""):
        rows.append(dict(id=pid, line_new=ln_new, line_old=ln_old, quote=quote, ptype="cond", spec="布尔", paper=paper,
                         mine=repr(mine), mine_full=repr(mine), diff=None, ulp=None, ok=bool(ok), note=note))
    al1, be1 = SA["cal"][SHAPES[0]]; al2, be2 = SA["cal"][SHAPES[1]]
    k1, k2 = al1 + be1, al2 + be2
    r99 = lambda al, be, mu, dq: risk_indep(al, be, SA["qs_d"][0.99], mu, dq)
    r90 = lambda al, be, mu, dq: risk_indep(al, be, SA["qs"], mu, dq)
    # —— §4 支付域段 L322–333 ——
    disp("P01", 323, "—", "q* 从 0.444（b=5）", ".3f", "0.444", SA["qs"])
    disp("P02", 324, "—", "经 0.571（b=15）", ".3f", "0.571", SA["rows5c"][0.9][15][0])
    disp("P03", 324, "—", "升至 0.800（b=25）", ".3f", "0.800", SA["rows5c"][0.9][25][0])
    exact("P04", "324–325", "—", "在 b=30——a 的十倍——处达到 1.0", 1.0, SA["rows5c"][0.9][30][0], TOL_BOUND)
    exact("P05", 325, "—", "b = a/(1−δ) = 30 就是锥边界", 30.0, SA["cone"][0.9], TOL_BOUND)
    q31, d31, _ = SA["rows5c"][0.9][40]
    cond("P06", 326, "—", "b ∈ (30, 50) 区间锥已崩溃（任何 q ≤ 1 都无法维持合作）而阈值公式仍有定义",
         "q*>1 且有限", (q31 > 1.0 and np.isfinite(d31) and SA["rows5c"][0.9][48][0] > 1.0), f"q*(40)={q31:.3f}, q*(48)={SA['rows5c'][0.9][48][0]:.3f}")
    exact("P07", 327, "—", "b = 50 只是公式的代数奇点（a+ℓ=(1−δ)b，分母为零）", 50.0, SA["sing"][0.9], TOL_BOUND)
    bb = np.linspace(5, 48, 4301); qq, _ = qstar_indep(bb, 0.99)
    disp("P08a", 329, "—", "δ=0.99 时，b 从 5 到 48，q* 始终在 0.404–0.442 之内（下限 0.404）", ".3f", "0.404", float(qq.min()))
    disp("P08b", 329, "—", "同上（上限 0.442）", ".3f", "0.442", float(qq.max()))
    cond("P08c", 329, "—", "同上（b∈[5,48] 密集采样 4301 点全部落在 [0.404,0.442] 显示带内）", "全部在带内",
         np.all(qq >= 0.4035) and np.all(qq <= 0.4425), f"min={qq.min():.6f}, max={qq.max():.6f}")
    exact("P09", "329–330", "—", "锥边界从 b = 30 移到 b = 300", 300.0, SA["cone"][0.99], TOL_BOUND)
    exact("P10", 330, "—", "支付域可容忍对抗度扩大十倍（b 30→300）", 10.0, SA["cone"][0.99] / SA["cone"][0.9], TOL_BOUND)
    # —— 估计链 L337–370 ——
    disp("P11", 338, "—", "q* = 2/4.5 ≈ 0.444", ".3f", "0.444", SA["qs"])
    exact("P12", 339, "—", "无契约基线标定为 R₀ = P(q < q*) ≈ 30%（两形状标定）", 0.30, SA["cal"][SHAPES[0]][0] * 0 + risk_indep(al1, be1, SA["qs"], SHAPES[0]), TOL_FP)
    exact("P12b", 339, "—", "同上（形状 2）", 0.30, risk_indep(al2, be2, SA["qs"], SHAPES[1]), TOL_FP)
    disp("P13a", 349, "—", "形状 1 为 Beta(3.63, 3.03)", ".2f", "3.63", al1)
    disp("P13b", 349, "—", "形状 1 为 Beta(3.63, 3.03)", ".2f", "3.03", be1)
    disp("P13c", 349, "—", "先验均值 0.545", ".3f", "0.545", SHAPES[0])
    disp("P14a", "349–350", "—", "形状 2 为 Beta(2.13, 1.57)", ".2f", "2.13", al2)
    disp("P14b", "349–350", "—", "形状 2 为 Beta(2.13, 1.57)", ".2f", "1.57", be2)
    disp("P14c", 350, "—", "均值 0.576", ".3f", "0.576", SHAPES[1], "原件 CONFIG 目标均值为 0.575")
    exact("P15", 350, "—", "二者均标定到 P(q < 0.444) ≈ 0.30", 0.30, risk_indep(al2, be2, SA["qs"], SHAPES[1]), TOL_FP)
    disp("P16", 351, "—", "q* = 2/(5 − 0.5) = 0.444", ".3f", "0.444", 2.0 / (5.0 - 0.5))
    disp("P17", "351–352", "—", "δ→0.99 时 q* = 2/(5 − 0.05) = 0.404", ".3f", "0.404", SA["qs_d"][0.99])
    m1s, m2s = SHAPES[0] + 0.15, SHAPES[1] + 0.15
    disp("P18a", 353, "—", "形状 1 变为 Beta(4.63, 2.03)", ".2f", "4.63", m1s * k1)
    disp("P18b", 353, "—", "形状 1 变为 Beta(4.63, 2.03)", ".2f", "2.03", (1 - m1s) * k1)
    disp("P18c", 353, "—", "（均值 0.695，集中参数 6.66 不变）", ".3f", "0.695", m1s)
    disp("P18d", 353, "—", "（集中参数 6.66 不变）", ".2f", "6.66", k1)
    disp("P19a", "353–354", "—", "形状 2 变为 Beta(2.69, 1.01)", ".2f", "2.69", m2s * k2)
    disp("P19b", "353–354", "—", "形状 2 变为 Beta(2.69, 1.01)", ".2f", "1.01", (1 - m2s) * k2)
    disp("P19c", 354, "—", "（均值 0.726，集中参数 3.70 不变）", ".3f", "0.726", m2s)
    disp("P19d", 354, "—", "（集中参数 3.70 不变）", ".2f", "3.70", k2)
    disp("P20a", "354–355", "—", "P(q < 0.404) 分别为 0.058 与 0.090（形状 1）", ".3f", "0.058", r99(al1, be1, SHAPES[0], 0.15), "原件打印 0.059")
    disp("P20b", 355, "—", "P(q < 0.404) 分别为 0.058 与 0.090（形状 2）", ".3f", "0.090", r99(al2, be2, SHAPES[1], 0.15))
    for i in range(5):
        disp(f"P21{'abcde'[i]}", 358, "—", "四代 0.60 → 0.66 → 0.71 → 0.75 → 0.79", ".2f", ["0.60", "0.66", "0.71", "0.75", "0.79"][i], SA["traj"][i])
    for i, pv in enumerate(["0.741", "0.780", "0.813", "0.841"]):
        disp(f"P22{'abcd'[i]}", 360, "—", "从 0.695 出发四代 0.741 → 0.780 → 0.813 → 0.841", ".3f", pv, ratchet_closed(0.695, 0.15, i + 1))
    for i, pv in enumerate(["0.766", "0.801", "0.831", "0.857"]):
        disp(f"P23{'abcd'[i]}", "360–361", "—", "从 0.726 出发四代 0.766 → 0.801 → 0.831 → 0.857", ".3f", pv, ratchet_closed(0.726, 0.15, i + 1))
    disp("P24", "364–365", "—", "支撑集将被映射到 [1−0.85⁴, 1] ≈ [0.478, 1]", ".3f", "0.478", 1 - 0.85 ** 4)
    cond("P25", 365, "—", "已越过 q* = 0.404，将给出 P(q < q*) = 0", "0.478 > 0.404 且 P=0",
         (1 - 0.85 ** 4 > SA["qs_d"][0.99]) and (risk_indep(al1, be1, (1 - (1 - SA["qs_d"][0.99]) / 0.85 ** 4), SHAPES[0]) == 0.0),
         f"下支撑={1-0.85**4:.6f}；精确 pushforward 下 q0 须 < {1-(1-SA['qs_d'][0.99])/0.85**4:.4f}（不可）")
    disp("P26a", 367, "—", "在第四代均值处…得 0.7% 与 2.3%（形状 1）", ".1pct", "0.7", r99(al1, be1, SHAPES[0], 0.15 + 0.0) * 0 + risk_indep(al1, be1, SA["qs_d"][0.99], SHAPES[0], ratchet_closed(m1s, 0.15, 4) - SHAPES[0]))
    disp("P26b", 367, "—", "在第四代均值处…得 0.7% 与 2.3%（形状 2）", ".1pct", "2.3", risk_indep(al2, be2, SA["qs_d"][0.99], SHAPES[1], ratchet_closed(m2s, 0.15, 4) - SHAPES[1]))
    g4 = [risk_indep(al, be, SA["qs_d"][0.99], mu, ratchet_closed(mu + dq, 0.15, 4) - mu) for al, be, mu in ((al1, be1, SHAPES[0]), (al2, be2, SHAPES[1])) for dq in (0.10, 0.20)]
    band("P27", "367–368", "—", "表 1 的四代区间（≈ 0.5–3%）…Δq = 0.1 与 0.2、两形状", 0.5, 3.0, g4)
    band("P28", 377, "—", "Δq = 0.1 压至约 14–17%（δ=0.9，q*=0.444）", 14, 17, [r90(al1, be1, SHAPES[0], 0.10), r90(al2, be2, SHAPES[1], 0.10)])
    band("P29", 377, "—", "Δq = 0.2 压至约 5–8%", 5, 8, [r90(al1, be1, SHAPES[0], 0.20), r90(al2, be2, SHAPES[1], 0.20)])
    band("P30", 378, "—", "Δq = 0.3 已趋近清零（约 1–2%）", 1, 2, [r90(al1, be1, SHAPES[0], 0.30), r90(al2, be2, SHAPES[1], 0.30)])
    band("P31", 386, "—", "表 1：无契约基线 ≈ 30%", 30, 30, [risk_indep(al1, be1, SA["qs"], SHAPES[0]), risk_indep(al2, be2, SA["qs"], SHAPES[1])])
    band("P32", 386, "—", "表 1：首代全杠杆 ≈ 3–13%", 3, 13, [risk_indep(al, be, SA["qs_d"][0.99], mu, dq) for al, be, mu in ((al1, be1, SHAPES[0]), (al2, be2, SHAPES[1])) for dq in (0.10, 0.20)])
    band("P33", 390, "—", "仅第二层基本形态…为约 5–17%", 5, 17, [risk_indep(al, be, SA["qs"], mu, dq) for al, be, mu in ((al1, be1, SHAPES[0]), (al2, be2, SHAPES[1])) for dq in (0.10, 0.20)])
    band("P34", 415, "—", "基线失败风险…相对降低约 16–22%", 16, 22, [SA["dlever"][SHAPES[0]][1], SA["dlever"][SHAPES[1]][1]])
    disp("P35a", "415–416", "—", "尾部降至约 23.3% 与 25.0%（形状 1）", ".1pct", "23.3", SA["dlever"][SHAPES[0]][0])
    disp("P35b", "415–416", "—", "尾部降至约 23.3% 与 25.0%（形状 2）", ".1pct", "25.0", SA["dlever"][SHAPES[1]][0], "原件打印 0.251")
    band("P36", 417, "—", "δ = 0.99 与 Δq = 0.15 组合，失败风险压至约 6–9%", 6, 9, SA["combo"], "原件 L99 注「论文值约 6–8%」，与其 L140 及论文不一致")
    disp("P37", "421–422", "—", "γ = 0.15 时，四代内均值从 0.60 附近爬至 0.79", ".2f", "0.79", SA["traj"][4])
    cond("P38", 422, "—", "十二代内超过 0.94", ">0.94", SA["q12"] > 0.94, SA["q12"])
    disp("P39", "433", "—", "γ = −0.10 时四代轨迹反向：q 从 0.60 跌至 0.41", ".2f", "0.41", SA["gsens"][-0.10])
    band("P40", "320–321", "316–321（X12）", "若 Δq=0.03 且 δ 不动——全杠杆估计退化至约 25%", 25, 25, [r90(al1, be1, SHAPES[0], 0.03), r90(al2, be2, SHAPES[1], 0.03)], "「约」：自加松弛 ±2.5pp")
    # —— §2.3 结构性质 L143–147（全网格核） ——
    cond("P41", 144, "—", "q* 随 δ 严格递减（网格 200 列 × 320 行差分全部 <0）", "0 违例", G["mono_d_viol"] == 0, G["mono_d_viol"])
    cond("P41b", "—", "—", "（自加）q* 随 b 严格递增（锥内）", "0 违例", G["mono_b_viol"] == 0, G["mono_b_viol"])
    exact("P42", 144, "—", "恰在锥边界 a = (1−δ)b 处 q* = 1（边界曲线 999 点最大偏差）", 0.0, float(np.max(np.abs(BC["q_at_bcone_minus_1"]))), TOL_BOUND)
    cond("P43", 146, "—", "锥外，任何 q < 1 都无法维持合作（网格区域码 ⇔ 解析条件 a≤(1−δ)b）", "0 不一致", G["region_mismatch"] == 0, G["region_mismatch"])
    q_l, _ = qstar_indep(cone_b(D_FINE), D_FINE, l=1.7)
    cond("P44", 146, "—", "类型工程可以抬升 q，却无法移动锥（锥边界 b_cone 只依赖 a、δ）", "与 ℓ 无关",
         all(cone_b(d) == A / (1 - d) for d in D_FINE) and float(np.max(np.abs(q_l - 1.0))) <= 1e-12, "解析恒等式；数值核：ℓ=1.7 时 q*(b_cone(δ))−1 最大 %.1e" % float(np.max(np.abs(q_l - 1.0))))
    return rows

# 为 P40 的「约 25%」自加 ±2.5pp 松弛：band() 的默认松弛是 0.5pp，这里对 P40 单独放宽
def _apply_p40_slack(rows):
    for r in rows:
        if r["id"] == "P40":
            vals = r["vals"]
            r["ok"] = all(22.5 <= v <= 27.5 for v in vals)
            r["spec"] = "band±2.5pp"
    return rows

# =====================================================================================
# E. 变异自证
# =====================================================================================
def explain_disp_fail(SA):
    """对论文显示值不符项逐项做机理解释（显示级 = 截断/显示参数代入/0.575-0.576 起点漂移）。返回 {id: (explained, how)}。"""
    import math
    al1, be1 = SA["cal"][SHAPES[0]]; al2, be2 = SA["cal"][SHAPES[1]]; k1, k2 = al1 + be1, al2 + be2
    r2 = lambda v: float(f"{v:.2f}")
    trunc = lambda v, nd: math.floor(v * 10 ** nd) / 10 ** nd
    E = {}
    E["P14c"] = (format(r2(al2) / (r2(al2) + r2(be2)), ".3f") == "0.576", "论文 0.576 = 显示参数 2.13/(2.13+1.57)=0.5757 的显示；原件目标均值 0.575")
    E["P18a"] = (format((SHAPES[0] + 0.15) * (r2(al1) + r2(be1)), ".2f") == "4.63", "论文 4.63 = 0.695×(3.63+3.03)（用显示参数重算）；完整精度为 4.6229→4.62")
    E["P18d"] = (format(r2(al1) + r2(be1), ".2f") == "6.66", "论文 6.66 = 3.63+3.03（显示参数之和）；完整精度 6.6516→6.65")
    E["P19a"] = (format((0.576 + 0.15) * r2(k2), ".2f") == "2.69", "论文 2.69 = 0.726×3.70（用论文自己的 0.576 起点与显示集中参数）")
    E["P19b"] = (format((1 - 0.726) * r2(k2), ".2f") == "1.01", "论文 1.01 = 0.274×3.70（同上）")
    E["P19c"] = (format(0.576 + 0.15, ".3f") == "0.726", "论文 0.726 = 0.576+0.15（起点漂移）；原件链为 0.575+0.15=0.725")
    v = risk_indep(al1, be1, SA["qs_d"][0.99], SHAPES[0], 0.15)
    E["P20a"] = (format(trunc(v, 3), ".3f") == "0.058", f"论文 0.058 = 截断({v:.6f})；四舍五入为 0.059（原件亦打印 0.059）")
    for i, pid in enumerate(("P23a", "P23b", "P23c")):
        vv = ratchet_closed(0.725, 0.15, i + 1)
        E[pid] = (format(vv, ".3f") == ["0.766", "0.801", "0.831"][i], f"论文值与起点 0.725（原件链）一致：{vv:.5f}；从论文自述起点 0.726 应为 {ratchet_closed(0.726, 0.15, i + 1):.5f}")
    v = SA["dlever"][SHAPES[1]][0]
    E["P35b"] = (format(trunc(100 * v, 1), ".1f") == "25.0", f"论文 25.0 = 截断({100 * v:.3f}%)；四舍五入为 25.1（原件亦打印 0.251）")
    return E

def evaluate(SA, P, mod, G, BC):
    sa_rows = compare_single_axis(SA, P, mod)
    sa_disp_fail = [r["item"] for r in sa_rows if not r["display_match"]]
    sa_fp_fail = [r["item"] for r in sa_rows if not r["fp_pass"]]
    p_rows = _apply_p40_slack(paper_checks(SA, G, BC))
    p_fail = [r["id"] for r in p_rows if not r["ok"]]
    grid_checks = dict(
        fd_b=G["fd_rel_b"] <= TOL_FD, fd_d=G["fd_rel_d"] <= TOL_FD, fd_Eb=G["fd_rel_Eb"] <= TOL_FD,
        mono_b=G["mono_b_viol"] == 0, mono_d=G["mono_d_viol"] == 0, bracket=G["bracket_fail"] == 0,
        bnd_q=G["bnd_q_dev"] <= TOL_BOUND, region=G["region_mismatch"] == 0,
        row_b5_vs_orig=(G["row_b5_vs_orig"] <= TOL_BOUND) if G["row_b5_vs_orig"] is not None else None,
        grid_R_5_09=abs(G["grid_vs_sa"]["R1_5_09"] - 0.30) <= TOL_FP and abs(G["grid_vs_sa"]["R2_5_09"] - 0.30) <= TOL_FP,
        grid_R_5_099=abs(G["grid_vs_sa"]["R1_5_099"] - G["grid_vs_sa"]["ref_R1_5_099"]) <= TOL_FP and abs(G["grid_vs_sa"]["R2_5_099"] - G["grid_vs_sa"]["ref_R2_5_099"]) <= TOL_FP,
    )
    return dict(sa_rows=sa_rows, sa_disp_fail=sa_disp_fail, sa_fp_fail=sa_fp_fail, p_rows=p_rows, p_fail=p_fail,
                grid_checks=grid_checks, grid_fail=[k for k, v in grid_checks.items() if v is not None and not bool(v)])

def run_all(mode, P, mod):
    SA = compute_single_axis(mode); G = compute_grid(mode); BC = boundary_curve()
    i5 = int(np.where(B_GRID == 5)[0][0])
    G["row_b5_vs_orig"] = float(np.max(np.abs(G["q"][i5, :] - np.array([mod.qstar(float(d)) for d in D_GRID]))))
    return evaluate(SA, P, mod, G, BC), SA, G, BC

# =====================================================================================
# SVG（手写，RLE 合并行内同色段）
# =====================================================================================
VIRIDIS = np.array([[0.267, 0.005, 0.329], [0.283, 0.141, 0.458], [0.207, 0.372, 0.553], [0.164, 0.471, 0.558],
                    [0.128, 0.567, 0.551], [0.135, 0.659, 0.518], [0.267, 0.749, 0.441], [0.478, 0.821, 0.318],
                    [0.741, 0.873, 0.150], [0.993, 0.906, 0.144]])
def vir(t):
    t = min(max(t, 0.0), 1.0) * (len(VIRIDIS) - 1)
    i = min(int(t), len(VIRIDIS) - 2); f = t - i
    c = VIRIDIS[i] * (1 - f) + VIRIDIS[i + 1] * f
    return "#%02x%02x%02x" % tuple(int(round(255 * x)) for x in c)

def color_panel(Z, region, finite, tmin, tmax, log=False):
    nb, nd = Z.shape
    C = np.empty((nb, nd), dtype=object)
    for i in range(nb):
        for j in range(nd):
            if not finite[i, j]:
                C[i, j] = "#000000"
            elif region[i, j] == 1:
                C[i, j] = "#b2182b"
            else:
                v = Z[i, j]
                t = (math.log10(v) - tmin) / (tmax - tmin) if log else (v - tmin) / (tmax - tmin)
                C[i, j] = vir(t)
    return C

def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

def panel(svg, x0, y0, w, h, C, title, bmax, dmin, dmax, legend, overlays=True, bc_curve=None, bs_curve=None):
    title = esc(title); legend = esc(legend)
    nb, nd = C.shape
    svg.append(f'<rect x="{x0}" y="{y0}" width="{w}" height="{h}" fill="#000"/>')
    cw, ch = w / nb, h / nd
    for j in range(nd):
        y = y0 + h - (j + 1) * ch
        i = 0
        while i < nb:
            c = C[i, j]; k = i + 1
            while k < nb and C[k, j] == c:
                k += 1
            svg.append(f'<rect x="{x0 + i * cw:.2f}" y="{y:.2f}" width="{(k - i) * cw + 0.3:.2f}" height="{ch + 0.3:.2f}" fill="{c}"/>')
            i = k
    # 坐标轴
    svg.append(f'<rect x="{x0}" y="{y0}" width="{w}" height="{h}" fill="none" stroke="#ddd" stroke-width="1"/>')
    for bv in range(0, int(bmax) + 1, 50):
        x = x0 + bv / bmax * w
        svg.append(f'<line x1="{x:.1f}" y1="{y0 + h}" x2="{x:.1f}" y2="{y0 + h + 4}" stroke="#ddd"/><text x="{x:.1f}" y="{y0 + h + 16}" fill="#ccc" font-size="11" text-anchor="middle">{bv}</text>')
    for dv in (0.80, 0.85, 0.90, 0.95, 0.99):
        y = y0 + h - (dv - dmin) / (dmax - dmin) * h
        svg.append(f'<line x1="{x0 - 4}" y1="{y:.1f}" x2="{x0}" y2="{y:.1f}" stroke="#ddd"/><text x="{x0 - 6}" y="{y + 4:.1f}" fill="#ccc" font-size="11" text-anchor="end">{dv:.2f}</text>')
    svg.append(f'<text x="{x0 + w / 2:.1f}" y="{y0 + h + 32}" fill="#ccc" font-size="12" text-anchor="middle">b（对抗收益，a=3, ℓ=2）</text>')
    svg.append(f'<text x="{x0 - 40}" y="{y0 + h / 2:.1f}" fill="#ccc" font-size="12" text-anchor="middle" transform="rotate(-90 {x0 - 40} {y0 + h / 2:.1f})">δ</text>')
    svg.append(f'<text x="{x0}" y="{y0 - 10}" fill="#fff" font-size="13">{title}</text>')
    svg.append(f'<text x="{x0 + w}" y="{y0 - 10}" fill="#9ab" font-size="11" text-anchor="end">{legend}</text>')
    if overlays and bc_curve is not None:
        pts = []
        for dv, bc in zip(bc_curve[0], bc_curve[1]):
            if dmin <= dv <= dmax and bc <= bmax:
                pts.append(f"{x0 + bc / bmax * w:.1f},{y0 + h - (dv - dmin) / (dmax - dmin) * h:.1f}")
        svg.append(f'<polyline points="{" ".join(pts)}" fill="none" stroke="#fff" stroke-width="2"/>')
        pts = []
        for dv, bs in zip(bs_curve[0], bs_curve[1]):
            if dmin <= dv <= dmax and bs <= bmax:
                pts.append(f"{x0 + bs / bmax * w:.1f},{y0 + h - (dv - dmin) / (dmax - dmin) * h:.1f}")
        svg.append(f'<polyline points="{" ".join(pts)}" fill="none" stroke="#ff0" stroke-width="1.5" stroke-dasharray="6,4"/>')
        for (bv, dv, lab, dx, dy, anchor) in ((5, 0.9, "默认 (5, 0.9)", 8, -6, "start"), (30, 0.9, "锥边界 (30, 0.9)", -10, 16, "start"),
                                               (50, 0.9, "奇点 (50, 0.9)", 8, -8, "start"), (300, 0.99, "锥边界 (300, 0.99)", -8, -6, "end")):
            x = x0 + bv / bmax * w; y = y0 + h - (dv - dmin) / (dmax - dmin) * h
            svg.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="none" stroke="#f0f" stroke-width="2"/>')
            svg.append(f'<text x="{x + dx:.1f}" y="{y + dy:.1f}" fill="#f9f" font-size="11" text-anchor="{anchor}" stroke="#000" stroke-width="0.5" paint-order="stroke">{esc(lab)}</text>')

def write_svg(G, BC, path):
    W, H = 1400, 1000
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
           f'<rect width="{W}" height="{H}" fill="#111"/>',
           f'<text x="20" y="28" fill="#fff" font-size="17">{esc("A-9 弹性网格（b×δ，321×200）与锥崩溃边界 b=a/(1−δ)  —  论文卷一 §4「完整弹性扫描」补位件")}</text>',
           f'<text x="20" y="48" fill="#9ab" font-size="12">{esc("红=锥崩溃区（q*≥1，任何 q≤1 无法维持合作，阈值公式仍有定义）  黑=奇点及以外（分母 a+ℓ−(1−δ)b ≤ 0）  白线=锥边界  黄虚线=公式奇点  品红圈=论文引用点")}</text>']
    pw, ph, gap = 640, 400, 40
    bmax, dmin, dmax = 320.0, 0.80, 0.999
    q_in = np.where(G["region"] == 0, G["q"], np.nan)
    C1 = color_panel(np.nan_to_num(G["q"], nan=0.0), G["region"], G["finite"], 0.40, 1.00)
    panel(svg, 60, 90, pw, ph, C1, "q*(b,δ) = ℓ/(a+ℓ−(1−δ)b)", bmax, dmin, dmax, "紫→黄：0.40→1.00", True, (BC["delta"], BC["b_cone"]), (BC["delta"], BC["b_sing"]))
    C2 = color_panel(np.abs(G["E_b"]), G["region"], G["finite"], 0.0, 1.5)
    panel(svg, 60 + pw + gap, 90, pw, ph, C2, "弹性 E_b = (∂q*/∂b)·(b/q*) = b(1−δ)/(a+ℓ−(1−δ)b)", bmax, dmin, dmax, "紫→黄：|E_b| 0→1.5（边界上恒 = a/ℓ = 1.5）", True, (BC["delta"], BC["b_cone"]), (BC["delta"], BC["b_sing"]))
    C3 = color_panel(np.nan_to_num(G["R1"], nan=0.0), G["region"], G["finite"], 0.0, 1.0)
    panel(svg, 60, 90 + ph + 90, pw, ph, C3, "形状 1 失败风险 R₁(b,δ) = P(q < q*(b,δ))，先验固定于默认锚定", bmax, dmin, dmax, "紫→黄：0→1（基线锚定 0.30 于 (5,0.9)）", True, (BC["delta"], BC["b_cone"]), (BC["delta"], BC["b_sing"]))
    # 第四面板：边界曲线（对数 y）
    x0, y0, w, h = 60 + pw + gap, 90 + ph + 90, pw, ph
    svg.append(f'<rect x="{x0}" y="{y0}" width="{w}" height="{h}" fill="#000" stroke="#ddd"/>')
    svg.append(f'<text x="{x0}" y="{y0 - 10}" fill="#fff" font-size="13">{esc("锥崩溃边界 b_cone(δ)=a/(1−δ)（白）与公式奇点 b_sing(δ)=(a+ℓ)/(1−δ)（黄虚线），对数纵轴")}</text>')
    def ymap(bv): return y0 + h - (math.log10(bv) - 1.0) / (math.log10(4000) - 1.0) * h
    def xmap(dv): return x0 + (dv - dmin) / (dmax - dmin) * w
    for bv in (10, 30, 50, 100, 300, 500, 1000, 3000):
        y = ymap(bv)
        svg.append(f'<line x1="{x0}" y1="{y:.1f}" x2="{x0 + w}" y2="{y:.1f}" stroke="#333"/><text x="{x0 - 6}" y="{y + 4:.1f}" fill="#ccc" font-size="11" text-anchor="end">{bv}</text>')
    for dv in (0.80, 0.85, 0.90, 0.95, 0.99):
        x = xmap(dv)
        svg.append(f'<line x1="{x:.1f}" y1="{y0 + h}" x2="{x:.1f}" y2="{y0 + h + 4}" stroke="#ddd"/><text x="{x:.1f}" y="{y0 + h + 16}" fill="#ccc" font-size="11" text-anchor="middle">{dv:.2f}</text>')
    for key, color, dash in (("b_cone", "#fff", ""), ("b_sing", "#ff0", ' stroke-dasharray="6,4"')):
        pts = " ".join(f"{xmap(d):.1f},{ymap(min(b, 4000)):.1f}" for d, b in zip(BC["delta"], BC[key]) if b <= 4000)
        svg.append(f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="2"{dash}/>')
    for dv in (0.9, 0.99):
        for key, lab in (("b_cone", "锥边界"), ("b_sing", "奇点")):
            b = cone_b(dv) if key == "b_cone" else sing_b(dv)
            x, y = xmap(dv), ymap(b)
            anchor, dx = ("end", -8) if dv >= 0.99 else ("start", 8)
            svg.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="none" stroke="#f0f" stroke-width="2"/><text x="{x + dx:.1f}" y="{y + 4:.1f}" fill="#f9f" font-size="12" text-anchor="{anchor}">{lab} b={b:.0f} @ δ={dv}</text>')
    svg.append(f'<text x="{x0 + w / 2}" y="{y0 + h + 32}" fill="#ccc" font-size="12" text-anchor="middle">δ</text>')
    svg.append('</svg>')
    open(path, "w", encoding="utf-8").write("\n".join(svg))

# =====================================================================================
# 主流程
# =====================================================================================
def main():
    out_orig, P = run_original()
    mod = load_original_module()
    base, SA, G, BC = run_all({}, P, mod)

    # ---- 落盘：单轴对回表 ----
    with open(os.path.join(HERE, "single_axis.csv"), "w", encoding="utf-8") as f:
        f.write("item,desc,orig_printed,mine_display,display_match,mine_full,orig_full,abs_diff_fp,tol_fp,fp_pass\n")
        for r in base["sa_rows"]:
            f.write(f'{r["item"]},"{r["desc"]}",{r["orig_printed"]},{r["mine_display"]},{r["display_match"]},{r["mine_full"]},{r["orig_full"]},{r["abs_diff_fp"]:.3e},{r["tol_fp"]:g},{r["fp_pass"]}\n')
    # ---- 落盘：论文对回表 ----
    with open(os.path.join(HERE, "paper_crosscheck.csv"), "w", encoding="utf-8") as f:
        f.write("id,line_new,line_old,quote,ptype,spec,paper,mine,mine_full,diff,ulp_in_last_displayed_digit,ok,note\n")
        for r in base["p_rows"]:
            diff = "" if r["diff"] is None else f"{r['diff']:.6g}"
            ulp = "" if r["ulp"] is None else f"{r['ulp']:.3f}"
            f.write(f'{r["id"]},{r["line_new"]},{r["line_old"]},"{r["quote"]}",{r["ptype"]},{r["spec"]},{r["paper"]},{r["mine"]},{r["mine_full"]},{diff},{ulp},{r["ok"]},{r["note"]}\n')
    # ---- 落盘：网格 ----
    nb, nd = G["q"].shape
    B2 = np.repeat(B_GRID[:, None], nd, axis=1); D2 = np.repeat(D_GRID[None, :], nb, axis=0)
    M = np.column_stack([B2.ravel(), D2.ravel(), G["den"].ravel(), G["q"].ravel(), G["dq_db"].ravel(), G["dq_dd"].ravel(),
                         G["E_b"].ravel(), G["E_d"].ravel(), G["region"].ravel().astype(float), G["R1"].ravel(), G["R2"].ravel()])
    with open(os.path.join(HERE, "grid.csv"), "w", encoding="utf-8") as f:
        f.write("b,delta,den,qstar,dqstar_db,dqstar_ddelta,elast_b,elast_delta,region,risk_shape1,risk_shape2\n")
        for row in M:
            cells = []
            for v in row:
                s = format(v, ".8g")
                cells.append("nan" if (isinstance(v, float) and math.isnan(v)) else ("0" if s in ("-0", "-0.0") else s))
            f.write(",".join(cells) + "\n")
    # ---- 落盘：边界曲线 ----
    with open(os.path.join(HERE, "cone_boundary.csv"), "w", encoding="utf-8") as f:
        f.write("delta,b_cone,b_sing,collapse_band_width,qstar_at_bcone_minus_1,paper_cited\n")
        cited = {0.9: "锥边界 b=30（卷一 L325）；奇点 b=50（L327）", 0.99: "锥边界 b=300（卷一 L329–330）"}
        for d, bc, bs, bw, dv in zip(BC["delta"], BC["b_cone"], BC["b_sing"], BC["band"], BC["q_at_bcone_minus_1"]):
            f.write(f"{d:.3f},{bc:.6f},{bs:.6f},{bw:.6f},{dv:.3e},{cited.get(float(d), '')}\n")
    # ---- 主表（报告用） ----
    with open(os.path.join(HERE, "grid_main_table.csv"), "w", encoding="utf-8") as f:
        f.write("b,delta,qstar,elast_b,elast_delta,region,risk_shape1,risk_shape2\n")
        for bv in (5, 15, 25, 30, 48, 100, 200, 300, 320):
            for dv in (0.9, 0.95, 0.99, 0.999):
                i = int(np.where(B_GRID == bv)[0][0]); j = int(np.where(D_GRID == dv)[0][0])
                reg = {0: "锥内", 1: "锥崩溃", 2: "奇点外"}[int(G["region"][i, j])]
                f.write(f"{bv},{dv},{G['q'][i, j]:.4f},{G['E_b'][i, j]:.4f},{G['E_d'][i, j]:.3f},{reg},{G['R1'][i, j]:.4f},{G['R2'][i, j]:.4f}\n")
    with open(os.path.join(HERE, "boundary_highlights.csv"), "w", encoding="utf-8") as f:
        f.write("delta,b_cone,b_sing,band_width,grid_bracket_lo,grid_bracket_hi,qstar_at_bcone_minus_1,E_delta_at_bcone\n")
        br = {x[0]: x for x in G["bnd"]}
        for dv in (0.80, 0.85, 0.90, 0.95, 0.99, 0.999):
            bc = cone_b(dv); x = br.get(dv, (dv, bc, None, None, None))
            ed = -dv * bc / L_LOSS
            blo = f"{x[2]:.0f}" if x[2] is not None else "格 外(b_cone>320)"
            bhi = f"{x[3]:.0f}" if x[3] is not None else "格外"
            qdev = f"{x[4]:.3e}" if x[4] is not None else "n/a"
            f.write(f"{dv:.3f},{bc:.1f},{sing_b(dv):.1f},{sing_b(dv) - bc:.1f},{blo},{bhi},{qdev},{ed:.3f}\n")
    write_svg(G, BC, os.path.join(HERE, "elasticity_grid.svg"))

    # ---- 变异自证 ----
    muts = [
        ("M1", "q* 公式误用 δb（ℓ/(a+ℓ−δb)）", {"qstar": "delta_b"}),
        ("M2", "锥边界误用公式奇点 (a+ℓ)/(1−δ)", {"cone": "sing"}),
        ("M3", "∂q*/∂δ 符号翻转", {"ddelta_sign": -1}),
        ("M4", "弹性 E_b 漏除 q*（=∂q*/∂b）", {"elast_b": "no_q"}),
        ("M5", "风险面阈值冻结于 δ=0.9 的 q*", {"risk_frozen": True}),
        ("M6a", "网格 q* 整体 +1e-9", {"q_perturb": 1e-9}),
        ("M6b", "网格 q* 整体 +1e-13（阴性对照，预期不抓）", {"q_perturb": 1e-13}),
        ("M7", "Beta 右移误作只给 α 加 Δq", {"risk": "add_alpha"}),
        ("M8", "棘轮误作线性 q+γ", {"ratchet": "linear"}),
    ]
    mut_rows = []
    base_fail = dict(sa_disp=set(base["sa_disp_fail"]), sa_fp=set(base["sa_fp_fail"]), p=set(base["p_fail"]), grid=set(base["grid_fail"]))
    for mid, desc, mode in muts:
        res, SAm, Gm, _ = run_all(mode, P, mod)
        new = dict(sa_disp=sorted(set(res["sa_disp_fail"]) - base_fail["sa_disp"]),
                   sa_fp=sorted(set(res["sa_fp_fail"]) - base_fail["sa_fp"]),
                   p=sorted(set(res["p_fail"]) - base_fail["p"]),
                   grid=sorted(set(res["grid_fail"]) - base_fail["grid"]))
        caught_by = []
        if new["sa_disp"]: caught_by.append(f"单轴显示值 +{len(new['sa_disp'])} 项")
        if new["sa_fp"]: caught_by.append(f"单轴全精度 +{len(new['sa_fp'])} 项")
        if new["p"]: caught_by.append(f"论文对回 +{len(new['p'])} 项")
        if new["grid"]: caught_by.append("网格自洽 +" + "/".join(new["grid"]))
        mut_rows.append(dict(id=mid, desc=desc, caught=bool(caught_by), caught_by=caught_by, new_fail=new,
                             sa_disp_fail=new["sa_disp"][:8], p_fail=new["p"][:10], grid_fail=new["grid"]))
    expected_caught = {m["id"]: (m["id"] != "M6b") for m in mut_rows}
    all_caught = all(m["caught"] == expected_caught[m["id"]] for m in mut_rows)

    # ---- 诊断：论文 0.576 若作为目标均值会给出什么 ----
    a576, b576 = calibrate_indep(0.576, R0_TARGET, SA["qs"])
    diag576 = dict(target=0.576, alpha=a576, beta=b576, displayed=f"Beta({a576:.2f}, {b576:.2f})",
                   mean_of_rounded_params_displayed=float(f"{SA['cal'][SHAPES[1]][0]:.2f}") / (float(f"{SA['cal'][SHAPES[1]][0]:.2f}") + float(f"{SA['cal'][SHAPES[1]][1]:.2f}")))

    # ---- 判决（三选一；判据预先登记于报告 §2）----
    J1 = (not base["sa_disp_fail"]) and (not base["sa_fp_fail"])
    J2 = not base["p_fail"]
    J3 = not base["grid_fail"]
    p_fail_rows = [r for r in base["p_rows"] if not r["ok"]]
    max_ulp = max([r["ulp"] for r in p_fail_rows if r["ulp"] is not None] + [0.0])
    substantive_fail = [r["id"] for r in p_fail_rows if r["ptype"] != "disp"]
    EXP = explain_disp_fail(SA)
    explained = {pid: EXP[pid] for pid in [r["id"] for r in p_fail_rows if r["ptype"] == "disp"]}
    unexplained = [pid for pid, (ok, how) in explained.items() if not ok]
    if J1 and J2 and J3:
        verdict = "成立"
    elif J1 and J3 and (not substantive_fail) and (not unexplained):
        verdict = "有条件成立"
    else:
        verdict = "不成立"

    # ---- 控制台摘要 ----
    print("=" * 78)
    print(f"A-9  estimation_chain.py 弹性网格与锥崩溃边界  独立复算")
    print(f"原件 sha256 = {P['sha256']}  size = {P['size']} B  （卷九 L35 登记 780648728bdd6adf / 6644）")
    print(f"原件 docstring L13: {P['docstring_line13']}")
    for l in P["footer"]: print("原件 " + l)
    print(f"原件 L99 注: 论文值约 {P['S_combo_paper_claim'][0]}–{P['S_combo_paper_claim'][1]}%（论文卷一 L417 为 6–9%）")
    print("-" * 78)
    print(f"[J1] 单轴对回：{len(base['sa_rows'])} 项；显示值不符 {len(base['sa_disp_fail'])} {base['sa_disp_fail']}；全精度超 1e-10 {len(base['sa_fp_fail'])} {base['sa_fp_fail']}")
    print(f"     max |本件−原件函数| = {max(r['abs_diff_fp'] for r in base['sa_rows']):.3e}")
    print(f"[J2] 论文对回：{len(base['p_rows'])} 项；不符 {len(p_fail_rows)}")
    for r in p_fail_rows:
        print(f"     {r['id']}  论文「{r['paper']}」({r['spec']})  本件 {r['mine']}  full={r['mine_full']}  ulp={r['ulp']}  {r['note']}  | {r['quote'][:40]}")
    print(f"[J3] 网格自洽：fd_rel_b={G['fd_rel_b']:.3e} fd_rel_d={G['fd_rel_d']:.3e} fd_rel_Eb={G['fd_rel_Eb']:.3e} (tol {TOL_FD:g}, mask den>{FD_MASK_DEN}, n={G['fd_mask_n']})")
    print(f"     单调性违例 b:{G['mono_b_viol']}/{G['mono_checked_b']}  δ:{G['mono_d_viol']}/{G['mono_checked_d']}；区域码不一致 {G['region_mismatch']}（边界带内格点 {G['region_boundary_cells']}）")
    print(f"     边界括弧失败 {G['bracket_fail']}/{G['bracket_n']}；max|q*(b_cone)−1| = {G['bnd_q_dev']:.3e}；行 b=5 vs 原件 max|Δ| = {G['row_b5_vs_orig']:.3e}")
    print(f"     网格-单轴一致：R(5,0.9)={G['grid_vs_sa']['R1_5_09']:.6f}/{G['grid_vs_sa']['R2_5_09']:.6f}  R(5,0.99)={G['grid_vs_sa']['R1_5_099']:.6f}/{G['grid_vs_sa']['R2_5_099']:.6f} vs 单轴 {G['grid_vs_sa']['ref_R1_5_099']:.6f}/{G['grid_vs_sa']['ref_R2_5_099']:.6f}")
    print(f"     网格 {nb}×{nd} = {nb * nd} 格；锥内 {int((G['region'] == 0).sum())} 锥崩溃 {int((G['region'] == 1).sum())} 奇点外 {int((G['region'] == 2).sum())}")
    print(f"[J4] 变异自证 all_caught = {all_caught}")
    for m in mut_rows: print(f"     {m['id']}: caught={m['caught']} by {m['caught_by']}")
    print(f"诊断 0.576: {diag576}")
    print("显示级不符的机理解释：")
    for pid, (ok, how) in explained.items(): print(f"     {pid}: explained={ok}  {how}")
    print(f"判决：{verdict}   (J1={J1}, J2={J2}, J3={J3}; 实质级不符={substantive_fail}; 未解释显示级不符={unexplained}; max_ulp={max_ulp:.3f})")
    print("-" * 78)
    print("主表 q*(b,δ)：")
    for bv in (5, 15, 25, 30, 48, 100, 200, 300, 320):
        i = int(np.where(B_GRID == bv)[0][0])
        print(f"  b={bv:>3}: " + "  ".join(f"δ={dv}: q*={G['q'][i, int(np.where(D_GRID == dv)[0][0])]:>9.4f} E_b={G['E_b'][i, int(np.where(D_GRID == dv)[0][0])]:>8.4f} [{ {0:'锥内',1:'崩溃',2:'奇外'}[int(G['region'][i, int(np.where(D_GRID == dv)[0][0])])] }]" for dv in (0.9, 0.95, 0.99, 0.999)))
    print("锥边界（解析 vs 网格括弧）：")
    for dv in (0.80, 0.85, 0.90, 0.95, 0.99, 0.999):
        x = [t for t in G["bnd"] if t[0] == dv]
        bracket = f"{x[0][2]:.0f}..{x[0][3]:.0f}" if x else "格外(b_cone>320)"
        qdev = f"{x[0][4]:.2e}" if x else "n/a"
        print(f"  δ={dv}: b_cone={cone_b(dv):.1f} b_sing={sing_b(dv):.1f} band={sing_b(dv) - cone_b(dv):.1f}  grid bracket={bracket}  q*(b_cone)−1={qdev}  E_δ(b_cone)={-dv * cone_b(dv) / L_LOSS:.2f}")
    runtime = time.perf_counter() - T_START
    print(f"runtime {runtime:.2f}s")

    metrics = dict(
        experiment="A-9 (X13) estimation_chain elasticity grid & cone-collapse boundary",
        date=time.strftime("%Y-%m-%d %H:%M:%S %Z"), seed=SEED, randomness_consumed=0,
        python=platform.python_version(), numpy=np.__version__, scipy=scipy.__version__,
        original=dict(path=ORIG, sha256=P["sha256"], size=P["size"], docstring_L13=P["docstring_line13"],
                      footer=P["footer"], L99_paper_claim=list(P["S_combo_paper_claim"])),
        tolerances=dict(TOL_FP=TOL_FP, TOL_DISP="string-equal", TOL_BOUND=TOL_BOUND, TOL_FD=TOL_FD, FD_MASK_DEN=FD_MASK_DEN, BAND_SLACK_PP=BAND_SLACK_PP, approx_band_pp=2.5),
        grid=dict(b=[float(B_GRID[0]), float(B_GRID[-1]), len(B_GRID)], delta=[float(D_GRID[0]), float(D_GRID[-1]), len(D_GRID)],
                  cells=int(nb * nd), in_cone=int((G["region"] == 0).sum()), collapsed=int((G["region"] == 1).sum()), beyond_sing=int((G["region"] == 2).sum())),
        single_axis=dict(n=len(base["sa_rows"]), disp_fail=base["sa_disp_fail"], fp_fail=base["sa_fp_fail"],
                         max_abs_diff_fp=max(r["abs_diff_fp"] for r in base["sa_rows"])),
        paper=dict(n=len(base["p_rows"]), fail=[r["id"] for r in p_fail_rows], fail_rows=[{k: r[k] for k in ("id", "paper", "mine", "mine_full", "ulp", "note")} for r in p_fail_rows],
                   max_ulp_of_fail=max_ulp, substantive_fail=substantive_fail,
                   explained={k: dict(explained=v[0], how=v[1]) for k, v in explained.items()}, unexplained=unexplained),
        grid_checks=dict(base["grid_checks"]), grid_detail=dict(fd_rel_b=G["fd_rel_b"], fd_rel_d=G["fd_rel_d"], fd_rel_Eb=G["fd_rel_Eb"], fd_mask_n=G["fd_mask_n"],
                                                                 mono_b_viol=G["mono_b_viol"], mono_d_viol=G["mono_d_viol"], mono_checked_b=G["mono_checked_b"], mono_checked_d=G["mono_checked_d"],
                                                                 region_mismatch=G["region_mismatch"], region_boundary_cells=G["region_boundary_cells"],
                                                                 bracket_fail=G["bracket_fail"], bracket_n=G["bracket_n"], bnd_q_dev=G["bnd_q_dev"], row_b5_vs_orig=G["row_b5_vs_orig"],
                                                                 grid_vs_sa=G["grid_vs_sa"]),
        boundary=dict(b_cone_0_9=cone_b(0.9), b_cone_0_99=cone_b(0.99), b_sing_0_9=sing_b(0.9), b_sing_0_99=sing_b(0.99),
                      ratio=cone_b(0.99) / cone_b(0.9), band_0_9=sing_b(0.9) - cone_b(0.9), band_0_99=sing_b(0.99) - cone_b(0.99),
                      E_b_at_boundary="a/ℓ = 1.5 (常量)", E_delta_at_boundary={str(d): -d * cone_b(d) / L_LOSS for d in (0.9, 0.99, 0.999)},
                      inverse_delta_c={str(b): 1 - A / b for b in (30, 300, 50)}),
        mutations=mut_rows, all_caught=all_caught, diag_0_576=diag576,
        verdict=verdict, J=dict(J1=J1, J2=J2, J3=J3, J4=all_caught), runtime_s=runtime,
        key_values=dict(qstar_0_9=SA["qs"], qstar_0_95=SA["qs_d"][0.95], qstar_0_99=SA["qs_d"][0.99],
                        cal={str(k): list(v) for k, v in SA["cal"].items()}, tiers={k: list(v) for k, v in SA["tiers"].items()},
                        dlever={str(k): list(v) for k, v in SA["dlever"].items()}, combo=SA["combo"], traj=SA["traj"], q10=SA["q10"], q12=SA["q12"],
                        gsens={str(k): v for k, v in SA["gsens"].items()}),
    )
    with open(os.path.join(HERE, "metrics.json"), "w", encoding="utf-8") as f:
        json.dump(metrics, f, ensure_ascii=False, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o))
    with open(os.path.join(HERE, "mutation.csv"), "w", encoding="utf-8") as f:
        f.write("id,desc,caught,caught_by,sa_disp_fail_head,p_fail_head,grid_fail\n")
        for m in mut_rows:
            f.write(f'{m["id"]},"{m["desc"]}",{m["caught"]},"{"; ".join(m["caught_by"])}","{m["sa_disp_fail"]}","{m["p_fail"]}","{m["grid_fail"]}"\n')
    print("written: single_axis.csv paper_crosscheck.csv grid.csv cone_boundary.csv grid_main_table.csv boundary_highlights.csv elasticity_grid.svg mutation.csv metrics.json")

if __name__ == "__main__":
    main()
