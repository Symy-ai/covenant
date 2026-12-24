#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""A-7 (盘点 X07)：九条件联合概率在依赖结构下的数值研究。

依赖族（明示）：
  F1 等相关高斯阈值模型（Gaussian copula, exchangeable）：Z_i = sqrt(rho) G + sqrt(1-rho) eps_i,
     E_i = {Z_i <= Phi^{-1}(p_i)}；rho in [-1/(n-1), 1)。
  F2 共因冲击模型（common shock）：以概率 c 发生共因使全部条件同时失败，否则各条件以 e 独立失败；
     边际失败概率 (1-p) = c + (1-c) e  =>  P(全部成立) = p^9/(1-c)^8（闭式）。
  结构（最弱环节）：S-A 异质边际 p_1=0.7、其余 0.9，等相关 rho；
                  S-B 共因枢纽（hub=公共因子本体：Z_0=G，Z_j=rho_h G+sqrt(1-rho_h^2)eps_j），边际全 0.9；
                  S-C AR(1) 相关 rho^{|i-j|}，边际全 0.9；
                  S-D hub + 一个弱边际辐条（p=0.75）。
解析界：Fréchet–Hoeffding 一阶界 [max(0, sum p - 8), min p]；成对（二阶）界由 512 原子线性规划精确给出。
一切 MC 单进程 numpy 向量化，逐格种子 rng = default_rng([SEED, part, cell])。
"""
import os, sys, json, time, math, csv
for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_v, "1")  # 单进程、单线程 BLAS
import numpy as np
from scipy.stats import norm, multivariate_normal
from scipy.stats import _mvn
from scipy.integrate import quad
from scipy.optimize import linprog, brentq

SEED = 20261223
N = int(os.environ.get("A7_N", "2000000"))
NCOND = 9
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.environ.get("A7_OUT", HERE)
os.makedirs(OUT, exist_ok=True)

P_GRID = [0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 0.99]
RHO_EQ = [-0.12, -0.06, 0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 0.99, 0.999]
RHO_WL = [0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 0.99]
RHO_HUB = [0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 0.99]  # 共因枢纽：hub=公共因子本体，rho_h in [0,1)
SHOCK_C = [0.0, 0.01, 0.02, 0.03, 0.04, 0.05, 0.06, 0.07, 0.08, 0.09, 0.095, 0.099]
RHO_AR = [0.2, 0.5, 0.8, 0.95]
WEAK_P = 0.7          # S-A 弱边际
WEAK_LEAF_P = 0.75    # S-D 弱辐条
TOL_SE = 4.0          # MC 判据：4 倍标准误
MC_QUAD_ABS = 1e-6    # MC 与解析的额外绝对容差
H_FD = 0.01           # 有限差分步长（概率单位）

T0 = time.time()
TIMING = {}


import zlib
def rng_for(part, *idx):
    return np.random.default_rng([SEED, zlib.crc32(part.encode()) % (2**31)] + [int(i * 1000) for i in idx])


# ---------------------------------------------------------------- 解析工具
def t_of(p):
    return norm.ppf(p)


def p_joint_factor(ts, rho):
    """单因子等相关：P(所有 Z_i <= t_i)，1D 数值积分（rho=0 闭式）。"""
    ts = np.asarray(ts, float)
    if rho == 0.0:
        return float(np.prod(norm.cdf(ts)))
    if rho < 0:
        # 负等相关无单因子表示；用 Genz（mvnun）多维正交概率，精度 ~1e-7
        n = len(ts); S = np.full((n, n), rho); np.fill_diagonal(S, 1.0)
        return float(_mvn.mvnun(np.full(n, -40.0), ts, np.zeros(n), S, n * 600000, 1e-9, 1e-9)[0])
    s, e = math.sqrt(rho), math.sqrt(1.0 - rho)
    f = lambda g: norm.pdf(g) * float(np.prod(norm.cdf((ts - s * g) / e)))
    return float(quad(f, -12, 12, limit=400, epsabs=1e-13, epsrel=1e-13)[0])


def p_joint_hub(ts, rho):
    """中心—辐条：Z_j = rho Z_0 + sqrt(1-rho^2) eps_j（hub 即因子）。P = int phi(g) 1{g<=t_0} prod_j Phi((t_j - rho g)/sqrt(1-rho^2)) dg"""
    ts = np.asarray(ts, float)
    if rho == 0.0:
        return float(np.prod(norm.cdf(ts)))
    sd = math.sqrt(1 - rho * rho)
    f = lambda g: norm.pdf(g) * float(np.prod(norm.cdf((ts[1:] - rho * g) / sd)))
    v, _ = quad(f, -12, ts[0], limit=400, epsabs=1e-13, epsrel=1e-13)
    return float(v)


def q_pair_factor(ti, tj, rho):
    """P(Z_i <= ti, Z_j <= tj)（等相关，单因子）。"""
    if rho == 0.0:
        return float(norm.cdf(ti) * norm.cdf(tj))
    # 二元正态 CDF（scipy 内置 Drezner–Wesolowsky，精度 ~1e-15），对任意 rho in (-1,1) 有效
    return float(multivariate_normal(mean=np.zeros(2), cov=[[1.0, rho], [rho, 1.0]]).cdf([ti, tj]))


def pearson_bin_from_qfail(qfail, p=0.9):
    """两个失败指示变量的 Pearson 相关。"""
    return (qfail - (1 - p) ** 2) / (p * (1 - p))


def rho_gauss_for_pearson(r_target, p=0.9):
    """反解等相关 rho，使失败指示的 Pearson 相关 = r_target。"""
    t = t_of(p)
    def g(r):
        q = q_pair_factor(t, t, r)
        qfail = 1 - 2 * p + q
        return pearson_bin_from_qfail(qfail, p) - r_target
    lo, hi = -0.1249, 0.99999
    r_lo, r_hi = g(lo) + r_target, g(hi) + r_target  # 等相关族可达的成对 Pearson 区间
    if r_target < r_lo or r_target > r_hi:  # 超出等相关族可达范围
        return None
    return brentq(g, lo, hi, xtol=1e-10)


PATTERNS = np.array([[(S >> i) & 1 for i in range(NCOND)] for S in range(2 ** NCOND)], float)
ALL_OK = PATTERNS.all(axis=1).astype(float)


def lp_pair_bounds(p_vec, Q):
    """给定边际与成对联合成功概率 Q[i,j]，联合概率的精确上下界（512 原子 LP）。"""
    A, b = [np.ones(2 ** NCOND)], [1.0]
    for i in range(NCOND):
        A.append(PATTERNS[:, i]); b.append(float(p_vec[i]))
    for i in range(NCOND):
        for j in range(i + 1, NCOND):
            A.append(PATTERNS[:, i] * PATTERNS[:, j]); b.append(float(Q[i, j]))
    A = np.array(A); b = np.array(b)
    lo = linprog(ALL_OK, A_eq=A, b_eq=b, bounds=(0, None), method='highs')   # min P(all)
    hi = linprog(-ALL_OK, A_eq=A, b_eq=b, bounds=(0, None), method='highs')  # max P(all)
    assert lo.status == 0 and hi.status == 0, (lo.status, hi.status, lo.message)
    return float(lo.fun), float(-hi.fun)


def frechet_first(p_vec):
    p = np.asarray(p_vec)
    return max(0.0, float(p.sum() - (len(p) - 1))), float(p.min())


def Q_equicorr(ts, rho, q):
    n = len(ts)
    Qm = np.full((n, n), q)
    np.fill_diagonal(Qm, [norm.cdf(t) for t in ts])
    return Qm


# ---------------------------------------------------------------- MC 工具
def chol(Sigma):
    return np.linalg.cholesky(Sigma)


def sample_gauss(L, rng):
    Z = rng.standard_normal((N, NCOND))
    return Z @ L.T if L.shape[0] > 1 else Z * L[0, 0]


def mc_joint(X, ts):
    ok = (X <= ts[None, :]).all(axis=1)
    ph = ok.mean()
    return float(ph), float(math.sqrt(ph * (1 - ph) / N)), ok


def birnbaum_cond(Sigma, ts, k, rng):
    """Birnbaum 重要度（概率单位）M_k = dP/dp_k = P(Z_{-k} <= t_{-k} | Z_k = t_k)（链式法则中 phi(t_k) 相消），精确条件高斯 + MC。"""
    idx = [i for i in range(NCOND) if i != k]
    mu = Sigma[idx, k] * ts[k]
    C = Sigma[np.ix_(idx, idx)] - np.outer(Sigma[idx, k], Sigma[k, idx])
    C = 0.5 * (C + C.T)
    L = np.linalg.cholesky(C + 1e-14 * np.eye(len(idx)))
    Y = rng.standard_normal((N, len(idx))) @ L.T + mu[None, :]
    pk = (Y <= ts[idx][None, :]).all(axis=1).mean()
    return float(pk), float(math.sqrt(pk * (1 - pk) / N))


def fd_birnbaum(L, ts, k, p_k, rng):
    """有限差分（公共随机数，概率单位步长 ±H_FD）核对 M_k。"""
    tp, tm = t_of(p_k + H_FD), t_of(p_k - H_FD)
    Z = rng.standard_normal((N, NCOND))
    X = Z @ L.T
    okp = (X <= np.where(np.arange(NCOND) == k, tp, ts)[None, :]).all(axis=1)
    okm = (X <= np.where(np.arange(NCOND) == k, tm, ts)[None, :]).all(axis=1)
    d = okp.mean() - okm.mean()
    return float(d / (2 * H_FD)), float(math.sqrt(((okp.astype(float) - okm.astype(float)) ** 2).mean() - d * d) / math.sqrt(N) / (2 * H_FD))


def degradation(L, ts, k, p_k, p_base, se_base, rng):
    """退化压力：deg_k = P(基线) − P(p_k → p_k − 0.1)，独立随机流；SE 含基线项。"""
    tm = t_of(p_k - 0.1)
    Z = rng.standard_normal((N, NCOND)); X = Z @ L.T
    t2 = ts.copy(); t2[k] = tm
    ok = (X <= t2[None, :]).all(axis=1)
    pd = ok.mean()
    return float(p_base - pd), float(math.sqrt(se_base ** 2 + pd * (1 - pd) / N))


def genz(Sigma, ts, maxpts_mult=300000):
    n = len(ts)
    v, info = _mvn.mvnun(np.full(n, -40.0), np.asarray(ts, float), np.zeros(n), np.asarray(Sigma, float),
                         n * maxpts_mult, 1e-9, 1e-9)
    return float(v), int(info)


def write_csv(name, rows, cols):
    with open(os.path.join(OUT, name), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in rows:
            w.writerow({c: r[c] for c in cols})


# ---------------------------------------------------------------- 主计算
def part_frechet():
    t0 = time.time()
    p = 0.9
    L1, U1 = frechet_first([p] * 9)
    indep = p ** 9
    rng = rng_for("frechet")
    U = rng.random(N)
    # 下界构造：失败互斥。条件 i 失败 <=> U in [0.1(i-1), 0.1 i)
    fail_excl = np.stack([(U >= 0.1 * i) & (U < 0.1 * (i + 1)) for i in range(9)], axis=1)
    ok = ~fail_excl.any(axis=1)
    lo_mc, lo_se = float(ok.mean()), float(math.sqrt(ok.mean() * (1 - ok.mean()) / N))
    # 上界构造：同单调（共因）。全部失败 <=> U < 0.1
    fail_como = np.repeat((U < 0.1)[:, None], 9, axis=1)
    ok = ~fail_como.any(axis=1)
    hi_mc, hi_se = float(ok.mean()), float(math.sqrt(ok.mean() * (1 - ok.mean()) / N))
    res = dict(p=p, n=9, L1=L1, U1=U1, p_indep=indep, indep_position_in_interval=(indep - L1) / (U1 - L1),
               excl_failures=dict(mc=lo_mc, se=lo_se, exact=L1, z=(lo_mc - L1) / lo_se),
               comonotonic=dict(mc=hi_mc, se=hi_se, exact=U1, z=(hi_mc - U1) / hi_se),
               n_samples=N, width=U1 - L1)
    json.dump(res, open(os.path.join(OUT, "frechet_bounds.json"), "w"), indent=1, ensure_ascii=False)
    TIMING["frechet"] = time.time() - t0
    return res


def part_surface():
    t0 = time.time()
    rows = []
    for ip, p in enumerate(P_GRID):
        ts = np.full(9, t_of(p))
        pindep = p ** 9
        for ir, rho in enumerate(RHO_EQ):
            rng = rng_for("surface", ip, ir)
            if rho == 0.0:
                L = np.eye(9)
            else:
                S = np.full((9, 9), rho); np.fill_diagonal(S, 1.0); L = chol(S)
            X = sample_gauss(L, rng)
            pmc, se, _ = mc_joint(X, ts)
            pquad = p_joint_factor(ts, rho)
            q = q_pair_factor(ts[0], ts[0], rho)
            qfail = 1 - 2 * p + q  # P(E_i^c ∩ E_j^c)，q 为联合成功概率
            r = pearson_bin_from_qfail(qfail, p)
            Qm = Q_equicorr(ts, rho, q)
            L1, U1 = frechet_first([p] * 9)
            L2, U2 = lp_pair_bounds([p] * 9, Qm)
            rows.append(dict(p=p, rho=rho, n_samples=N, p_joint_mc=pmc, se_mc=se, p_indep=pindep, dev=pmc - pindep,
                             p_joint_quad=pquad, analytic_method=("closed-form" if rho == 0 else ("genz_mvn" if rho < 0 else "quad_1d")), abs_err_mc_quad=abs(pmc - pquad), kendall_tau=2 / math.pi * math.asin(rho),
                             pair_fail_prob_quad=qfail, pearson_bin_corr=r, L1=L1, U1=U1, L2=L2, U2=U2))
    cols = ["p", "rho", "n_samples", "p_joint_mc", "se_mc", "p_indep", "dev", "p_joint_quad", "analytic_method", "abs_err_mc_quad",
            "kendall_tau", "pair_fail_prob_quad", "pearson_bin_corr", "L1", "U1", "L2", "U2"]
    write_csv("surface_gauss.csv", rows, cols)
    TIMING["surface"] = time.time() - t0
    return rows


def part_monotone_crn():
    """单调性的公共随机数（CRN）复核：每个 p 只抽一次 Z，对各 rho 施加不同 Cholesky 因子，配对差分。"""
    t0 = time.time()
    rows = []
    for ip, p in enumerate(P_GRID):
        ts = np.full(9, t_of(p))
        Z = rng_for("crn", ip).standard_normal((N, 10))
        G, E = Z[:, :1], Z[:, 1:]
        prev = None
        for ir, rho in enumerate(RHO_EQ):
            if rho == 0.0:
                X = E
            elif rho < 0:
                S = np.full((9, 9), rho); np.fill_diagonal(S, 1.0); X = E @ np.linalg.cholesky(S).T
            else:
                X = math.sqrt(rho) * G + math.sqrt(1 - rho) * E  # 单因子表示：公共因子 G 与独立噪声 E 分列
            ok = (X <= ts[None, :]).all(axis=1).astype(float)
            if prev is not None:
                d = ok - prev
                m = d.mean(); se = math.sqrt((d * d).mean() - m * m) / math.sqrt(N)
                rows.append(dict(p=p, rho_lo=RHO_EQ[ir - 1], rho_hi=rho, dP_crn=m, se_crn=se, z=m / se if se > 0 else float("inf"),
                                 pass_4se=bool(m > TOL_SE * se)))
            prev = ok
    cols = ["p", "rho_lo", "rho_hi", "dP_crn", "se_crn", "z", "pass_4se"]
    write_csv("surface_monotone_crn.csv", rows, cols)
    TIMING["monotone_crn"] = time.time() - t0
    return rows


def part_shock():
    t0 = time.time()
    rows = []
    p = 0.9
    for ic, c in enumerate(SHOCK_C):
        rng = rng_for("shock", ic)
        e = ((1 - p) - c) / (1 - c)
        closed = p ** 9 / (1 - c) ** 8
        shock = rng.random(N) < c
        idio = rng.random((N, 9)) < e
        fail = shock[:, None] | idio
        ok = ~fail.any(axis=1)
        pmc, se = float(ok.mean()), float(math.sqrt(ok.mean() * (1 - ok.mean()) / N))
        q = p * p / (1 - c)  # 联合成功概率
        qfail = 1 - 2 * p + q
        r = pearson_bin_from_qfail(qfail, p)
        Qm = np.full((9, 9), q); np.fill_diagonal(Qm, p)
        L1, U1 = frechet_first([p] * 9)
        L2, U2 = lp_pair_bounds([p] * 9, Qm)
        rho_g = rho_gauss_for_pearson(r, p)
        pg = p_joint_factor(np.full(9, t_of(p)), rho_g) if rho_g is not None else float("nan")
        rows.append(dict(c=c, p=p, e_idio=e, p_joint_closed=closed, p_joint_mc=pmc, se_mc=se,
                         abs_err_mc_closed=abs(pmc - closed), pair_fail_prob=qfail, pearson_bin_corr=r,
                         L1=L1, U1=U1, L2=L2, U2=U2, rho_gauss_matched=(rho_g if rho_g is not None else float("nan")),
                         p_gauss_matched_quad=pg, diff_gauss_minus_shock=pg - closed))
    cols = ["c", "p", "e_idio", "p_joint_closed", "p_joint_mc", "se_mc", "abs_err_mc_closed", "pair_fail_prob",
            "pearson_bin_corr", "L1", "U1", "L2", "U2", "rho_gauss_matched", "p_gauss_matched_quad", "diff_gauss_minus_shock"]
    write_csv("shock_family.csv", rows, cols)
    TIMING["shock"] = time.time() - t0
    return rows


def part_wl_hetero():
    """S-A：p_1 = WEAK_P，其余 0.9；等相关 rho 扫描。"""
    t0 = time.time()
    rows = []
    pv = np.full(9, 0.9); pv[0] = WEAK_P
    ts = t_of(pv)
    for ir, rho in enumerate(RHO_WL):
        rng = rng_for("wlA", ir)
        S = np.full((9, 9), rho); np.fill_diagonal(S, 1.0); L = chol(S)
        X = sample_gauss(L, rng)
        pmc, se, _ = mc_joint(X, ts)
        pquad = p_joint_factor(ts, rho)
        for k, label in [(0, "weak(p=0.7)"), (1, "typical(p=0.9)")]:
            Mk, Mse = birnbaum_cond(S, ts, k, rng_for("wlA_M", ir, k))
            Mfd, Mfd_se = fd_birnbaum(L, ts, k, pv[k], rng_for("wlA_FD", ir, k))
            deg, deg_se = degradation(L, ts, k, pv[k], pmc, se, rng_for("wlA_deg", ir, k))
            rows.append(dict(rho=rho, k=k + 1, label=label, p_k=pv[k], p_joint_mc=pmc, se_mc=se, p_joint_quad=pquad,
                             M_k_mc=Mk, M_k_se=Mse, M_k_fd=Mfd, M_k_fd_se=Mfd_se, deg_k_d0p1=deg, deg_k_se=deg_se,
                             elasticity=pv[k] * Mk / pmc, FV_k=(1 - pv[k]) / (1 - pmc), L1=frechet_first(pv)[0], U1=frechet_first(pv)[1]))
    # 单因子解析 M_k（核对条件估计，概率单位）：Z_k = s G + e eps_k，给定 Z_k = t_k 时 G ~ N(s t_k, 1-rho)，其余 eps_j 独立
    def M_quad(ts, rho, k):
        if rho == 0.0:
            return float(np.prod(np.delete(norm.cdf(ts), k)))
        s, e = math.sqrt(rho), math.sqrt(1 - rho)
        others = [j for j in range(9) if j != k]
        sdg = math.sqrt(1 - rho)
        f = lambda g: norm.pdf((g - s * ts[k]) / sdg) / sdg * float(np.prod(norm.cdf((ts[others] - s * g) / e)))
        v, _ = quad(f, -12, 12, limit=400, epsabs=1e-13, epsrel=1e-13)
        return float(v)
    for r in rows:
        r["M_k_quad"] = M_quad(ts, r["rho"], r["k"] - 1)
    cols = ["rho", "k", "label", "p_k", "p_joint_mc", "se_mc", "p_joint_quad", "M_k_mc", "M_k_se", "M_k_quad", "M_k_fd",
            "M_k_fd_se", "deg_k_d0p1", "deg_k_se", "elasticity", "FV_k", "L1", "U1"]
    write_csv("wl_hetero.csv", rows, cols)
    TIMING["wl_hetero"] = time.time() - t0
    return rows


def hub_sigma(rho):
    """共因枢纽（S-B/S-D）：Z_0 = G（hub 即公共因子），Z_j = rho G + sqrt(1-rho^2) eps_j。
    Cov(hub, leaf) = rho，Cov(leaf, leaf) = rho^2；正定于 rho in [0,1)。"""
    S = np.eye(9); S[0, 1:] = rho; S[1:, 0] = rho; S[1:, 1:] = rho * rho; np.fill_diagonal(S, 1.0)
    return S


def part_wl_hub():
    """S-B：共因枢纽（hub=公共因子本体），边际全 0.9。"""
    t0 = time.time()
    rows = []
    pv = np.full(9, 0.9); ts = t_of(pv)
    for ir, rho in enumerate(RHO_HUB):
        S = hub_sigma(rho); L = chol(S)
        rng = rng_for("wlB", ir)
        X = sample_gauss(L, rng)
        pmc, se, _ = mc_joint(X, ts)
        pquad = p_joint_hub(ts, rho)
        for k, label in [(0, "hub"), (1, "leaf")]:
            Mk, Mse = birnbaum_cond(S, ts, k, rng_for("wlB_M", ir, k))
            Mfd, Mfd_se = fd_birnbaum(L, ts, k, pv[k], rng_for("wlB_FD", ir, k))
            deg, deg_se = degradation(L, ts, k, pv[k], pmc, se, rng_for("wlB_deg", ir, k))
            if k == 0:
                Mq = float(np.prod(norm.cdf((ts[1:] - rho * ts[0]) / math.sqrt(1 - rho * rho))))
            else:
                if rho == 0.0:
                    Mq = 0.9 ** 8
                else:
                    sd = math.sqrt(1 - rho * rho)
                    f = lambda z: norm.pdf((z - rho * ts[1]) / sd) / sd * float(np.prod(norm.cdf((ts[2:] - rho * z) / sd)))
                    v, _ = quad(f, -12, ts[0], limit=400, epsabs=1e-13, epsrel=1e-13)
                    Mq = float(v)
            rows.append(dict(rho_h=rho, k=k + 1, label=label, p_k=0.9, p_joint_mc=pmc, se_mc=se, p_joint_quad=pquad,
                             M_k_mc=Mk, M_k_se=Mse, M_k_quad=Mq, M_k_fd=Mfd, M_k_fd_se=Mfd_se, deg_k_d0p1=deg, deg_k_se=deg_se,
                             elasticity=pv[k] * Mk / pmc, FV_k=(1 - pv[k]) / (1 - pmc)))
    # 杠杆比（hub/leaf）
    for r in rows:
        pass
    cols = ["rho_h", "k", "label", "p_k", "p_joint_mc", "se_mc", "p_joint_quad", "M_k_mc", "M_k_se", "M_k_quad", "M_k_fd",
            "M_k_fd_se", "deg_k_d0p1", "deg_k_se", "elasticity", "FV_k"]
    write_csv("wl_hub.csv", rows, cols)
    TIMING["wl_hub"] = time.time() - t0
    return rows


def part_wl_hub_weak():
    """S-D：共因枢纽 + 弱辐条 k=2（p=0.75），其余 0.9。"""
    t0 = time.time()
    rows = []
    pv = np.full(9, 0.9); pv[1] = WEAK_LEAF_P; ts = t_of(pv)
    for ir, rho in enumerate(RHO_HUB):
        S = hub_sigma(rho); L = chol(S)
        rng = rng_for("wlD", ir)
        X = sample_gauss(L, rng)
        pmc, se, _ = mc_joint(X, ts)
        pquad = p_joint_hub(ts, rho)
        for k in [0, 1, 2]:
            Mk, Mse = birnbaum_cond(S, ts, k, rng_for("wlD_M", ir, k))
            rows.append(dict(rho_h=rho, k=k + 1, p_k=pv[k], p_joint_mc=pmc, se_mc=se, p_joint_quad=pquad,
                             M_k_mc=Mk, M_k_se=Mse, elasticity=pv[k] * Mk / pmc))
    cols = ["rho_h", "k", "p_k", "p_joint_mc", "se_mc", "p_joint_quad", "M_k_mc", "M_k_se", "elasticity"]
    write_csv("wl_hub_weak.csv", rows, cols)
    TIMING["wl_hub_weak"] = time.time() - t0
    return rows


def part_wl_ar1():
    """S-C：AR(1) 相关，边际全 0.9，全部 9 个 M_k。"""
    t0 = time.time()
    rows = []
    pv = np.full(9, 0.9); ts = t_of(pv)
    for ir, rho in enumerate(RHO_AR):
        idx = np.arange(9)
        S = rho ** np.abs(idx[:, None] - idx[None, :]); L = chol(S)
        rng = rng_for("wlC", ir)
        X = sample_gauss(L, rng)
        pmc, se, _ = mc_joint(X, ts)
        pg, info = genz(S, ts)
        for k in range(9):
            Mk, Mse = birnbaum_cond(S, ts, k, rng_for("wlC_M", ir, k))
            Mg = None
            if rho in (0.5, 0.95):
                others = [j for j in range(9) if j != k]
                C = S[np.ix_(others, others)] - np.outer(S[others, k], S[k, others])
                v, _ = genz(C + 1e-14 * np.eye(8), (ts[others] - S[others, k] * ts[k]), maxpts_mult=200000)
                Mg = v
            rows.append(dict(rho=rho, k=k + 1, M_k_mc=Mk, M_k_se=Mse, M_k_genz=(Mg if Mg is not None else float("nan")),
                             elasticity=pv[k] * Mk / pmc, p_joint_mc=pmc, se_mc=se, p_joint_genz=pg, genz_info=info))
    cols = ["rho", "k", "M_k_mc", "M_k_se", "M_k_genz", "elasticity", "p_joint_mc", "se_mc", "p_joint_genz", "genz_info"]
    write_csv("wl_ar1.csv", rows, cols)
    TIMING["wl_ar1"] = time.time() - t0
    return rows


# ---------------------------------------------------------------- 判据（也供变异自证黑盒重跑）
def _read(name):
    with open(os.path.join(OUT, name), encoding="utf-8") as f:
        return list(csv.DictReader(f))


def compute_verdict(outdir):
    global OUT
    old = OUT; OUT = outdir
    try:
        V = {}
        # ---- H1 Fréchet：界宽 >= 0.5，两端构造命中 4 SE
        fb = json.load(open(os.path.join(OUT, "frechet_bounds.json")))
        V["h1_width_ok"] = (fb["U1"] - fb["L1"]) >= 0.5
        V["h1_excl_hit"] = abs(fb["excl_failures"]["z"]) <= TOL_SE
        V["h1_como_hit"] = abs(fb["comonotonic"]["z"]) <= TOL_SE
        V["h1_ok"] = V["h1_width_ok"] and V["h1_excl_hit"] and V["h1_como_hit"]
        # ---- H2 独立不是界：等相关族 P(rho) 严格单调、偏离符号 = sign(rho)，rho=0 命中 p^9
        surf = _read("surface_gauss.csv")
        mono_ok, sign_ok, indep_ok, mcq_ok, lp_ok, kend_ok, amono_ok = True, True, True, True, True, True, True
        worst_mcq, worst_lp = 0.0, 0.0
        for p in P_GRID:
            sub = [r for r in surf if abs(float(r["p"]) - p) < 1e-12]
            sub.sort(key=lambda r: float(r["rho"]))
            for a, b in zip(sub[:-1], sub[1:]):
                pm, sm = float(a["p_joint_mc"]), float(a["se_mc"])
                pn, sn = float(b["p_joint_mc"]), float(b["se_mc"])
                if not (pn - pm > TOL_SE * math.hypot(sm, sn)):
                    mono_ok = False
                if not (float(b["p_joint_quad"]) > float(a["p_joint_quad"])):
                    amono_ok = False
            for r in sub:
                rho, se = float(r["rho"]), float(r["se_mc"])
                dev = float(r["p_joint_mc"]) - float(r["p_indep"])          # 由基础列重算，不信派生列
                if rho == 0.0:
                    if abs(dev) > TOL_SE * se + 1e-9:
                        indep_ok = False
                elif not (math.copysign(1, dev) == math.copysign(1, rho) and abs(dev) > TOL_SE * se):
                    sign_ok = False
                err = abs(float(r["p_joint_mc"]) - float(r["p_joint_quad"]))  # 由基础列重算
                worst_mcq = max(worst_mcq, err)
                if err > TOL_SE * se + MC_QUAD_ABS:
                    mcq_ok = False
                L1, L2, U2, U1 = float(r["L1"]), float(r["L2"]), float(r["U2"]), float(r["U1"])
                tol = TOL_SE * se + 1e-9
                if not (L1 - 1e-9 <= L2 and L2 - tol <= float(r["p_joint_mc"]) <= U2 + tol and U2 <= U1 + 1e-9):
                    lp_ok = False
                worst_lp = max(worst_lp, U2 - L2)
                if abs(float(r["kendall_tau"]) - 2 / math.pi * math.asin(rho)) > 1e-9:
                    kend_ok = False
        crn = _read("surface_monotone_crn.csv")
        crn_ok = all(r["pass_4se"] == "True" for r in crn)
        V["h2_monotone_indep_streams_ok"] = mono_ok
        V["h2_monotone_crn_ok"] = crn_ok
        V["h2_monotone_crn_min_z"] = min(float(r["z"]) for r in crn)
        V["h2_analytic_monotone_ok"] = amono_ok
        V["h2_monotone_ok"], V["h2_sign_ok"], V["h2_indep_point_ok"] = (crn_ok and amono_ok), sign_ok, indep_ok
        V["h2_ok"] = V["h2_monotone_ok"] and sign_ok and indep_ok
        V["mc_quad_consistent"], V["worst_abs_err_mc_quad"] = mcq_ok, worst_mcq
        V["lp_band_contains_mc"], V["kendall_consistent"] = lp_ok, kend_ok
        # 独立值在 FH 区间中的位置
        V["indep_position_in_L1U1"] = fb["indep_position_in_interval"]
        # ---- H3 成对相关不识别联合概率：同成对 Pearson 相关下两族联合概率差 > 0.01；两族都落在成对 LP 带内
        sh = _read("shock_family.csv")
        diffs = [abs(float(r["diff_gauss_minus_shock"])) for r in sh]
        V["h3_max_abs_diff"] = max(diffs)
        V["h3_diff_gt_0.01"] = V["h3_max_abs_diff"] > 0.01
        inband = all(float(r["L2"]) - TOL_SE * float(r["se_mc"]) - 1e-9 <= float(r["p_joint_mc"]) <= float(r["U2"]) + TOL_SE * float(r["se_mc"]) + 1e-9 for r in sh)
        surf_p9 = [r for r in surf if abs(float(r["p"]) - 0.9) < 1e-12]
        inband_g = all(float(r["L2"]) - TOL_SE * float(r["se_mc"]) - 1e-9 <= float(r["p_joint_mc"]) <= float(r["U2"]) + TOL_SE * float(r["se_mc"]) + 1e-9 for r in surf_p9)
        V["h3_both_in_pair_band"] = inband and inband_g
        V["h3_ok"] = V["h3_diff_gt_0.01"] and V["h3_both_in_pair_band"]
        V["shock_closed_vs_mc_max_abs_err"] = max(float(r["abs_err_mc_closed"]) for r in sh)
        V["shock_closed_consistent"] = all(float(r["abs_err_mc_closed"]) <= TOL_SE * float(r["se_mc"]) + 1e-9 for r in sh)
        # ---- H4 S-A：弱边际条件的杠杆 M_1 > 典型条件 M_2 于所有 rho
        wa = _read("wl_hetero.csv")
        V["h4_ok"] = all(
            float(a["M_k_mc"]) - float(b["M_k_mc"]) > TOL_SE * math.hypot(float(a["M_k_se"]), float(b["M_k_se"]))
            for a, b in zip([r for r in wa if r["k"] == "1"], [r for r in wa if r["k"] == "2"]))
        V["h4_fd_consistent"] = all(abs(float(r["M_k_mc"]) - float(r["M_k_fd"])) <= TOL_SE * math.hypot(float(r["M_k_se"]), float(r["M_k_fd_se"])) + 0.01 for r in wa)
        V["h4_quad_consistent"] = all(abs(float(r["M_k_mc"]) - float(r["M_k_quad"])) <= TOL_SE * float(r["M_k_se"]) + 1e-6 for r in wa)
        # ---- H5 S-B：hub 不是杠杆点（M_hub < M_leaf 于所有 rho_h>0），且杠杆离散度随 rho_h 增大
        wb = _read("wl_hub.csv")
        hub = [r for r in wb if r["label"] == "hub"]; leaf = [r for r in wb if r["label"] == "leaf"]
        order_ok = all(float(h["M_k_mc"]) < float(l["M_k_mc"]) for h, l in zip(hub, leaf) if float(h["rho_h"]) > 0)
        V["h5_hub_lower_leverage_than_leaf"] = order_ok
        spreads = [float(l["M_k_mc"]) / float(h["M_k_mc"]) for h, l in zip(hub, leaf)]
        V["h5_spread_leaf_over_hub"] = spreads
        V["h5_spread_increases"] = all(y > x for x, y in zip(spreads[:-1], spreads[1:]))
        V["h5_fd_consistent"] = all(abs(float(r["M_k_mc"]) - float(r["M_k_fd"])) <= TOL_SE * math.hypot(float(r["M_k_se"]), float(r["M_k_fd_se"])) + 0.01 for r in wb)
        V["h5_quad_consistent"] = all(abs(float(r["M_k_mc"]) - float(r["M_k_quad"])) <= TOL_SE * float(r["M_k_se"]) + 1e-6 for r in wb)
        V["h5_ok"] = order_ok
        # ---- AR(1) 杠杆非均匀
        wc = _read("wl_ar1.csv")
        V["ar1_spread_max_over_min"] = {}
        V["ar1_genz_vs_mc_max_abs_err"] = 0.0
        for rho in RHO_AR:
            sub = [r for r in wc if abs(float(r["rho"]) - rho) < 1e-12]
            Ms = [float(r["M_k_mc"]) for r in sub]
            V["ar1_spread_max_over_min"][str(rho)] = max(Ms) / min(Ms)
            V["ar1_genz_vs_mc_max_abs_err"] = max(V["ar1_genz_vs_mc_max_abs_err"], abs(float(sub[0]["p_joint_mc"]) - float(sub[0]["p_joint_genz"])))
        V["ar1_genz_within_2e-3"] = V["ar1_genz_vs_mc_max_abs_err"] <= 2e-3
        Mg = [abs(float(r["M_k_mc"]) - float(r["M_k_genz"])) for r in wc if r["M_k_genz"] not in ("", "nan")]
        V["ar1_M_genz_vs_mc_max_abs_err"] = max(Mg) if Mg else None
        # ---- H6 必要性陈述：H1 ∧ H2 ∧ 最弱环节随结构变化（S-B 杠杆序 ≠ 对称 或 AR(1) 杠杆非均匀）
        V["structure_dependence_of_weakest_link"] = order_ok or any(v > 1.0 + 1e-6 for v in V["ar1_spread_max_over_min"].values())
        V["h6_necessity_ok"] = V["h1_ok"] and V["h2_ok"] and V["structure_dependence_of_weakest_link"]
        if V["h6_necessity_ok"]:
            V["verdict"] = "成立（在本实验设定下）"
        elif V["h1_ok"]:
            V["verdict"] = "部分成立（在本实验设定下）"
        else:
            V["verdict"] = "不成立"
        V["indep_bound_direction"] = ("正相关下独立值低估联合概率（P>0.9^9）；负相关下高估（P<0.9^9）；仅边际信息下联合概率不可识别，落在 [L1,U1]"
                                      if V["h2_ok"] else "见不一致登记")
        return V
    finally:
        OUT = old


# ---------------------------------------------------------------- SVG
def svg_header(w, h, title):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" font-family="Helvetica,Arial,sans-serif">'
            f'<rect width="{w}" height="{h}" fill="white"/><text x="12" y="20" font-size="15" font-weight="bold">{title}</text>')


def dev_color(d, vmax):
    # 蓝(负)–白(0)–红(正)
    x = max(-1.0, min(1.0, d / vmax))
    r = int(255 - 255 * max(0.0, -x)); g = int(255 - 255 * abs(x)); b = int(255 - 255 * max(0.0, x))
    return f"#{r:02x}{g:02x}{b:02x}"


def fig_surface(surf):
    cw, ch, x0, y0 = 74, 42, 110, 40
    w, h = x0 + cw * len(RHO_EQ) + 20, y0 + ch * len(P_GRID) + 70
    s = [svg_header(w, h, "A-7 图1 相关高斯族：联合概率对独立值 p^9 的偏离 P_joint − p^9（MC，N=2×10^6/格）")]
    vmax = max(abs(float(r["dev"])) for r in surf)
    for j, rho in enumerate(RHO_EQ):
        s.append(f'<text x="{x0 + j * cw + cw / 2}" y="{y0 - 8}" font-size="11" text-anchor="middle">ρ={rho}</text>')
    for i, p in enumerate(P_GRID):
        s.append(f'<text x="{x0 - 8}" y="{y0 + i * ch + ch / 2 + 4}" font-size="11" text-anchor="end">p={p}</text>')
        for j, rho in enumerate(RHO_EQ):
            r = [q for q in surf if abs(float(q["p"]) - p) < 1e-12 and abs(float(q["rho"]) - rho) < 1e-12][0]
            d = float(r["dev"])
            s.append(f'<rect x="{x0 + j * cw}" y="{y0 + i * ch}" width="{cw - 2}" height="{ch - 2}" fill="{dev_color(d, vmax)}" stroke="#888"/>')
            s.append(f'<text x="{x0 + j * cw + cw / 2}" y="{y0 + i * ch + ch / 2 + 4}" font-size="10" text-anchor="middle" fill="{"white" if abs(d / vmax) > 0.6 else "black"}">{d:+.3f}</text>')
    s.append(f'<text x="12" y="{h - 40}" font-size="11">格内数值 = P_joint − p^9；下方第二行 = P_joint（MC）。色标：蓝 负偏离（独立值高估）｜白 0｜红 正偏离（独立值低估）。vmax={vmax:.3f}</text>')
    for i, p in enumerate(P_GRID):
        s.append(f'<text x="{x0 - 8}" y="{y0 + i * ch + ch / 2 + 15}" font-size="8" text-anchor="end" fill="#444">{p}^9={p**9:.3f}</text>')
    for j, rho in enumerate(RHO_EQ):
        r = [q for q in surf if abs(float(q["p"]) - 0.9) < 1e-12 and abs(float(q["rho"]) - rho) < 1e-12][0]
        s.append(f'<text x="{x0 + j * cw + cw / 2}" y="{y0 + len(P_GRID) * ch + 14}" font-size="9" text-anchor="middle" fill="#444">{float(r["p_joint_mc"]):.3f}</text>')
    s.append("</svg>")
    open(os.path.join(OUT, "fig1_surface.svg"), "w", encoding="utf-8").write("\n".join(s))


def fig_p090(surf, shock):
    W, H = 820, 480
    x0, y0, x1, y1 = 70, 40, 780, 420
    s = [svg_header(W, H, "A-7 图2 p=0.9：联合概率 vs 失败指示成对 Pearson 相关（两族同轴）")]
    def X(r): return x0 + (r + 0.15) / 1.15 * (x1 - x0)
    def Y(v): return y1 - v * (y1 - y0)
    # 成对 LP 带（等相关族）
    sub = sorted([r for r in surf if abs(float(r["p"]) - 0.9) < 1e-12], key=lambda r: float(r["pearson_bin_corr"]))
    pts = " ".join(f"{X(float(r['pearson_bin_corr'])):.1f},{Y(float(r['U2'])):.1f}" for r in sub)
    pts += " " + " ".join(f"{X(float(r['pearson_bin_corr'])):.1f},{Y(float(r['L2'])):.1f}" for r in reversed(sub))
    s.append(f'<polygon points="{pts}" fill="#ffb366" fill-opacity="0.45" stroke="none"/>')
    # 轴
    s.append(f'<line x1="{x0}" y1="{y1}" x2="{x1}" y2="{y1}" stroke="black"/><line x1="{x0}" y1="{y0}" x2="{x0}" y2="{y1}" stroke="black"/>')
    for v in [0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0]:
        s.append(f'<line x1="{x0}" y1="{Y(v)}" x2="{x1}" y2="{Y(v)}" stroke="#eee"/><text x="{x0 - 6}" y="{Y(v) + 4}" font-size="10" text-anchor="end">{v:.1f}</text>')
    for r in [-0.1, 0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0]:
        s.append(f'<text x="{X(r)}" y="{y1 + 16}" font-size="10" text-anchor="middle">{r:.1f}</text>')
    s.append(f'<text x="{(x0 + x1) / 2}" y="{y1 + 36}" font-size="12" text-anchor="middle">成对 Pearson 相关 r（失败指示变量）</text>')
    s.append(f'<text x="16" y="{(y0 + y1) / 2}" font-size="12" transform="rotate(-90 16 {(y0 + y1) / 2})" text-anchor="middle">九条件联合概率 P(∩E)</text>')
    # 参考线
    for v, lab, col in [(0.1, "FH 下界 L1=0.1", "#0066cc"), (0.9, "FH 上界 U1=0.9", "#0066cc"), (0.9 ** 9, "独立值 0.9⁹=0.387", "#555")]:
        s.append(f'<line x1="{x0}" y1="{Y(v)}" x2="{x1}" y2="{Y(v)}" stroke="{col}" stroke-dasharray="6,4"/><text x="{x1 - 4}" y="{Y(v) - 4}" font-size="10" text-anchor="end" fill="{col}">{lab}</text>')
    # 等相关高斯族（quad 线 + MC 点与误差棒）
    s.append(f'<polyline points="{" ".join(f"{X(float(r["pearson_bin_corr"])):.1f},{Y(float(r["p_joint_quad"])):.1f}" for r in sub)}" fill="none" stroke="#cc0000" stroke-width="2"/>')
    for r in sub:
        x, y, e = X(float(r["pearson_bin_corr"])), Y(float(r["p_joint_mc"])), float(r["se_mc"]) * (y1 - y0)
        s.append(f'<line x1="{x:.1f}" y1="{y - e:.1f}" x2="{x:.1f}" y2="{y + e:.1f}" stroke="#cc0000"/><circle cx="{x:.1f}" cy="{y:.1f}" r="3.5" fill="#cc0000"/>')
    # 共因冲击族（闭式线 + MC 点）
    sh = sorted(shock, key=lambda r: float(r["pearson_bin_corr"]))
    s.append(f'<polyline points="{" ".join(f"{X(float(r["pearson_bin_corr"])):.1f},{Y(float(r["p_joint_closed"])):.1f}" for r in sh)}" fill="none" stroke="#009933" stroke-width="2" stroke-dasharray="3,3"/>')
    for r in sh:
        x, y = X(float(r["pearson_bin_corr"])), Y(float(r["p_joint_mc"]))
        s.append(f'<rect x="{x - 3:.1f}" y="{y - 3:.1f}" width="6" height="6" fill="#009933"/>')
    # 图例
    s.append(f'<line x1="{x0 + 10}" y1="{y0 + 10}" x2="{x0 + 40}" y2="{y0 + 10}" stroke="#cc0000" stroke-width="2"/><text x="{x0 + 46}" y="{y0 + 14}" font-size="11">F1 等相关高斯阈值族（线=1D 积分精确值，点=MC±SE）</text>')
    s.append(f'<line x1="{x0 + 10}" y1="{y0 + 28}" x2="{x0 + 40}" y2="{y0 + 28}" stroke="#009933" stroke-width="2" stroke-dasharray="3,3"/><text x="{x0 + 46}" y="{y0 + 32}" font-size="11">F2 共因冲击族（线=闭式 p⁹/(1−c)⁸，点=MC）</text>')
    s.append(f'<rect x="{x0 + 10}" y="{y0 + 40}" width="30" height="12" fill="#ffb366" fill-opacity="0.45"/><text x="{x0 + 46}" y="{y0 + 50}" font-size="11">成对信息下的精确 LP 界 [L2,U2]（F1 各 r 点，阴影）</text>')
    s.append(f'<text x="{x0 + 10}" y="{y0 + 70}" font-size="11" fill="#333">同一条竖线（同成对相关）上两族纵向距离 = 成对相关对联合概率的不可识别量</text>')
    s.append("</svg>")
    open(os.path.join(OUT, "fig2_p090.svg"), "w", encoding="utf-8").write("\n".join(s))


def fig_weakest(wa, wb):
    W, H = 900, 420
    s = [svg_header(W, H, "A-7 图3 最弱环节：Birnbaum 杠杆 M_k = ∂P_joint/∂p_k 随相关强度的变化（MC，误差棒=±SE）")]
    def panel(px0, rows_a, rows_b, la, lb, xr, ttl, xmax=1.0):
        x0, y0, x1, y1 = px0, 60, px0 + 380, 380
        def X(r): return x0 + r / xmax * (x1 - x0)
        def Y(v): return y1 - v * (y1 - y0)
        s.append(f'<text x="{(x0 + x1) / 2}" y="{y0 - 36}" font-size="12" font-weight="bold" text-anchor="middle">{ttl}</text>')
        for v in [0, 0.2, 0.4, 0.6, 0.8, 1.0]:
            s.append(f'<line x1="{x0}" y1="{Y(v)}" x2="{x1}" y2="{Y(v)}" stroke="#eee"/><text x="{x0 - 6}" y="{Y(v) + 4}" font-size="10" text-anchor="end">{v:.1f}</text>')
        for r in xr:
            s.append(f'<text x="{X(r)}" y="{y1 + 16}" font-size="10" text-anchor="middle">{r:.1f}</text>')
        s.append(f'<line x1="{x0}" y1="{y1}" x2="{x1}" y2="{y1}" stroke="black"/><line x1="{x0}" y1="{y0}" x2="{x0}" y2="{y1}" stroke="black"/>')
        s.append(f'<text x="{(x0 + x1) / 2}" y="{y1 + 34}" font-size="11" text-anchor="middle">相关强度 ρ</text>')
        for rows, col, lab in [(rows_a, "#cc0000", la), (rows_b, "#0044cc", lb)]:
            s.append(f'<polyline points="{" ".join(f"{X(float(r["rho"])):.1f},{Y(float(r["M"])):.1f}" for r in rows)}" fill="none" stroke="{col}" stroke-width="2"/>')
            for r in rows:
                x, y, e = X(float(r["rho"])), Y(float(r["M"])), float(r["se"]) * (y1 - y0)
                s.append(f'<line x1="{x:.1f}" y1="{y - e:.1f}" x2="{x:.1f}" y2="{y + e:.1f}" stroke="{col}"/><circle cx="{x:.1f}" cy="{y:.1f}" r="3.5" fill="{col}"/>')
            s.append(f'<text x="{x1 - 4}" y="{y0 + 12 if col == "#cc0000" else y0 + 26}" font-size="11" text-anchor="end" fill="{col}">{lab}</text>')
    ha = sorted([r for r in wa if r["k"] == "1"], key=lambda r: float(r["rho"]))
    hb = sorted([r for r in wa if r["k"] == "2"], key=lambda r: float(r["rho"]))
    A = [dict(rho=r["rho"], M=float(r["M_k_mc"]), se=float(r["M_k_se"])) for r in ha]
    B = [dict(rho=r["rho"], M=float(r["M_k_mc"]), se=float(r["M_k_se"])) for r in hb]
    panel(70, A, B, "k=1 弱边际 p₁=0.7", "k=2 典型 p=0.9", RHO_WL, "S-A 异质边际（等相关）")
    hh = sorted([r for r in wb if r["label"] == "hub"], key=lambda r: float(r["rho_h"]))
    hl = sorted([r for r in wb if r["label"] == "leaf"], key=lambda r: float(r["rho_h"]))
    A = [dict(rho=r["rho_h"], M=float(r["M_k_mc"]), se=float(r["M_k_se"])) for r in hh]
    B = [dict(rho=r["rho_h"], M=float(r["M_k_mc"]), se=float(r["M_k_se"])) for r in hl]
    panel(490, A, B, "hub（公共因子本体）", "leaf（辐条条件）", RHO_WL, "S-B 共因枢纽结构（边际全 0.9；hub–辐条 ρ_h，辐条间 ρ_h²）")
    s.append("</svg>")
    open(os.path.join(OUT, "fig3_weakest.svg"), "w", encoding="utf-8").write("\n".join(s))


def fig_ar1(wc):
    W, H = 760, 380
    x0, y0, x1, y1 = 70, 50, 720, 330
    s = [svg_header(W, H, "A-7 图4 S-C AR(1) 相关：各条件位置的杠杆 M_k（边际全 0.9）")]
    bw = (x1 - x0) / 9
    def Y(v): return y1 - v / 1.2 * (y1 - y0)
    for v in [0, 0.3, 0.6, 0.9, 1.2]:
        s.append(f'<line x1="{x0}" y1="{Y(v)}" x2="{x1}" y2="{Y(v)}" stroke="#eee"/><text x="{x0 - 6}" y="{Y(v) + 4}" font-size="10" text-anchor="end">{v:.1f}</text>')
    cols = {"0.2": "#88bbff", "0.5": "#4477cc", "0.8": "#224499", "0.95": "#112255"}
    for rho, col in cols.items():
        sub = sorted([r for r in wc if abs(float(r["rho"]) - float(rho)) < 1e-12], key=lambda r: int(r["k"]))
        for r in sub:
            k = int(r["k"]); x = x0 + (k - 1) * bw + bw * (0.1 + 0.22 * list(cols).index(rho)); wd = bw * 0.2
            v = float(r["M_k_mc"]); e = float(r["M_k_se"]) * (y1 - y0) / 1.2
            s.append(f'<rect x="{x:.1f}" y="{Y(v):.1f}" width="{wd:.1f}" height="{y1 - Y(v):.1f}" fill="{col}"/>')
            s.append(f'<line x1="{x + wd / 2:.1f}" y1="{Y(v) - e:.1f}" x2="{x + wd / 2:.1f}" y2="{Y(v) + e:.1f}" stroke="black"/>')
            s.append(f'<text x="{x + wd / 2:.1f}" y="{Y(v) - 4:.1f}" font-size="8" text-anchor="middle">{v:.3f}</text>')
    for k in range(1, 10):
        s.append(f'<text x="{x0 + (k - 1) * bw + bw / 2:.1f}" y="{y1 + 16}" font-size="11" text-anchor="middle">k={k}</text>')
    s.append(f'<text x="{(x0 + x1) / 2}" y="{y1 + 34}" font-size="11" text-anchor="middle">条件位置 k（AR(1) 相关 ρ^|i−j|）</text>')
    lx = x0 + 10
    for rho, col in cols.items():
        s.append(f'<rect x="{lx}" y="{y0 - 30}" width="12" height="12" fill="{col}"/><text x="{lx + 16}" y="{y0 - 20}" font-size="10">ρ={rho}</text>'); lx += 90
    s.append("</svg>")
    open(os.path.join(OUT, "fig4_ar1.svg"), "w", encoding="utf-8").write("\n".join(s))


# ---------------------------------------------------------------- main
def main():
    fb = part_frechet()
    surf = part_surface()
    part_monotone_crn()
    shock = part_shock()
    wa = part_wl_hetero()
    wb = part_wl_hub()
    wd = part_wl_hub_weak()
    wc = part_wl_ar1()
    fig_surface(surf); fig_p090(surf, shock); fig_weakest(wa, wb); fig_ar1(wc)
    total = time.time() - T0
    TIMING["total"] = total
    json.dump(dict(seed=SEED, n_samples_per_cell=N, n_conditions=9, python=sys.version.split()[0], numpy=np.__version__,
                   timing_sec=TIMING, p_grid=P_GRID, rho_eq=RHO_EQ, rho_wl=RHO_WL, rho_hub=RHO_HUB, shock_c=SHOCK_C, rho_ar=RHO_AR,
                   weak_p=WEAK_P, weak_leaf_p=WEAK_LEAF_P, tol_se=TOL_SE, mc_quad_abs=MC_QUAD_ABS, h_fd=H_FD),
              open(os.path.join(OUT, "summary.json"), "w"), indent=1, ensure_ascii=False)
    V = compute_verdict(OUT)
    json.dump(V, open(os.path.join(OUT, "verdict.json"), "w"), indent=1, ensure_ascii=False)
    print(json.dumps(V, indent=1, ensure_ascii=False))
    print(f"TOTAL {total:.1f}s", TIMING)


if __name__ == "__main__":
    main()
