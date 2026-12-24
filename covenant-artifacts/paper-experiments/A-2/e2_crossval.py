#!/usr/bin/env python3
"""A-2 (X38): E2 20,000 组随机参数交叉验证——独立复现（补齐论文声称已备、盘上缺失的附属工件）

论文声称（卷四 L1074；卷五 L293/L635 同句）：
  「E2 经 20,000 组随机参数数值交叉验证（区域 (i)+(ii) 内 5,405 组零不一致，作者重跑；
    脚本、参数清单与随机种子已备为附属工件，随下一版公开仓库发布，独立复现邀请开放）」
盘上事实：全盘无对应脚本/参数清单/种子文件（inventory §1.3）。本脚本即为该附属工件的独立复现。

验证对象（论文既定）：
  阶段支付 (2.1)  u_i = μG(α γ_i + βφ (γ_i+Σ_{j≠i}γ_j)/N) − κ γ_i
  私人边际 (2.2)  M^priv = μG(α+βφ/N)
  定理 7（卷四；卷五 定理 3；E-3）重复博弈桥：区域 (i) μG(α+βφ)>κ、(ii) κ>μG(α+βφ/N) 内
     冷酷触发支撑合作 ⇔ δ ≥ δ*(N)  (E2)  = [κ−μG(α+βφ/N)] / [μGβφ(N−1)/N]
                                 = [κ−μG(α+βφ/N)] / [μG(α+βφ)−μG(α+βφ/N)]
  定理 5（卷五；卷四 定理 6；T5）欠供给：c'(γ*)=μG(α+βφ/N) < μG(α+βφ)=c'(γ**) ⇒ γ*<γ** (N≥2, βφ>0)
  定理 6（卷五；M5）支付式：M^own = μGα Σ_{s≥1}(δτ)^s = μGα δτ/(1−δτ)
  附带：定理 2（卷五；卷四 定理 5）匿名退化 N̄=μGβφ/κ；α=0 闭式 (Nκ−μGβφ)/(μGβφ(N−1)) 与 N→∞ 极限

自加（论文未给，须登记）：
  - 采样域：N∈{2,…,50} 等概率整数；μG,α,β,φ_shape,κ ~ i.i.d. U(0,2)（取自实验清单 A-2 设计卡；论文未给作者域）
  - 种子 20261221；numpy default_rng(PCG64)；抽样顺序 muG,alpha,beta,phi,kappa,N（各一整列）
  - 凸成本例 c(γ)=κγ+10γ²（c'=κ+20γ；曲率自加，保证 T5 内点解）；γ̄=1 与 γ̄~U(0,1] 两种（定理称「任意 γ̄∈(0,1]」）
  - 容差 1e-12（任务给定，绝对误差）；另设 Fraction 精确有理层（零容差）
"""
import csv, hashlib, json, os, platform, sys, time
from fractions import Fraction
import numpy as np

TOL = 1e-12
N_SAMPLES = 20000
SEED = 20261221
SEED_GBAR = 20261222   # γ̄ 随机流（与主参数流分离）
SEED_T2 = 20261223     # T2 α=0 补充流
N_T2 = 5000
BISECT_IT = 100
FIN_T = 5000           # 有限期截断期数

HERE = os.path.dirname(os.path.abspath(__file__))


# ---------------- 论文式（逐字实现，不化简） ----------------
def stage_payoff(muG, alpha, beta, phi, kappa, gamma_i, P):
    """(2.1)：P = (1/N)Σ_j γ_j"""
    return muG * (alpha * gamma_i + beta * phi * P) - kappa * gamma_i


def profile_payoffs(muG, alpha, beta, phi, kappa, N, gbar):
    """证明步骤 1 支付表——直接由 (2.1) 对剖面求值（不走简化式）"""
    P_C = gbar                                  # 全员 γ̄
    P_D = (N - 1) * gbar / N                    # 偏离者 0，其余 γ̄
    P_P = 0.0                                   # 全体 0
    uC = stage_payoff(muG, alpha, beta, phi, kappa, gbar, P_C)
    uD = stage_payoff(muG, alpha, beta, phi, kappa, 0.0, P_D)
    uP = stage_payoff(muG, alpha, beta, phi, kappa, 0.0, P_P)
    return uC, uD, uP


def delta_star_E2(muG, alpha, beta, phi, kappa, N):
    """(E2) 第一等式，逐字"""
    return (kappa - muG * (alpha + beta * phi / N)) / (muG * beta * phi * (N - 1) / N)


def delta_star_E2_2nd(muG, alpha, beta, phi, kappa, N):
    """(E2) 第二等式，逐字"""
    return (kappa - muG * (alpha + beta * phi / N)) / (muG * (alpha + beta * phi) - muG * (alpha + beta * phi / N))


def delta_direct(uC, uD, uP):
    """一次偏离原则：冷酷触发可维持 ⇔ d ≤ δ/(1−δ)·S，d=uD−uC，S=uC−uP；解线性不等式 δ ≥ d/(d+S)"""
    d, S = uD - uC, uC - uP
    return d / (d + S), d, S


def delta_bisect(uC, uD, uP):
    """纯数值：对 g(δ)=δS−(1−δ)d 在 [0,1) 二分求根（不做任何代数求解）"""
    d, S = uD - uC, uC - uP
    lo, hi = 0.0, 1.0
    for _ in range(BISECT_IT):
        mid = 0.5 * (lo + hi)
        if mid == lo or mid == hi:
            break
        if mid * S - (1.0 - mid) * d < 0:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def in_region(muG, alpha, beta, phi, kappa, N):
    hi = muG * (alpha + beta * phi)        # (i) > κ
    lo = muG * (alpha + beta * phi / N)    # (ii) < κ
    return (hi > kappa) & (kappa > lo), hi, lo


# ---------------- 变异体（应被抓） ----------------
def mut_E2_missing_Nminus1(muG, alpha, beta, phi, kappa, N):
    return (kappa - muG * (alpha + beta * phi / N)) / (muG * beta * phi)


def mut_uD_wrong_share(muG, alpha, beta, phi, kappa, N, gbar=1.0):
    uD = stage_payoff(muG, alpha, beta, phi, kappa, 0.0, N * gbar / N)   # 偏离者保留 N/N 而非 (N−1)/N
    uC = stage_payoff(muG, alpha, beta, phi, kappa, gbar, gbar)
    d, S = uD - uC, uC
    return d / (d + S)


def mut_alphaZero_closed_form_on_alpha_ne0(muG, alpha, beta, phi, kappa, N):
    return (N * kappa - muG * beta * phi) / (muG * beta * phi * (N - 1))


def mut_gamma_starstar_diluted(muG, alpha, beta, phi, kappa, N):
    """T5 变异：社会最优误用稀释边际 μG(α+βφ/N)"""
    marg = muG * (alpha + beta * phi / N)
    return np.maximum(0.0, marg - kappa)


# ---------------- 精确有理层 ----------------
def frac_check(muG, alpha, beta, phi, kappa, N, gbar_num=1, gbar_den=1):
    """全部量以 Fraction 精确计算（float 输入按其二进制值精确转换），返回 (δ_E2, δ_E2_2nd, δ_direct, d, S, d_paper, S_paper)"""
    conv = lambda x: x if isinstance(x, Fraction) else Fraction(float(x))
    muG, alpha, beta, phi, kappa = (conv(x) for x in (muG, alpha, beta, phi, kappa))
    N = Fraction(int(N)); gbar = Fraction(gbar_num, gbar_den)
    def u(gi, P):
        return muG * (alpha * gi + beta * phi * P) - kappa * gi
    uC, uD, uP = u(gbar, gbar), u(Fraction(0), (N - 1) * gbar / N), u(Fraction(0), Fraction(0))
    d, S = uD - uC, uC - uP
    dE2 = (kappa - muG * (alpha + beta * phi / N)) / (muG * beta * phi * (N - 1) / N)
    dE2b = (kappa - muG * (alpha + beta * phi / N)) / (muG * (alpha + beta * phi) - muG * (alpha + beta * phi / N))
    ddir = d / (d + S)
    d_paper = gbar * (kappa - muG * (alpha + beta * phi / N))   # 证明步骤 2
    S_paper = gbar * (muG * (alpha + beta * phi) - kappa)       # 证明步骤 3
    return dE2, dE2b, ddir, d, S, d_paper, S_paper


# ---------------- 主流程 ----------------
def main():
    t0 = time.perf_counter()
    rng = np.random.default_rng(SEED)
    P = {}
    for k in ("muG", "alpha", "beta", "phi", "kappa"):
        P[k] = rng.uniform(0.0, 2.0, N_SAMPLES)
    P["N"] = rng.integers(2, 51, N_SAMPLES)
    muG, alpha, beta, phi, kappa, N = P["muG"], P["alpha"], P["beta"], P["phi"], P["kappa"], P["N"].astype(float)
    Ni = P["N"].astype(int)

    reg, Rhi, Rlo = in_region(muG, alpha, beta, phi, kappa, N)
    idx = np.nonzero(reg)[0]
    n_in = len(idx)

    # —— C0 区域内 δ*∈(0,1)
    dE2 = delta_star_E2(muG, alpha, beta, phi, kappa, N)
    dE2b = delta_star_E2_2nd(muG, alpha, beta, phi, kappa, N)

    # —— γ̄=1 支付表（由 (2.1) 直接求剖面）
    uC, uD, uP = profile_payoffs(muG, alpha, beta, phi, kappa, N, 1.0)
    ddir, d, S = delta_direct(uC, uD, uP)
    dbis = np.array([delta_bisect(uC[i], uD[i], uP[i]) for i in idx])
    # —— γ̄ 随机
    rng_g = np.random.default_rng(SEED_GBAR)
    gbar = rng_g.uniform(0.0, 1.0, N_SAMPLES)
    gbar[gbar == 0] = 1.0  # 测度零事件保险；γ̄∈(0,1]
    uCg, uDg, uPg = profile_payoffs(muG, alpha, beta, phi, kappa, N, gbar)
    ddir_g, dg, Sg = delta_direct(uCg, uDg, uPg)

    err = {
        "C1_E2_1st_vs_2nd": np.abs(dE2 - dE2b),
        "C2_direct_vs_E2": np.abs(ddir - dE2),
        "C2b_bisect_vs_E2": np.full(N_SAMPLES, np.nan),
        "C2c_direct_gbar_vs_E2": np.abs(ddir_g - dE2),
        "C6a_gain_identity": np.abs(d - (kappa - muG * (alpha + beta * phi / N))),
        "C6b_surplus_identity": np.abs(S - (muG * (alpha + beta * phi) - kappa)),
        "C6c_uP_zero": np.abs(uP),
        "C0_range": np.maximum(0.0, np.maximum(-dE2, dE2 - 1.0)),
    }
    err["C2b_bisect_vs_E2"][idx] = np.abs(dbis - dE2[idx])

    # —— C3 一次偏离检验：δ_hi=(δ*+1)/2 维持；δ_lo=δ*/2 偏离有利（无限期闭式）
    d_hi = 0.5 * (dE2 + 1.0); d_lo = 0.5 * dE2
    Vc_hi, Vd_hi = uC / (1 - d_hi), uD
    Vc_lo, Vd_lo = uC / (1 - d_lo), uD
    C3_hi_ok = (Vd_hi - Vc_hi) <= TOL          # 维持：偏离不严格有利
    C3_lo_ok = (Vd_lo - Vc_lo) > TOL           # 不维持：偏离严格有利（裕度>容差）
    C3_margin = {"min_Vc_minus_Vd_at_hi": float(np.min(Vc_hi[idx] - Vd_hi[idx])), "min_Vd_minus_Vc_at_lo": float(np.min(Vd_lo[idx] - Vc_lo[idx]))}
    # —— C3c 有限期截断（子样）：|Σ_{t<T}δ^t u_C − u_C/(1−δ)| ≤ 解析尾界 |u_C|δ^T/(1−δ) + 浮点求和噪声；T 取使尾界≈1e-8·|u_C| 的期数（δ^T 不得下溢）
    sub = idx[::20]
    fin_ok, fin_ratio = 0, []
    for i in sub:
        for dd in (d_hi[i], d_lo[i]):
            T_eff = int(min(FIN_T, max(1, np.ceil(np.log(1e-8) / np.log(dd)))))
            VT = float(np.sum(np.power(dd, np.arange(T_eff, dtype=float))) * uC[i])
            tail = abs(uC[i]) * dd ** T_eff / (1 - dd)
            e = abs(VT - uC[i] / (1 - dd))
            noise = 1e-13 * abs(uC[i] / (1 - dd))
            fin_ratio.append(e / tail if tail > 0 else np.inf)
            fin_ok += int(e <= tail + noise)
    fin_ratio = float(np.max(fin_ratio))

    # —— C4 惩罚路径阶段纳什（SPE 步骤 5）：u_i(γ,0)≤u_i(0,0)=0 ∀γ∈(0,1]
    C4_ok = np.ones(N_SAMPLES, bool)
    for g in (0.25, 0.5, 0.75, 1.0):
        C4_ok &= stage_payoff(muG, alpha, beta, phi, kappa, g, 0.0) <= TOL

    # —— C7 α=0 闭式与 N→∞ 极限（精确有理，确定性样本流）
    rng_a0 = np.random.default_rng(SEED_T2 + 1)
    a0 = {"n": 0, "closed_ok": 0, "limit_gap_ok": 0, "limit_ok": 0}
    for _ in range(1000):
        m, b, f, k = (Fraction(float(x)) for x in rng_a0.uniform(0.0, 2.0, 4))
        n = int(rng_a0.integers(2, 51))
        if not (m * b * f > k and k > m * b * f / n):
            continue
        dE2f, _, _, _, _, _, _ = frac_check(m, 0, b, f, k, n)
        closed = (n * k - m * b * f) / (m * b * f * (n - 1))
        a0["n"] += 1
        a0["closed_ok"] += int(dE2f == closed)
        gap = k / (m * b * f) - dE2f
        gap_pred = (m * b * f - k) / (m * b * f * (n - 1))
        a0["limit_gap_ok"] += int(gap == gap_pred and gap > 0)
        # 极限：|δ*(N')−κ/(μGβφ)| = (μGβφ−κ)/(μGβφ(N'−1)) → 0 且单调降
        gaps = [float(k / (m * b * f) - (nn * k - m * b * f) / (m * b * f * (nn - 1))) for nn in (n, 10 * n, 100 * n, 1000 * n)]
        a0["limit_ok"] += int(all(gaps[i] > gaps[i + 1] for i in range(3)) and gaps[-1] < 1e-3 / max(1, n))

    # —— T5 欠供给（凸成本例 c=κγ+10γ²，c'=κ+20γ，曲率自加：保证解在 (0,1) 内使得「内点解」与论文陈述同口径）
    #     私人：c'(γ*)=μG(α+βφ/N)（对手策略不进入 BR，因 P 对 γ_j 线性）；社会对称：c'(γ**)=μG(α+βφ)
    from scipy.optimize import minimize_scalar
    CURV = 20.0
    marg_N = muG * (alpha + beta * phi / N)
    marg_1 = muG * (alpha + beta * phi)
    T5_margStrict_err = np.abs((marg_1 - marg_N) - muG * beta * phi * (N - 1) / N)
    gam_star = np.maximum(0.0, (marg_N - kappa) / CURV)
    gam_ss = np.maximum(0.0, (marg_1 - kappa) / CURV)
    T5_num_err, T5_num_err_obj = [], []
    for i in idx[::10]:
        fpriv = lambda g, i=i: -(muG[i] * (alpha[i] * g + beta[i] * phi[i] * (g + 0.3 * (N[i] - 1)) / N[i]) - kappa[i] * g - 0.5 * CURV * g * g)
        fsoc = lambda g, i=i: -(muG[i] * (alpha[i] * g + beta[i] * phi[i] * g) - kappa[i] * g - 0.5 * CURV * g * g)
        r1 = minimize_scalar(fpriv, bounds=(0.0, 1.0), method="bounded", options={"xatol": 1e-12})
        r2 = minimize_scalar(fsoc, bounds=(0.0, 1.0), method="bounded", options={"xatol": 1e-12})
        T5_num_err.append(max(abs(r1.x - gam_star[i]), abs(r2.x - gam_ss[i])))
        # 目标函数值层面的差（二阶小量）：闭式解的目标值须 ≥ 数值解（差 ≤ 优化器容差）
        T5_num_err_obj.append(max(-fpriv(gam_star[i]) - (-r1.fun), -fsoc(gam_ss[i]) - (-r2.fun)))
    T5_num_err = float(np.max(T5_num_err)); T5_num_err_obj = float(np.max(T5_num_err_obj))
    T5_strict_ok = bool(np.all(gam_star[idx] < gam_ss[idx]))
    # 区域 (ii) κ>μG(α+βφ/N) 蕴含区域内私人均衡恰为角点 γ*=0（与「阶段免费搭车」同义），γ** 为内点
    T5_inregion_corner_ok = bool(np.all(gam_star[idx] == 0.0) and np.all((gam_ss[idx] > 0) & (gam_ss[idx] < 1)))
    # 全样本集上（条件 (i) 成立且 βφ>0、N≥2）：严格欠供给 γ*<γ**，含 γ*>0 内点情形；数值极大化在 T5_B 子样上复核
    T5B = np.nonzero((Rhi > kappa) & (beta * phi > 0) & (N >= 2))[0]
    T5B_strict_ok = bool(np.all(gam_star[T5B] < gam_ss[T5B]))
    T5B_interior_n = int(np.sum((gam_star[T5B] > 0) & (gam_ss[T5B] < 1)))
    T5B_num_err = []
    for i in T5B[::10]:
        fpriv = lambda g, i=i: -(muG[i] * (alpha[i] * g + beta[i] * phi[i] * (g + 0.3 * (N[i] - 1)) / N[i]) - kappa[i] * g - 0.5 * CURV * g * g)
        fsoc = lambda g, i=i: -(muG[i] * (alpha[i] * g + beta[i] * phi[i] * g) - kappa[i] * g - 0.5 * CURV * g * g)
        r1 = minimize_scalar(fpriv, bounds=(0.0, 1.0), method="bounded", options={"xatol": 1e-12})
        r2 = minimize_scalar(fsoc, bounds=(0.0, 1.0), method="bounded", options={"xatol": 1e-12})
        T5B_num_err.append(max(abs(r1.x - gam_star[i]), abs(r2.x - gam_ss[i])))
    T5B_num_err = float(np.max(T5B_num_err))
    T5_N1_equal_err = float(np.max(np.abs(np.maximum(0.0, (muG * (alpha + beta * phi / 1.0) - kappa) / CURV) - gam_ss)))

    # —— T2 匿名退化（α=0 补充流）：N̄=μGβφ/κ；N>N̄ ⇒ γ=0 唯一最优响应；N<N̄ ⇒ γ=1 最优（线性成本，γ∈[0,1]）
    rng_t2 = np.random.default_rng(SEED_T2)
    tm, tb, tf, tk = (rng_t2.uniform(0.0, 2.0, N_T2) for _ in range(4))
    tn = rng_t2.integers(2, 51, N_T2).astype(float)
    Nbar = tm * tb * tf / tk
    grid = np.linspace(0.0, 1.0, 10001)
    T2_ok, T2_n = 0, 0
    T2_branch = np.where(tn > Nbar, 1, np.where(tn < Nbar, -1, 0))
    for i in range(N_T2):
        if T2_branch[i] == 0:
            continue
        u = tm[i] * (0.0 + tb[i] * tf[i] * (grid + 0.37 * (tn[i] - 1)) / tn[i]) - tk[i] * grid
        am = float(grid[int(np.argmax(u))])
        T2_n += 1
        T2_ok += int((T2_branch[i] == 1 and am == 0.0 and np.all(u[1:] < u[0] - 1e-15)) or
                     (T2_branch[i] == -1 and am == 1.0))

    # —— M5 几何级数（支付式）：Σ_{s=1..T} x^s = x(1−x^T)/(1−x)，余项 x^{T+1}/(1−x)
    #     (a) 精确有理层：x=p/q，T=200：部分和 == x(1−x^T)/(1−x) 精确，且 闭式−部分和 == x^{T+1}/(1−x) 精确
    #     (b) 浮点层：T 取使尾项≈1e-12（可分辨，不下溢），误差 ≤ 尾界 + 4·eps·log2(T)·S
    M5 = {"exact": [], "float": []}
    for pq in ((1, 10), (1, 2), (9, 10), (99, 100), (999, 1000), (9999, 10000)):
        x = Fraction(pq[0], pq[1]); T = 200
        ps = sum((x ** s for s in range(1, T + 1)), Fraction(0))
        cf_inf = x / (1 - x)                       # 论文闭式（无穷级数）
        cf_T = x * (1 - x ** T) / (1 - x)          # 截断闭式
        res = x ** (T + 1) / (1 - x)               # 余项
        M5["exact"].append({"x": f"{pq[0]}/{pq[1]}", "T": T, "partial_eq_truncated_closed": ps == cf_T,
                            "inf_closed_minus_partial_eq_tail": cf_inf - ps == res})
    for xf in (0.1, 0.5, 0.9, 0.99, 0.999):
        T = int(np.ceil(np.log(1e-12) / np.log(xf)))
        ps = float(np.sum(np.power(xf, np.arange(1, T + 1, dtype=float))))
        cf = xf / (1 - xf); tail = xf ** (T + 1) / (1 - xf)
        bound = tail + 4 * np.finfo(float).eps * np.log2(T) * cf
        M5["float"].append({"x": xf, "T": T, "abs_err": abs(ps - cf), "tail_bound": tail, "noise_bound_total": bound, "within_bound": bool(abs(ps - cf) <= bound)})
    M5["all_exact_ok"] = all(c["partial_eq_truncated_closed"] and c["inf_closed_minus_partial_eq_tail"] for c in M5["exact"])
    M5["all_float_ok"] = all(c["within_bound"] for c in M5["float"])
    M5["tau0_zero"] = (0.0 / (1 - 0.0) == 0.0)

    # —— 精确有理层（全部区域内样本，零容差；γ̄ 取随机有理数 7/13 以示任意性）
    frac = {"n": 0, "E2_eq_2nd": 0, "direct_eq_E2": 0, "gain_eq": 0, "surplus_eq": 0, "in_0_1": 0}
    for i in idx:
        dE2f, dE2bf, ddirf, df, Sf, dpf, Spf = frac_check(muG[i], alpha[i], beta[i], phi[i], kappa[i], Ni[i], 7, 13)
        frac["n"] += 1
        frac["E2_eq_2nd"] += int(dE2f == dE2bf)
        frac["direct_eq_E2"] += int(ddirf == dE2f)
        frac["gain_eq"] += int(df == dpf)
        frac["surplus_eq"] += int(Sf == Spf)
        frac["in_0_1"] += int(0 < dE2f < 1)

    # —— 论文数值例（卷四 L1074）：用十进制字符串转 Fraction 以得精确值
    ex = {"N": 8, "muG": 1, "alpha": 0, "beta": 1, "phi": "1/2", "kappa": "3/10"}
    ex_num = Fraction(3, 10) - 1 * (0 + Fraction(1, 2) / 8); ex_den = Fraction(1, 2) * Fraction(7, 8)
    ex_d = ex_num / ex_den
    exF = frac_check(Fraction(1), Fraction(0), Fraction(1), Fraction(1, 2), Fraction(3, 10), 8)
    assert exF[0] == ex_d
    example = {"num": f"{ex_num} = {float(ex_num)}", "den": f"{ex_den} = {float(ex_den)}", "delta_star_exact": str(ex_d), "delta_star": float(ex_d),
               "paper_approx_0.543": bool(abs(float(ex_d) - 0.543) < 5e-4), "limit_N_inf": 0.3 / 0.5, "limit_exact": str(Fraction(3, 10) / Fraction(1, 2))}

    # —— 变异自证（每个变异体必须被同一检查器判为不一致）
    mut = {}
    m1 = mut_E2_missing_Nminus1(muG, alpha, beta, phi, kappa, N)[idx]
    mut["M1_E2_missing_(N-1)/N"] = int(np.sum(np.abs(m1 - ddir[idx]) > TOL))
    m2 = mut_uD_wrong_share(muG, alpha, beta, phi, kappa, N)[idx]
    mut["M2_uD_share_N/N"] = int(np.sum(np.abs(m2 - dE2[idx]) > TOL))
    out = np.nonzero(~reg & (Rhi > kappa))[0]          # 违反 (ii) 的样本（社会价值正但非免费搭车）
    mut["M3_drop_cond_(ii)"] = int(np.sum((dE2[out] <= 0) | ~C4_ok[out]))  # δ*≤0 或惩罚路径非纳什
    mut["M3_total_out-of-region(ii)_samples"] = int(len(out))
    mut["M4a_perturb_+1e-11"] = int(np.sum(np.abs((dE2[idx] + 1e-11) - ddir[idx]) > TOL))
    mut["M4b_perturb_+1e-13_(expected_0)"] = int(np.sum(np.abs((dE2[idx] + 1e-13) - ddir[idx]) > TOL))
    m5 = mut_gamma_starstar_diluted(muG, alpha, beta, phi, kappa, N)[idx]
    mut["M5_gamma_ss_diluted_(strictness_lost)"] = int(np.sum(~(gam_star[idx] < m5)))
    m6 = mut_alphaZero_closed_form_on_alpha_ne0(muG, alpha, beta, phi, kappa, N)[idx]
    mut["M6_alpha0_closed_form_on_alpha!=0"] = int(np.sum(np.abs(m6 - dE2[idx]) > TOL))
    mut["all_caught"] = bool(mut["M1_E2_missing_(N-1)/N"] > 0 and mut["M2_uD_share_N/N"] > 0 and mut["M3_drop_cond_(ii)"] > 0
                             and mut["M4a_perturb_+1e-11"] > 0 and mut["M4b_perturb_+1e-13_(expected_0)"] == 0
                             and mut["M5_gamma_ss_diluted_(strictness_lost)"] > 0 and mut["M6_alpha0_closed_form_on_alpha!=0"] > 0)

    # —— 超容差登记
    checks_in = {
        "C0_delta_star_in_(0,1)": err["C0_range"][idx] <= TOL,
        "C1_E2_1st_vs_2nd": err["C1_E2_1st_vs_2nd"][idx] <= TOL,
        "C2_direct_vs_E2": err["C2_direct_vs_E2"][idx] <= TOL,
        "C2b_bisect_vs_E2": err["C2b_bisect_vs_E2"][idx] <= TOL,
        "C2c_direct_gbar_rand_vs_E2": err["C2c_direct_gbar_vs_E2"][idx] <= TOL,
        "C3a_maintained_at_(delta*+1)/2": C3_hi_ok[idx],
        "C3b_deviate_at_delta*/2": C3_lo_ok[idx],
        "C4_punishment_stage_Nash": C4_ok[idx],
        "C6a_gain_identity": err["C6a_gain_identity"][idx] <= TOL,
        "C6b_surplus_identity": err["C6b_surplus_identity"][idx] <= TOL,
        "C6c_uP_zero": err["C6c_uP_zero"][idx] <= TOL,
        "T5_margStrict_identity": T5_margStrict_err[idx] <= TOL,
        "T5_gamma_star_lt_gamma_ss": gam_star[idx] < gam_ss[idx],
    }
    mism_rows = []
    for name, ok in checks_in.items():
        for j in np.nonzero(~ok)[0]:
            i = idx[j]
            mism_rows.append([i, name, muG[i], alpha[i], beta[i], phi[i], kappa[i], Ni[i], dE2[i], ddir[i]])
    n_mism = len(mism_rows)

    # —— 附：接受率扫描（探索性；作者域未知，仅说明 5,405 为域依赖量）
    scan = {}
    rng_s = np.random.default_rng(7)
    n_s = 1_000_000

    def _rate(spec, nmax):
        m_, a_, b_, f_, k_ = (rng_s.uniform(lo, hi, n_s) for lo, hi in spec)
        n_ = rng_s.integers(2, nmax + 1, n_s).astype(float)
        ok, _, _ = in_region(m_, a_, b_, f_, k_, n_)
        p = float(ok.mean())
        return {"p_region": p, "se": float(np.sqrt(p * (1 - p) / n_s)), "expected_of_20000": p * 20000}

    U2, U1 = (0.0, 2.0), (0.0, 1.0)
    for label, spec, nmax in (("D0_card: all U(0,2), N∈{2..50}", (U2,) * 5, 50), ("D1: all U(0,1), N∈{2..50}", (U1,) * 5, 50),
                              ("D2: all U(0,2), N∈{2..10}", (U2,) * 5, 10), ("D3: all U(0,2), N∈{2..100}", (U2,) * 5, 100),
                              ("D4: μG,α,β,φ~U(0,2), κ~U(0,1), N∈{2..50}", (U2, U2, U2, U2, U1), 50),
                              ("D5: μG,α,β,φ~U(0,1), κ~U(0,1/2), N∈{2..50}", (U1, U1, U1, U1, (0.0, 0.5)), 50)):
        scan[label] = _rate(spec, nmax)
    scan["paper_reported_5405_of_20000"] = {"p_region": 5405 / 20000}

    # ---------------- 落盘 ----------------
    cols = ["idx", "muG", "alpha", "beta", "phi_shape", "kappa", "N", "in_region_(i)+(ii)",
            "delta_star_E2", "delta_star_E2_2nd", "delta_direct", "delta_bisect", "delta_direct_gbar_rand", "gbar_rand",
            "u_C", "u_D", "u_P", "err_C1", "err_C2", "err_C2b", "err_C2c", "err_C6a", "err_C6b",
            "C3a_ok", "C3b_ok", "C4_ok", "gamma_star_T5", "gamma_ss_T5"]
    with open(os.path.join(HERE, "params.csv"), "w", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n"); w.writerow(cols)
        f_ = lambda x: repr(float(x))
        for i in range(N_SAMPLES):
            bis = f_(dbis[np.searchsorted(idx, i)]) if reg[i] else ""
            w.writerow([i, f_(muG[i]), f_(alpha[i]), f_(beta[i]), f_(phi[i]), f_(kappa[i]), Ni[i], int(reg[i]),
                        f_(dE2[i]), f_(dE2b[i]), f_(ddir[i]), bis, f_(ddir_g[i]), f_(gbar[i]),
                        f_(uC[i]), f_(uD[i]), f_(uP[i]),
                        f_(err["C1_E2_1st_vs_2nd"][i]), f_(err["C2_direct_vs_E2"][i]),
                        f_(err["C2b_bisect_vs_E2"][i]) if reg[i] else "", f_(err["C2c_direct_gbar_vs_E2"][i]),
                        f_(err["C6a_gain_identity"][i]), f_(err["C6b_surplus_identity"][i]),
                        int(bool(C3_hi_ok[i])), int(bool(C3_lo_ok[i])), int(bool(C4_ok[i])), f_(gam_star[i]), f_(gam_ss[i])])
    with open(os.path.join(HERE, "mismatches.csv"), "w", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n"); w.writerow(["idx", "failed_check", "muG", "alpha", "beta", "phi_shape", "kappa", "N", "delta_star_E2", "delta_direct"])
        for r in mism_rows:
            w.writerow([r[0], r[1]] + [repr(float(x)) for x in r[2:]])

    def sha(path):
        return hashlib.sha256(open(path, "rb").read()).hexdigest()

    elapsed = time.perf_counter() - t0
    max_err = {k: (float(np.nanmax(v[idx])) if len(idx) else None) for k, v in err.items()}
    summary = {
        "experiment": "A-2 (X38) E2 20,000 组随机参数交叉验证独立复现",
        "paper_claims_verified": ["卷四 L1074 定理 7 (E-3) E2", "卷五 L293 定理 3 E2", "卷五 L635 数值验证", "卷五 定理 5 (T5) 欠供给", "卷五 定理 6 (M5) 几何级数", "附带：卷五 定理 2 N̄ 与 α=0 闭式/极限"],
        "self_added_assumptions": ["采样域 N∈{2..50} 等概率, μG,α,β,φ_shape,κ ~ U(0,2)（论文未给作者域）", "seed=20261221, numpy default_rng(PCG64), 抽样顺序 muG,alpha,beta,phi,kappa,N",
                                   "凸成本例 c=κγ+10γ²（曲率自加，保证区域内 T5 解为内点）", "γ̄=1 与 γ̄~U(0,1]（seed 20261222）", "T2 补充流 seed 20261223, n=5000", "容差 1e-12 绝对（任务给定）"],
        "tolerance": TOL, "n_samples": N_SAMPLES, "n_in_region": n_in, "acceptance_rate": n_in / N_SAMPLES,
        "paper_reported_in_region": 5405,
        "max_abs_err_in_region": max_err,
        "n_mismatches": n_mism,
        "checks": {k: {"ok": int(np.sum(v)), "total": n_in} for k, v in checks_in.items()},
        "C3_margin": C3_margin,
        "C3c_finite_horizon": {"T_rule": "min(5000, ceil(log(1e-8)/log δ))", "n_cases": 2 * len(sub), "within_tail_plus_noise_bound": fin_ok, "max_err_over_tail_bound": fin_ratio},
        "exact_rational_layer": frac, "alpha0_closed_form_and_limit": a0,
        "T5_convex_cost_example": f"c(γ)=κγ+{CURV/2:g}γ²", "T5_numeric_argmax_err": T5_num_err, "T5_numeric_objvalue_err": T5_num_err_obj, "T5_strict_all_in_region": T5_strict_ok, "T5_inregion_gamma_star_corner0_gamma_ss_interior": T5_inregion_corner_ok,
        "T5B_cond(i)&beta_phi>0": {"n": int(len(T5B)), "strict_all": T5B_strict_ok, "interior_cases": T5B_interior_n, "numeric_argmax_err": T5B_num_err, "argmax_tol": 1e-7}, "T5_N1_equality_err": T5_N1_equal_err,
        "T2_anon_degradation": {"n_checked(non-boundary)": T2_n, "ok": T2_ok},
        "M5_geometric": M5,
        "paper_numeric_example": example,
        "mutations": mut,
        "acceptance_scan_exploratory": scan,
        "runtime_s": elapsed,
        "env": {"python": platform.python_version(), "numpy": np.__version__, "platform": platform.platform()},
        "files_sha256": {"params.csv": sha(os.path.join(HERE, "params.csv")), "mismatches.csv": sha(os.path.join(HERE, "mismatches.csv")),
                         "e2_crossval.py": sha(os.path.abspath(__file__))},
    }
    with open(os.path.join(HERE, "seed.json"), "w") as fh:
        json.dump(summary, fh, ensure_ascii=False, indent=2, default=str)
    print(json.dumps({k: summary[k] for k in ("n_in_region", "acceptance_rate", "n_mismatches", "max_abs_err_in_region", "exact_rational_layer", "mutations", "runtime_s")}, ensure_ascii=False, indent=1, default=str))
    return 0 if n_mism == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
