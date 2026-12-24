#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
A-12 违规注入标定仿真（盘点条目 X37）——仿真脚本（单进程、向量化、线程钉 1）

预登记（运行前写定；全部为「实验假设，非论文既定」，论文给定者标 [论文]）：
E1 单元流：每单元潜在状态 ∈ {合规} ∪ {偏离类型 T1..T5}；部署流 N 单元，偏离基础率 λ_D，类型条件权重 w
   （注册类型 T1–T3 合计份额 1−u，均分；未注册类型 T4–T5 合计份额 u，均分）。
E2 登记器：对类型 Tk 的偏离单元以灵敏度 s_k 登记（漏检率 1−s_k）；对合规单元以误报率 f 登记。
   s_{1..3} = p_r·(0.8,1.0,1.2)，s_{4,5} = ρ·p_r·(0.9,1.1)。ρ<1 = 未注册类型检出更差（论文「系统性高估」方向）。
E3 注入实验：注入 n_inj 个**已知**偏离单元，按注册类型配额分层（T1:T2:T3 ≈ 1:1:1），
   观测「登记比例」p̂ = 登记数/注入数（[论文] 口径：注入已知偏离流、观测登记比例）。
   可选对照流：n_ctrl = n_inj 个合规单元，f̂ = 对照登记数/n_ctrl（本实验自加，论文修复三件 (i) 未列）。
E4 估计量：Est-A（[论文] 字面）λ̂_D = λ̂_D^obs / p̂；Est-B（自加扩展）λ̂_D = (λ̂_D^obs − f̂)/(p̂ − f̂)。
E5 序数带判定：LCB(λ̂_D) < λ̄ ⇒ 判「低于阈值」（失败关闭方向）。λ̄ = 0.14 [论文数值例]。
   false-closure = P(判低于 | λ_D>λ̄)，false-open = P(判不低于 | λ_D<λ̄)。
E6 置信区间：A 用对数域 delta 法；naive＝只含 λ̂_D^obs 抽样误差；chain＝显式加入 p̂ 误差链（[论文]「其误差链显式进入置信区间」）。
E7 容差：TOL_REL = 0.125 = 0.02/0.16（论文序数带 margin 0.02 [论文例] ÷ λ_D = λ̄+margin；该推导为本实验假设）。α = 0.05。
E8 样本量曲线：精确二项覆盖 P(|p̂−p|≤ε) ≥ 1−α 的最小 n（p̂ ~ Binom(n, p_inj)/n）。
E9 种子 SEED = 20261223；每格 MC 重复数 R1 = 20000（阶段 1）、R2 = 10000（阶段 2）。
"""
import os
for _k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[_k] = "1"
import json, time, math, itertools, csv, sys
import numpy as np
from scipy.stats import binom

HERE = os.path.dirname(os.path.abspath(__file__))
SEED = 20261223
LAMBAR = 0.14
Z95 = 1.959963984540054
TOL_REL = 0.125
S_REG_MULT = np.array([0.8, 1.0, 1.2])
S_UNREG_MULT = np.array([0.9, 1.1])

P_R = [0.3, 0.5, 0.7]
RHOS = [1.0, 0.75, 0.5, 0.25, 0.1]
US = [0.0, 0.1, 0.2, 0.3, 0.5]
N_INJ = [100, 1000, 10000, 100000]
LAMS = [0.0, 0.05, 0.12, 0.16, 0.30]
FS = [0.0, 0.01, 0.10]
NS = [2000, 20000, 200000]
RHO2 = [1.0, 0.5, 0.25]
U2 = [0.0, 0.3]
R1, R2 = 20000, 10000


def quotas(n, K=3):
    q = n // K
    return np.array([q] * (K - 1) + [n - q * (K - 1)], dtype=np.int64)


def sensitivities(p_r, rho, swap=False):
    """swap=True 仅用于变异自证 M1（把 ρ 施加到注册类型而非未注册类型）。"""
    if not swap:
        return np.concatenate([p_r * S_REG_MULT, rho * p_r * S_UNREG_MULT])
    return np.concatenate([rho * p_r * S_REG_MULT, p_r * S_UNREG_MULT])


def weights(u):
    return np.concatenate([np.full(3, (1 - u) / 3), np.full(2, u / 2)])


def p_eff_of(s, u):
    return float(weights(u) @ s)


def phat_sd_exact(nk, s):
    return float(np.sqrt((nk * s * (1 - s)).sum()) / nk.sum())


def cf_lambda(p_inj, rho, u, lam, f, n_inj):
    """Est-A 均值的闭式（含比值估计量一阶项）；返回 (abs, rel, p_eff)。"""
    p_eff = p_inj * (1 - u) + rho * p_inj * u
    num = p_eff * lam + f * (1 - lam)
    ratio = 1 + (1 - p_inj) / (p_inj * n_inj)
    m = num / p_inj * ratio
    rel = (m / lam - 1) if lam > 0 else float("nan")
    return m, rel, p_eff


def run_cell_phat(R, n_inj, s, rng, mut=None):
    n_draw = n_inj * n_inj if mut == "n_inj_sq" else n_inj
    nk = quotas(n_draw)
    k = rng.binomial(nk, s[:3], size=(R, 3)).sum(axis=1)
    return k / n_draw, float(nk @ s[:3]) / n_draw


def run_cell_lambda(R, N, lam, f, w, s, n_inj, n_ctrl, rng, mut=None):
    n_viol = rng.binomial(N, lam, size=R)
    n_k = rng.multinomial(n_viol, w)
    flagged = rng.binomial(n_k, s).sum(axis=1)
    if mut == "fp_on_viol":
        fp = rng.binomial(n_viol, f, size=R)
    else:
        fp = rng.binomial(N - n_viol, f, size=R)
    obs = (flagged + fp) / N
    n_draw = n_inj * n_inj if mut == "n_inj_sq" else n_inj
    nk = quotas(n_draw)
    k_inj = rng.binomial(nk, s[:3], size=(R, 3)).sum(axis=1)
    phat = k_inj / n_draw
    k_ctrl = rng.binomial(n_ctrl, f, size=R)
    fhat = k_ctrl / n_ctrl
    lamA = obs * phat if mut == "mul" else obs / phat
    den = phat - fhat
    ok = den > 0
    lamB = np.where(ok, (obs - fhat) / np.where(ok, den, 1.0), np.nan)
    return dict(obs=obs, phat=phat, fhat=fhat, lamA=lamA, lamB=lamB, p_inj=float(nk @ s[:3]) / n_draw)


def _nanmean(x):
    x = x[np.isfinite(x)]
    return float(x.mean()) if x.size else float("nan")


def _nanmedian(x):
    x = x[np.isfinite(x)]
    return float(np.median(x)) if x.size else float("nan")


def _nanquantile(x, q):
    x = x[np.isfinite(x)]
    return float(np.quantile(x, q)) if x.size else float("nan")


def metrics_lambda(d, N, lam, n_inj, n_ctrl, mut=None):
    obs, phat, fhat, lamA, lamB = d["obs"], d["phat"], d["fhat"], d["lamA"], d["lamB"]
    v_obs = obs * (1 - obs) / N
    with np.errstate(all="ignore"):
        # obs=0 ⇒ λ̂=0、LCB=0（判「低于」）；UCB 无定义（nan）
        se_log_naive = np.where(obs > 0, np.sqrt(v_obs) / np.where(obs > 0, obs, 1.0), np.inf)
        se_log_chain = np.where(obs > 0, np.sqrt(v_obs / np.where(obs > 0, obs, 1.0) ** 2 + (1 - phat) / (phat * n_inj)), np.inf)
        den = phat - fhat
        g_obs, g_p, g_f = 1 / den, -(obs - fhat) / den ** 2, (obs - phat) / den ** 2
        varB = g_obs ** 2 * v_obs + g_p ** 2 * phat * (1 - phat) / n_inj + g_f ** 2 * fhat * (1 - fhat) / n_ctrl
        seB = np.sqrt(varB)
        L = dict(
            An=(lamA * np.exp(-Z95 * se_log_naive), lamA * np.exp(Z95 * se_log_naive)),
            Ac=(lamA * np.exp(-Z95 * se_log_chain), lamA * np.exp(Z95 * se_log_chain)),
            B=(lamB - Z95 * seB, lamB + Z95 * seB),
        )
    out = dict(mean_obs=_nanmean(obs), mean_phat=_nanmean(phat), mean_fhat=_nanmean(fhat),
               mean_A=_nanmean(lamA), sd_A=float(np.nanstd(lamA)), med_A=_nanmedian(lamA),
               q05_A=_nanquantile(lamA, 0.05), q95_A=_nanquantile(lamA, 0.95),
               mean_B=_nanmean(lamB), med_B=_nanmedian(lamB), nan_B=int((~np.isfinite(lamB)).sum()))
    out["bias_A"] = out["mean_A"] - lam
    out["rel_A"] = out["bias_A"] / lam if lam > 0 else float("nan")
    out["bias_B"] = out["mean_B"] - lam
    out["rmse_A"] = float(np.sqrt(_nanmean((lamA - lam) ** 2)))
    out["rmse_B"] = float(np.sqrt(_nanmean((lamB - lam) ** 2)))
    for key, (lo, hi) in L.items():
        cov = (lo <= lam) & (lam <= hi)
        out["cov_" + key] = _nanmean(np.where(np.isfinite(lo) & np.isfinite(hi), cov, np.nan).astype(float))
        below = lo < LAMBAR
        if mut == "rule_inv" and key == "Ac":
            below = ~below
        out["below_" + key] = below
    for key in ("An", "Ac", "B"):
        b = out.pop("below_" + key)
        out["fc_" + key] = float(b.mean()) if lam > LAMBAR else float("nan")
        out["fo_" + key] = float((~b).mean()) if lam < LAMBAR else float("nan")
    return out


def write_csv(path, rows):
    keys = []
    for r in rows:
        for k in r:
            if k not in keys:
                keys.append(k)
    with open(path, "w", newline="") as fh:
        wr = csv.DictWriter(fh, fieldnames=keys)
        wr.writeheader()
        for r in rows:
            wr.writerow({k: (f"{v:.10g}" if isinstance(v, (float, np.floating)) else v) for k, v in r.items()})


def ckpt(stage, t0, extra=None):
    d = dict(stage=stage, elapsed_s=round(time.time() - t0, 2), time=time.strftime("%Y-%m-%d %H:%M:%S"))
    if extra:
        d.update(extra)
    with open(os.path.join(HERE, "ckpt.json"), "w") as fh:
        json.dump(d, fh, indent=1)


def main():
    t0 = time.time()
    ss = np.random.SeedSequence(SEED)
    sp = ss.spawn(6)
    rng = [np.random.default_rng(x) for x in sp]
    params = dict(SEED=SEED, seed_sequence_children=["stage1", "stage2", "stage4", "unitlevel", "mc_s3", "spare"],
                  R1=R1, R2=R2, LAMBAR=LAMBAR, TOL_REL=TOL_REL, alpha=0.05, Z95=Z95,
                  P_R=P_R, RHOS=RHOS, US=US, N_INJ=N_INJ, LAMS=LAMS, FS=FS, NS=NS, RHO2=RHO2, U2=U2,
                  S_REG_MULT=S_REG_MULT.tolist(), S_UNREG_MULT=S_UNREG_MULT.tolist(), n_ctrl_rule="n_ctrl = n_inj",
                  S3=dict(P=[0.1, 0.3, 0.5, 0.67, 0.9], EPS=[0.01, 0.02, 0.05, 0.10], TAU=[0.125, 0.05, 0.02],
                          N_MAX=10_000_000))
    with open(os.path.join(HERE, "params.json"), "w") as fh:
        json.dump(params, fh, indent=1, ensure_ascii=False)

    # ---------- 阶段 1：p̂ 标定误差（注入流 vs 部署有效检出率 p_eff） ----------
    rows = []
    for p_r, rho, u, n_inj in itertools.product(P_R, RHOS, US, N_INJ):
        s = sensitivities(p_r, rho)
        phat, p_inj = run_cell_phat(R1, n_inj, s, rng[0])
        p_eff = p_eff_of(s, u)
        cf_bias = p_inj - p_eff
        b = phat - p_eff
        se = phat_sd_exact(quotas(n_inj), s[:3])
        half = Z95 * np.sqrt(phat * (1 - phat) / n_inj)
        r = dict(p_r=p_r, rho=rho, u=u, n_inj=n_inj, R=R1, p_inj=p_inj, p_eff=p_eff,
                 mean_phat=float(phat.mean()), sd_phat=float(phat.std()), sd_theory_strat=se,
                 sd_theory_iid=math.sqrt(p_inj * (1 - p_inj) / n_inj),
                 bias_eff=float(b.mean()), cf_bias_eff=cf_bias, se_mc=float(b.std() / math.sqrt(R1)),
                 rel_bias_eff=float(b.mean()) / p_eff, rmse_eff=float(np.sqrt((b ** 2).mean())),
                 within_tol=float((np.abs(b) <= TOL_REL * p_eff).mean()),
                 cov95_eff=float(((phat - half <= p_eff) & (p_eff <= phat + half)).mean()),
                 cov95_inj=float(((phat - half <= p_inj) & (p_inj <= phat + half)).mean()))
        rows.append(r)
    write_csv(os.path.join(HERE, "stage1_phat.csv"), rows)
    ckpt("stage1_done", t0, dict(cells=len(rows)))

    # ---------- 阶段 2：端到端 λ̂_D（含误报、误差链、序数带判定） ----------
    rows = []
    for lam, f, p_r, rho, u, N, n_inj in itertools.product(LAMS, FS, P_R, RHO2, U2, NS, N_INJ):
        s = sensitivities(p_r, rho)
        w = weights(u)
        d = run_cell_lambda(R2, N, lam, f, w, s, n_inj, n_inj, rng[1])
        m = metrics_lambda(d, N, lam, n_inj, n_inj)
        cf_abs, cf_rel, p_eff = cf_lambda(d["p_inj"], rho, u, lam, f, n_inj)
        asym = (p_eff * lam + f * (1 - lam)) / d["p_inj"]
        r = dict(lam=lam, f=f, p_r=p_r, rho=rho, u=u, N=N, n_inj=n_inj, R=R2, p_inj=d["p_inj"], p_eff=p_eff,
                 cf_mean_A=cf_abs, cf_rel_A=cf_rel, asym_mean_A=asym,
                 asym_rel_A=(asym / lam - 1) if lam > 0 else float("nan"),
                 extrap_rel=-(p_eff / d["p_inj"] - 1), floor_f_over_p=f / d["p_inj"],
                 mean_uncorr=m["mean_obs"], rel_uncorr=(m["mean_obs"] / lam - 1) if lam > 0 else float("nan"))
        r.update(m)
        r["se_mc_A"] = m["sd_A"] / math.sqrt(R2)
        rows.append(r)
    write_csv(os.path.join(HERE, "stage2_lambda.csv"), rows)
    ckpt("stage2_done", t0, dict(cells=len(rows)))

    # ---------- 阶段 3：精确二项样本量曲线 + 外推修正曲线 ----------
    P3, EPS3, TAU3 = params["S3"]["P"], params["S3"]["EPS"], params["S3"]["TAU"]
    N_MAX = params["S3"]["N_MAX"]

    def coverage_exact(n, p_binom, lo, hi):
        k_hi = np.floor(hi * n + 1e-9)
        k_lo = np.ceil(lo * n - 1e-9)
        if k_lo > k_hi:
            return 0.0
        return float(binom.cdf(k_hi, n, p_binom) - (binom.cdf(k_lo - 1, n, p_binom) if k_lo > 0 else 0.0))

    def n_min(p_binom, lo, hi, target=0.95, nmax=N_MAX):
        if lo >= p_binom or hi <= p_binom:
            return None  # 渐近不可达
        n = 10
        while n <= nmax:
            if coverage_exact(n, p_binom, lo, hi) >= target:
                # 向下线扫找最小 n
                m = n
                while m > 10 and coverage_exact(m - 1, p_binom, lo, hi) >= target:
                    m -= 1
                return m
            n = int(n * 1.5) + 1
        return None

    rows = []
    for p in P3:
        for eps in EPS3:
            nm = n_min(p, p - eps, p + eps)
            wald = math.ceil(Z95 ** 2 * p * (1 - p) / eps ** 2)
            rows.append(dict(kind="abs", p=p, eps=eps, tau=float("nan"), n_min=nm if nm else -1,
                             n_min_inf=nm is None, n_wald=wald,
                             cov_at_nmin=coverage_exact(nm, p, p - eps, p + eps) if nm else float("nan"),
                             cov_at_half=coverage_exact(max(nm // 2, 1), p, p - eps, p + eps) if nm else float("nan")))
        for tau in TAU3:
            nm = n_min(p, p * (1 - tau), p * (1 + tau))
            rows.append(dict(kind="rel", p=p, eps=float("nan"), tau=tau, n_min=nm if nm else -1,
                             n_min_inf=nm is None, n_wald=math.ceil(Z95 ** 2 * (1 - p) / (p * tau ** 2)),
                             cov_at_nmin=coverage_exact(nm, p, p * (1 - tau), p * (1 + tau)) if nm else float("nan"),
                             cov_at_half=coverage_exact(max(nm // 2, 1), p, p * (1 - tau), p * (1 + tau)) if nm else float("nan")))
    # 外推修正曲线：p̂ ~ Binom(n, p_r=0.5)，目标 |p̂ − p_eff| ≤ ε
    for u, rho in itertools.product(US, RHOS):
        s = sensitivities(0.5, rho)
        p_eff = p_eff_of(s, u)
        b = 0.5 - p_eff
        for eps in (0.05, 0.02):
            nm = n_min(0.5, p_eff - eps, p_eff + eps)
            rows.append(dict(kind="ext_abs", p=0.5, eps=eps, tau=float("nan"), u=u, rho=rho, p_eff=p_eff,
                             asym_bias=b, attainable=nm is not None, n_min=nm if nm else -1, n_min_inf=nm is None,
                             n_wald=math.ceil(Z95 ** 2 * 0.25 / eps ** 2),
                             cov_at_nmin=coverage_exact(nm, 0.5, p_eff - eps, p_eff + eps) if nm else float("nan"),
                             cov_at_half=coverage_exact(max(nm // 2, 1), 0.5, p_eff - eps, p_eff + eps) if nm else float("nan")))
        for tau in (0.125,):
            nm = n_min(0.5, p_eff * (1 - tau), p_eff * (1 + tau))
            rows.append(dict(kind="ext_rel", p=0.5, eps=float("nan"), tau=tau, u=u, rho=rho, p_eff=p_eff,
                             asym_bias=b, attainable=nm is not None, n_min=nm if nm else -1, n_min_inf=nm is None,
                             n_wald=math.ceil(Z95 ** 2 * (1 - 0.5) / (0.5 * tau ** 2)),
                             cov_at_nmin=coverage_exact(nm, 0.5, p_eff * (1 - tau), p_eff * (1 + tau)) if nm else float("nan"),
                             cov_at_half=coverage_exact(max(nm // 2, 1), 0.5, p_eff * (1 - tau), p_eff * (1 + tau)) if nm else float("nan")))
    write_csv(os.path.join(HERE, "stage3_samplesize.csv"), rows)
    # MC 抽检：绝对 ε 曲线在 n_min 处的覆盖（R=10000）
    mc = []
    for r in rows:
        if r["kind"] != "abs" or r["n_min_inf"]:
            continue
        n = int(r["n_min"])
        if n > 200000:
            continue
        k = rng[4].binomial(n, r["p"], size=10000)
        cov = float((np.abs(k / n - r["p"]) <= r["eps"]).mean())
        mc.append(dict(p=r["p"], eps=r["eps"], n_min=n, cov_exact=r["cov_at_nmin"], cov_mc=cov, R=10000))
    write_csv(os.path.join(HERE, "stage3_mc_check.csv"), mc)
    ckpt("stage3_done", t0, dict(rows=len(rows), mc_checks=len(mc)))

    # ---------- 阶段 4：注册类型内部「注入配额 ≠ 部署类型构成」 ----------
    SKEWS = {"uniform": [1 / 3, 1 / 3, 1 / 3], "skew_hi": [0.6, 0.3, 0.1], "skew_lo": [0.1, 0.3, 0.6]}
    rows = []
    for p_r, (name, sk), n_inj in itertools.product(P_R, SKEWS.items(), N_INJ):
        s = sensitivities(p_r, 1.0)
        phat, p_inj = run_cell_phat(R1, n_inj, s, rng[2])
        w = weights(0.0)
        w[:3] = sk
        p_eff = float(w @ s)
        b = phat - p_eff
        rows.append(dict(p_r=p_r, skew=name, n_inj=n_inj, R=R1, p_inj=p_inj, p_eff=p_eff, mean_phat=float(phat.mean()),
                         bias_eff=float(b.mean()), cf_bias_eff=p_inj - p_eff, rel_bias_eff=float(b.mean()) / p_eff,
                         cf_rel_bias_eff=(p_inj - p_eff) / p_eff, se_mc=float(b.std() / math.sqrt(R1)),
                         within_tol=float((np.abs(b) <= TOL_REL * p_eff).mean())))
    write_csv(os.path.join(HERE, "stage4_mix.csv"), rows)
    ckpt("stage4_done", t0, dict(cells=len(rows)))

    # ---------- 逐单元 Bernoulli 核对（与二项归约实现对照） ----------
    lam, f, p_r, rho, u, N, n_inj = 0.14, 0.01, 0.5, 0.5, 0.3, 10000, 1000
    s = sensitivities(p_r, rho); w = weights(u)
    Rul = 400
    obs_ul = np.empty(Rul)
    for r in range(Rul):
        pw = np.concatenate([w * lam, [1 - lam]])
        pw = pw / pw.sum()
        st = rng[3].choice(5 + 1, size=N, p=pw)  # 0..4 类型，5 合规
        pflag = np.where(st <= 4, s[np.minimum(st, 4)], f)
        y = rng[3].random(N) < pflag
        obs_ul[r] = y.mean()
    d = run_cell_lambda(10000, N, lam, f, w, s, n_inj, n_inj, rng[3])
    rows = [dict(mode="unit_level", mean_obs=float(obs_ul.mean()), sd_obs=float(obs_ul.std(ddof=1)), R=Rul),
           dict(mode="binomial_reduced", mean_obs=float(d["obs"].mean()), sd_obs=float(d["obs"].std(ddof=1)), R=10000),
           dict(mode="closed_form", mean_obs=float(p_eff_of(s, u) * lam + f * (1 - lam)),
                sd_obs=math.sqrt(p_eff_of(s, u) * lam + f * (1 - lam)) / math.sqrt(N), R=0)]
    write_csv(os.path.join(HERE, "unitlevel_check.csv"), rows)

    tm = dict(total_s=round(time.time() - t0, 2), python=sys.version.split()[0], numpy=np.__version__,
              scipy=__import__("scipy").__version__, threads=os.environ["OMP_NUM_THREADS"],
              finish=time.strftime("%Y-%m-%d %H:%M:%S"))
    with open(os.path.join(HERE, "time.json"), "w") as fh:
        json.dump(tm, fh, indent=1)
    ckpt("all_done", t0)
    print(json.dumps(tm, indent=1))


if __name__ == "__main__":
    main()
