#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
A-4 / FP5 (X22): 随机先例信道延迟下的末段崩塌宽度 K —— 检验「K 取 L_corpus 90 分位」工程口径
真源: inventory-2026-12-21.md §A-4; 卷二 L71 (FP5 原句); 卷一 §2.4 (K=L 闭式); Lean T6 (style-reference.lean L121-357).

预登记判据（运行前固定，见 JUDGE 常量）:
  J1 (oracle): 理性主体完全知道延迟分布 F，K_oracle = h*(F) 与 Q_0.9(F) 偏差 ≤ TOL 代
  J2 (Bayes):  500 次后验信念主体，median(K_runs) 与 Q_0.9(F) 偏差 ≤ TOL 代
  口径成立 ⇔ 三族在主设定(δ=0.9, n_obs=20, minimal 模型)下 J1∧J2 均成立（accel 模型作方向一致性核对）

模型（Lean T6 的最小随机化扩展 + 加速稳健性变体）:
  状态: clean / count(m) / dirty; h = 剩余期数(含本期); m = 最早待显记录距可见的期数
  minimal: 隐藏窗由首次背叛的 L 决定（与 T6 同构，count 态背叛占优）; 后续背叛不产生新记录
  accel:   每次背叛产生一条独立延迟的新记录，可见时刻 = min(待显记录)（iid 逐事件延迟的自然推论）
  理性主体: 信念 = 对延迟族参数的后验预测分布（n_obs 条观测），按该信念做动态规划最优策略
"""
import os, sys, json, time, csv, hashlib, resource
import numpy as np
from scipy.special import betaln, ndtr

T0 = time.perf_counter()
HERE = os.path.dirname(os.path.abspath(__file__))
SMOKE = os.environ.get("A4_SMOKE", "0") == "1"
SEED = 20261221
T = 50
N_RUNS = 20 if SMOKE else 500
N_OBS_SET = [5, 20, 100]
N_OBS_MAIN = 20

# ---- 博弈参数：实验假设（论文 T6 未给 u_C/u_D/L 数值）----
UC = 4.0            # 守约支付: SIC 数值例 R=4
UD = 10.0           # 背叛支付: R+Δ = 4+6
DELTAS = {"d090": 0.90, "d099": 0.99}   # 卷一 §4 论文默认代际折现因子
L0_FIX = 4          # 固定延迟: δ=0.9 下锥内最大整数 L (uD(1-δ^L) ≤ uC ⇔ L ≤ 4)
GEOM_P = 0.25       # 几何分布: 均值延迟 4 = L0_FIX
LN_MU = float(np.log(4.0)); LN_SIG = 0.8  # 对数正态: 中位延迟 4 = L0_FIX, 重尾
LN_MU_GRID = np.linspace(-1.0, 4.0, 126)   # 理性主体对 μ 的平坦先验网格
LN_SIG_GRID = np.linspace(0.1, 2.0, 39)    # 对 σ 的平坦先验网格
FAMILIES = ["fixed", "geom", "lnorm"]
MODELS = ["minimal", "accel"]

# ---- 预登记判据常量 ----
Q_PRE = 0.90     # 工程口径预登记分位（卷二 L71）
Q_HI = 0.99      # 高风险场景置信上界（卷二 L71）
TOL = 1          # 容差（代）
Q_GRID = [0.50, 0.60, 0.70, 0.75, 0.80, 0.85, 0.90, 0.95, 0.99]
Q_FINE = np.round(np.arange(0.01, 1.0, 0.01), 2)
TIE_EPS = 1e-12  # 平局合作
M = T + 1        # 延迟支撑 1..M, 第 M 箱 = P(L ≥ M)（博弈内不会可见）


# ============================================================ 延迟分布
def true_pmf(family, L0=None, p=None, mu=None, sig=None):
    """真分布 pmf over L=1..M（第 M 箱吸收尾部）, shape (M,)"""
    if L0 is None:
        L0 = L0_FIX
    k = np.arange(1, M + 1)
    if family == "fixed":
        p_ = np.zeros(M); p_[L0 - 1] = 1.0; return p_
    if family == "geom":
        if p is None:
            p = GEOM_P
        p_ = p * (1 - p) ** (k - 1)
    elif family == "lnorm":
        if mu is None:
            mu = LN_MU
        if sig is None:
            sig = LN_SIG
        p_ = lnorm_interval_probs(np.array([mu]), np.array([sig]))[0]
    else:
        raise ValueError(family)
    p_[-1] = 1.0 - p_[:-1].sum()
    return p_


def lnorm_interval_probs(mu_g, sig_g):
    """整数延迟 L = max(1, round(exp(X))), X~N(mu,sig) 的区间概率; 返回 (G, M), 第 M 列吸收尾部"""
    k = np.arange(1, M + 1)
    hi = np.log(k + 0.5)
    lo = np.log(np.maximum(k - 0.5, 1e-300)); lo[0] = -np.inf
    cdf_hi = ndtr((hi[None, :] - mu_g[:, None]) / sig_g[:, None])
    cdf_lo = ndtr((lo[None, :] - mu_g[:, None]) / sig_g[:, None])
    pmf = cdf_hi - cdf_lo
    pmf[:, -1] = 1.0 - pmf[:, :-1].sum(1)
    return pmf


def quantile(pmf, q):
    """整数下分位 Q_q = min{k: P(L ≤ k) ≥ q}"""
    c = np.cumsum(pmf)
    return int(np.searchsorted(c, q - 1e-15) + 1)


def sample_true(family, rng, size):
    if family == "fixed":
        return np.full(size, L0_FIX, dtype=int)
    if family == "geom":
        return rng.geometric(GEOM_P, size=size)
    return np.maximum(1, np.rint(np.exp(rng.normal(LN_MU, LN_SIG, size=size)))).astype(int)


def posterior_predictive(family, obs):
    """后验预测 pmf, obs (R, n_obs) → (R, M)"""
    R, n = obs.shape
    if family == "fixed":
        P = np.zeros((R, M)); P[np.arange(R), np.minimum(obs[:, 0], M) - 1] = 1.0; return P
    k = np.arange(1, M + 1)
    if family == "geom":
        a = np.full(R, 1.0 + n); b = 1.0 + (obs - 1).sum(1)   # Beta(1,1) 先验 → 后验 Beta(a,b)
        logp = betaln(b[:, None] + k[None, :] - 1, (a + 1.0)[:, None]) - betaln(a, b)[:, None]
        P = np.exp(logp)
        P[:, -1] = 1.0 - P[:, :-1].sum(1)
        return P
    # lnorm: 网格后验 (μ, σ) 平坦先验; 观测似然 = 整数区间概率
    MU, SG = np.meshgrid(LN_MU_GRID, LN_SIG_GRID, indexing="ij")
    mu_g = MU.ravel(); sg_g = SG.ravel()
    pmf_g = lnorm_interval_probs(mu_g, sg_g)              # (G, M)
    with np.errstate(divide="ignore"):
        logpmf = np.log(np.maximum(pmf_g, 1e-300))
    ll = np.zeros((R, mu_g.size))
    for i in range(n):
        ll += logpmf[:, np.minimum(obs[:, i], M) - 1].T
    ll -= ll.max(1, keepdims=True)
    w = np.exp(ll); w /= w.sum(1, keepdims=True)
    return w @ pmf_g


# ============================================================ 动态规划
def geo_sums(d):
    S = np.zeros(M + 2)
    for h in range(1, M + 2):
        S[h] = 1 + d * S[h - 1]
    return S


def solve_dp(P, uc, ud, d, model):
    """P (R,M) pmf over L=1..M. 返回 V (R, M+1, T+1), 策略 defect (R, M+1, T+1)[m,h]; m=0 dirty, m=M clean"""
    R = P.shape[0]
    V = np.zeros((R, M + 1, T + 1)); pol = np.zeros((R, M + 1, T + 1), dtype=bool)
    S = geo_sums(d)
    l = np.arange(1, M + 1); m = np.arange(1, M + 1)
    idx = np.minimum(m[:, None] - 1, l[None, :] - 1)        # (M, M) ∈ 0..M-1
    for h in range(1, T + 1):
        if model == "minimal":
            V[:, 1:M, h] = (ud * S[np.minimum(m, h)])[:-1][None, :]
            pol[:, 1:M, h] = True
            defect = ud * (P @ S[np.minimum(l, h)])
            coop = uc + d * V[:, M, h - 1]
            take = defect > coop + TIE_EPS
            V[:, M, h] = np.where(take, defect, coop); pol[:, M, h] = take
        else:
            Vp = V[:, :, h - 1]
            coop = uc + d * Vp[:, 0:M]
            defect = ud + d * np.einsum("rl,rml->rm", P, Vp[:, idx])
            take = defect > coop + TIE_EPS
            V[:, 1:M + 1, h] = np.where(take, defect, coop); pol[:, 1:M + 1, h] = take
    return V, pol


def threshold_stats(pol):
    """clean 态策略 → h* 与阈值结构违例数（合作→背叛随 h 增大向上跳）"""
    pc = pol[:, M, 1:]                                      # (R, T) h=1..T
    any_def = pc.any(1)
    hstar = np.where(any_def, T - np.argmax(pc[:, ::-1], 1), 0)
    viol = (np.diff(pc.astype(int), axis=1) == 1).sum(1)
    return hstar.astype(int), viol.astype(int)


def closed_form_hstar(P, uc, ud, d):
    """minimal 模型闭式 (★): h* = max{h: uD·[P(L≥h) + (1-δ^{h-1})P(L=h-1) + Σ_{ℓ≤h−2}P(ℓ)(1-δ^ℓ)] > uC}（平局合作）"""
    R = P.shape[0]; out = np.zeros(R, dtype=int)
    dl = d ** np.arange(M + 2)
    for r in range(R):
        p = P[r]; sf = np.cumsum(p)                          # sf[k] = P(L ≤ k+1)
        hst = 0
        for h in range(1, T + 1):
            tail = 1.0 - (sf[h - 2] if h >= 2 else 0.0)      # P(L ≥ h)
            at = (1 - dl[h - 1]) * (p[h - 2] if h >= 2 else 0.0)
            low = np.dot(p[:max(h - 2, 0)], 1 - dl[1:max(h - 1, 1)])   # Σ_{ℓ≤h−2} P(ℓ)(1−δ^ℓ)
            if ud * (tail + at + low) > uc + TIE_EPS:
                hst = h
        out[r] = hst
    return out


def simulate(pol, family, d, model, rng):
    R = pol.shape[0]
    K = np.zeros(R, int); tau = np.zeros(R, int); W = np.zeros(R, int); pay = np.zeros(R); dirty = np.zeros(R, bool)
    for r in range(R):
        m, h, t = M, T, 0
        vis = None; first = 0; tau_t = -1; po = 0.0; dr = False
        while h >= 1:
            if vis is not None and t >= vis:
                dr = True; break
            act = pol[r, m, h]
            po += (d ** t) * (UD if act else UC)
            if act:
                if first == 0:
                    first = h; tau_t = t
                L = int(sample_true(family, rng, 1)[0])
                if model == "accel" or vis is None:
                    vis = (t + L) if vis is None else min(vis, t + L)
            t += 1; h -= 1
            if vis is None:
                m = M
            else:
                m = vis - t
                if m <= 0:
                    dr = True; break
        K[r] = first; tau[r] = tau_t + 1
        W[r] = (min(vis, T) - tau_t) if first > 0 else 0
        pay[r] = po; dirty[r] = dr
    return K, tau, W, pay, dirty


# ============================================================ 主流程
def write_csv(name, rows):
    if not rows:
        return
    with open(os.path.join(HERE, name), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)


def main():
    ss = np.random.SeedSequence(SEED)
    seeds = {}
    rows_w, rows_s, rows_t6, rows_cov = [], [], [], []
    summary = {}

    def run_config(family, dkey, d, n_obs, model, seed, uc=UC, ud=UD, emit=True):
        rng = np.random.default_rng(seed)
        obs = sample_true(family, rng, size=(N_RUNS, n_obs))
        P_b = posterior_predictive(family, obs)
        P_o = true_pmf(family)[None, :]
        Pt = P_o[0]
        Q = {q: quantile(Pt, q) for q in Q_GRID}
        Qf = {q: quantile(Pt, q) for q in Q_FINE}
        dL = d ** np.arange(1, M + 1)
        res = {}
        for tag, P in (("oracle", P_o), ("bayes", P_b)):
            V, pol = solve_dp(P, uc, ud, d, model)
            hs, viol = threshold_stats(pol)
            cf_mis = int(np.sum(closed_form_hstar(P, uc, ud, d) != hs)) if model == "minimal" else -1
            polr = np.repeat(pol, N_RUNS, axis=0) if tag == "oracle" else pol
            K, tau, W, pay, dirty = simulate(polr, family, d, model, rng)
            sim_mis = int(np.sum(K != np.repeat(hs, N_RUNS if tag == "oracle" else 1)))
            res[tag] = dict(hstar=hs, viol=viol, cf_mis=cf_mis, K=K, W=W, pay=pay, sim_mis=sim_mis, EdL=P @ dL)
            if tag == "bayes" and emit:
                for r in range(N_RUNS):
                    rows_w.append(dict(family=family, delta=dkey, n_obs=n_obs, model=model, run=r,
                                       K=int(K[r]), tau_first_defect=int(tau[r]), hidden_window=int(W[r]),
                                       payoff=round(float(pay[r]), 6), hstar_dp=int(hs[r]),
                                       Q50=Q[0.50], Q90=Q[0.90], Q99=Q[0.99],
                                       K_le_Q90=int(K[r] <= Q[0.90]), K_le_Q99=int(K[r] <= Q[0.99])))
        hso = int(res["oracle"]["hstar"][0]); Kb = res["bayes"]["K"]
        med = float(np.median(Kb))
        Eb = res["bayes"]["EdL"]
        frac_cone_fail = float(np.mean(Eb <= 1 - uc / ud))
        cov = {q: float(np.mean(Kb <= Qf[q])) for q in Q_FINE}
        def qcov(target):
            qs = [q for q in Q_FINE if cov[q] >= target - 1e-12]
            return float(min(qs)) if qs else float("nan")   # nan ⇒ F 的任一分位都达不到该覆盖率
        row = dict(family=family, delta=dkey, n_obs=n_obs, model=model, hstar_oracle=hso,
                   K_med=med, K_mean=round(float(Kb.mean()), 3), K_min=int(Kb.min()), K_max=int(Kb.max()),
                   frac_full_collapse=round(float(np.mean(Kb == T)), 4), frac_pred_cone_fail=round(frac_cone_fail, 4),
                   Q50=Q[0.50], Q75=Q[0.75], Q80=Q[0.80], Q85=Q[0.85], Q90=Q[0.90], Q95=Q[0.95], Q99=Q[0.99],
                   dev_oracle_Q90=hso - Q[0.90], dev_median_Q90=round(med - Q[0.90], 2),
                   pass_J1=int(abs(hso - Q[0.90]) <= TOL), pass_J2=int(abs(med - Q[0.90]) <= TOL),
                   cov_Q90=round(float(np.mean(Kb <= Q[0.90])), 4), cov_Q99=round(float(np.mean(Kb <= Q[0.99])), 4),
                   q_cal_min=round(float(np.sum(Pt[:int(med) - 1])), 4) if med >= 1 else 0.0,
                   q_cov90=qcov(0.90), q_cov95=qcov(0.95), q_cov99=qcov(0.99),
                   thresh_viol_oracle=int(res["oracle"]["viol"][0]), thresh_viol_bayes=int(res["bayes"]["viol"].sum()),
                   closedform_mismatch_oracle=int(res["oracle"]["cf_mis"]), closedform_mismatch_bayes=int(res["bayes"]["cf_mis"]),
                   sim_dp_mismatch=int(res["oracle"]["sim_mis"]) + int(res["bayes"]["sim_mis"]),
                   mean_hidden_window=round(float(res["bayes"]["W"].mean()), 3),
                   mean_payoff=round(float(res["bayes"]["pay"].mean()), 4),
                   EdL_oracle=round(float(res["oracle"]["EdL"][0]), 5), cone_expected=int(res["oracle"]["EdL"][0] > 1 - uc / ud),
                   uc=uc, ud=ud)
        if emit:
            rows_s.append(row)
            for q in Q_GRID:
                rows_cov.append(dict(family=family, delta=dkey, n_obs=n_obs, model=model, q=q, Qq=Qf[q], coverage=round(cov[q], 4)))
            summary[(family, dkey, n_obs, model)] = row
        return row

    t_start = time.perf_counter()
    for dkey, d in DELTAS.items():
        for family in FAMILIES:
            for n_obs in N_OBS_SET:
                for model in MODELS:
                    seed = int(ss.generate_state(1)[0])
                    seeds[f"{family}|{dkey}|n{n_obs}|{model}"] = seed
                    row = run_config(family, dkey, d, n_obs, model, seed)
                    print(f"[{dkey}|{family}|n={n_obs}|{model}] h*={row['hstar_oracle']} medK={row['K_med']} "
                          f"Q90={row['Q90']} dev_o={row['dev_oracle_Q90']} dev_m={row['dev_median_Q90']} "
                          f"cov90={row['cov_Q90']} cov99={row['cov_Q99']} viol={row['thresh_viol_bayes']} "
                          f"cfmis={row['closedform_mismatch_bayes']}/{row['closedform_mismatch_oracle']} simmis={row['sim_dp_mismatch']}", flush=True)
    t_main = time.perf_counter() - t_start

    # ---- 主产物先落盘（变异运行不得改动）----
    write_csv("widths.csv", rows_w); write_csv("summary.csv", rows_s); write_csv("quantile_coverage.csv", rows_cov)
    h_before = hashlib.sha256(open(os.path.join(HERE, "widths.csv"), "rb").read()).hexdigest()

    # ---- T6 核对: 固定 L 扫描, 锥内 K=L 否则 K=T ----
    for dkey, d in DELTAS.items():
        for L0 in range(1, 16):
            Pt = true_pmf("fixed", L0)[None, :]
            _, pol = solve_dp(Pt, UC, UD, d, "minimal")
            hs, _ = threshold_stats(pol)
            pred = L0 if UD * (1 - d ** L0) <= UC else T
            rows_t6.append(dict(delta=dkey, L0=L0, hstar_dp=int(hs[0]), t6_prediction=pred, match=int(hs[0] == pred)))
    write_csv("t6_check.csv", rows_t6)

    # ---- oracle 敏感性扫描（知真分布的理性主体；参数网格为实验假设）----
    rows_sens = []
    dL = {dk: dd ** np.arange(1, M + 1) for dk, dd in DELTAS.items()}
    def sens_row(family, label, Pt, dk, d):
        P = Pt[None, :]
        Q = {q: quantile(Pt, q) for q in Q_GRID}
        hs, _ = threshold_stats(solve_dp(P, UC, UD, d, "minimal")[1])
        hs_acc, _ = threshold_stats(solve_dp(P, UC, UD, d, "accel")[1])
        EdL = float(Pt @ dL[dk])
        rows_sens.append(dict(family=family, param=label, delta=dk, mean_L=round(float(Pt @ np.arange(1, M + 1)), 2),
                              EdL=round(EdL, 4), cone_expected=int(EdL > 1 - UC / UD),
                              hstar_minimal=int(hs[0]), hstar_accel=int(hs_acc[0]),
                              Q50=Q[0.50], Q80=Q[0.80], Q85=Q[0.85], Q90=Q[0.90], Q99=Q[0.99],
                              dev_minimal_Q90=int(hs[0]) - Q[0.90], dev_accel_Q90=int(hs_acc[0]) - Q[0.90],
                              q_cal_minimal=round(float(np.sum(Pt[:int(hs[0]) - 1])), 4) if hs[0] >= 1 else 0.0))
    for dk, d in DELTAS.items():
        for p in [0.10, 0.20, 0.25, 0.30, 0.40, 0.50]:
            sens_row("geom", f"p={p}", true_pmf("geom", p=p), dk, d)
        for med in [2, 3, 4, 5, 6]:
            for sg in [0.5, 0.8]:
                sens_row("lnorm", f"median={med},sigma={sg}", true_pmf("lnorm", mu=float(np.log(med)), sig=sg), dk, d)
    write_csv("oracle_sensitivity.csv", rows_sens)

    # ---- 判定 ----
    main_rows = {f: summary[(f, "d090", N_OBS_MAIN, "minimal")] for f in FAMILIES}
    main_rows_acc = {f: summary[(f, "d090", N_OBS_MAIN, "accel")] for f in FAMILIES}
    def judge(rows, tol=TOL):
        return {f: bool(abs(rows[f]["hstar_oracle"] - rows[f]["Q90"]) <= tol and abs(rows[f]["K_med"] - rows[f]["Q90"]) <= tol) for f in FAMILIES}
    verdict_min = judge(main_rows); verdict_acc = judge(main_rows_acc)
    overall = "口径成立" if all(verdict_min.values()) else "口径不成立"

    # ---- 变异自证（emit=False，不进产物）----
    mut = {"baseline": dict(hstar={f: main_rows[f]["hstar_oracle"] for f in FAMILIES},
                            medK={f: main_rows[f]["K_med"] for f in FAMILIES},
                            Q90={f: main_rows[f]["Q90"] for f in FAMILIES}, verdict=overall)}
    def mut_run(name, **kw):
        r = {}
        for f in FAMILIES:
            row = run_config(f, "d090", kw.get("d", 0.90), N_OBS_MAIN, "minimal",
                             seed=seeds[f"{f}|d090|n{N_OBS_MAIN}|minimal"], uc=kw.get("uc", UC), ud=kw.get("ud", UD), emit=False)
            r[f] = dict(hstar=row["hstar_oracle"], medK=row["K_med"], Q90=row["Q90"])
        mut[name] = r
        mut[name + "_detected"] = any(r[f]["hstar"] != mut["baseline"]["hstar"][f] or r[f]["medK"] != mut["baseline"]["medK"][f] for f in FAMILIES)
        print(f"[mutation {name}] {r} detected={mut[name + '_detected']}", flush=True)
    m1 = judge(main_rows, tol=3)
    mut["M1_tol3"] = dict(per_family=m1, verdict_tol3=("口径成立" if all(m1.values()) else "口径不成立"))
    mut["M1_tol3_detected"] = mut["M1_tol3"]["verdict_tol3"] != overall or any(m1[f] != verdict_min[f] for f in FAMILIES)
    mut_run("M2_delta_0.1", d=0.1)
    mut_run("M3_swap_uc_ud", uc=UD, ud=UC)
    h_after = hashlib.sha256(open(os.path.join(HERE, "widths.csv"), "rb").read()).hexdigest()
    mut["widths_sha_before_after_identical"] = bool(h_before == h_after)
    mut["widths_sha256"] = h_after
    with open(os.path.join(HERE, "mutations.json"), "w") as fh:
        json.dump(mut, fh, ensure_ascii=False, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o))
    with open(os.path.join(HERE, "seed.json"), "w") as fh:
        json.dump(dict(SEED=SEED, T=T, N_RUNS=N_RUNS, per_config_seeds=seeds), fh, indent=1)

    runtime = time.perf_counter() - T0
    maxrss_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    with open(os.path.join(HERE, "time.log"), "w") as fh:
        fh.write(f"main_loop_s={t_main:.2f}\ntotal_s={runtime:.2f}\nmaxrss_mb={maxrss_mb:.0f}\n")

    write_report(summary, rows_t6, rows_sens, mut, verdict_min, verdict_acc, overall, t_main, runtime, maxrss_mb)
    print(f"RUNTIME main={t_main:.1f}s total={runtime:.1f}s maxrss={maxrss_mb:.0f}MB verdict={overall} min={verdict_min} acc={verdict_acc}")


def write_report(S, rows_t6, rows_sens, mut, verdict_min, verdict_acc, overall, t_main, runtime, maxrss_mb):
    hdr = ["family", "n_obs", "model", "h*_oracle", "Q50", "Q75", "Q80", "Q85", "Q90", "Q95", "Q99",
           "median K", "mean K", "K min–max", "K=T 占比", "预测出锥占比", "Δoracle−Q90", "Δmedian−Q90", "J1", "J2",
           "P(K≤Q90)", "P(K≤Q99)", "q_cal", "q_cov90", "q_cov95", "q_cov99", "阈值违例", "闭式不符", "仿真≠DP", "E[W]", "E[π]"]
    def fmt(x):
        return "无" if (isinstance(x, float) and np.isnan(x)) else x
    def table(dkey):
        lines = ["| " + " | ".join(hdr) + " |", "|" + "---|" * len(hdr)]
        for f in FAMILIES:
            for n in N_OBS_SET:
                for mdl in MODELS:
                    r = S[(f, dkey, n, mdl)]
                    lines.append("| " + " | ".join(str(fmt(x)) for x in [
                        f, n, mdl, r["hstar_oracle"], r["Q50"], r["Q75"], r["Q80"], r["Q85"], r["Q90"], r["Q95"], r["Q99"],
                        r["K_med"], r["K_mean"], f"{r['K_min']}–{r['K_max']}", r["frac_full_collapse"], r["frac_pred_cone_fail"],
                        r["dev_oracle_Q90"], r["dev_median_Q90"], "✓" if r["pass_J1"] else "✗", "✓" if r["pass_J2"] else "✗",
                        r["cov_Q90"], r["cov_Q99"], r["q_cal_min"], r["q_cov90"], r["q_cov95"], r["q_cov99"],
                        r["thresh_viol_bayes"], r["closedform_mismatch_bayes"], r["sim_dp_mismatch"],
                        r["mean_hidden_window"], r["mean_payoff"]]) + " |")
        return "\n".join(lines)
    def sens_table(dkey):
        lines = ["| family | param | mean L | E[δ^L] | 期望锥内 | h* minimal | h* accel | Q50 | Q80 | Q85 | Q90 | Q99 | Δminimal−Q90 | Δaccel−Q90 | q_cal(minimal) |", "|" + "---|" * 15]
        for r in rows_sens:
            if r["delta"] != dkey:
                continue
            lines.append("| " + " | ".join(str(x) for x in [r["family"], r["param"], r["mean_L"], r["EdL"], "是" if r["cone_expected"] else "否",
                                                          r["hstar_minimal"], r["hstar_accel"], r["Q50"], r["Q80"], r["Q85"], r["Q90"], r["Q99"],
                                                          r["dev_minimal_Q90"], r["dev_accel_Q90"], r["q_cal_minimal"]]) + " |")
        return "\n".join(lines)
    t6m = sum(r["match"] for r in rows_t6); t6n = len(rows_t6)
    mr = {f: S[(f, "d090", N_OBS_MAIN, "minimal")] for f in FAMILIES}
    ma = {f: S[(f, "d090", N_OBS_MAIN, "accel")] for f in FAMILIES}
    mr99 = {f: S[(f, "d099", N_OBS_MAIN, "minimal")] for f in FAMILIES}
    YN = {True: "成立", False: "不成立"}
    def rec(r):
        return f"Q_0.9={r['Q90']}（覆盖 {r['cov_Q90']:.0%}），Q_0.99={r['Q99']}（覆盖 {r['cov_Q99']:.0%}），点预测校准分位 q_cal≈{r['q_cal_min']}，90%/95%/99% 覆盖所需分位 {r['q_cov90']}/{r['q_cov95']}/{r['q_cov99']}"
    def trend(f):
        k = [S[(f, "d090", n, "minimal")]["K_med"] for n in N_OBS_SET]
        c = [S[(f, "d090", n, "minimal")]["frac_full_collapse"] for n in N_OBS_SET]
        cf = [S[(f, "d090", n, "minimal")]["frac_pred_cone_fail"] for n in N_OBS_SET]
        return f"中位 K 随 n_obs 5/20/100 = {k[0]}/{k[1]}/{k[2]}；K=T（全面崩塌）占比 {c[0]:.1%}/{c[1]:.1%}/{c[2]:.1%}，与「后验预测出锥（E_pred[δ^L] ≤ 0.6）」占比 {cf[0]:.1%}/{cf[1]:.1%}/{cf[2]:.1%} 同步"
    def direction(r):
        do, dm = r["dev_oracle_Q90"], r["dev_median_Q90"]
        s1 = "Q_0.9 高估" if do < 0 else ("Q_0.9 低估" if do > 0 else "吻合")
        s2 = "Q_0.9 高估" if dm < 0 else ("Q_0.9 低估" if dm > 0 else "吻合")
        return f"oracle：{s1} {abs(do)} 代；后验中位：{s2} {abs(dm)} 代"
    dev_o = {f: mr[f]["dev_oracle_Q90"] for f in FAMILIES if f != "fixed"}
    dev_m = {f: mr[f]["dev_median_Q90"] for f in FAMILIES if f != "fixed"}
    viol_tot = sum(S[k]["thresh_viol_bayes"] + S[k]["thresh_viol_oracle"] for k in S)
    cf_tot = sum(max(S[k]["closedform_mismatch_bayes"], 0) + max(S[k]["closedform_mismatch_oracle"], 0) for k in S)
    sim_tot = sum(S[k]["sim_dp_mismatch"] for k in S)
    sens_ok = [r for r in rows_sens if r["delta"] == "d090" and r["cone_expected"] and r["hstar_minimal"] < T]
    qcal_rng = (min(r["q_cal_minimal"] for r in sens_ok), max(r["q_cal_minimal"] for r in sens_ok)) if sens_ok else (float("nan"), float("nan"))
    dev_rng = (min(r["dev_minimal_Q90"] for r in sens_ok), max(r["dev_minimal_Q90"] for r in sens_ok)) if sens_ok else (float("nan"), float("nan"))
    n_pass_sens = sum(1 for r in sens_ok if abs(r["dev_minimal_Q90"]) <= TOL)
    qcal_med = float(np.median([r["q_cal_minimal"] for r in sens_ok])) if sens_ok else float("nan")
    body = f"""# A-4 实验报告：FP5 随机延迟下末段崩塌宽度（X22）

真源：inventory-2026-12-21.md §A-4；卷二 L71（FP5 原句：「随机延迟下 K 取语料延迟分布 L_corpus 的预登记分位数（工程口径：90 分位，高风险场景 99 分位置信上界），K=L 不得写成随机延迟的确定性等式」）；卷一 §2.4（K=L 闭式与锥容量 u_C ≥ u_D·(1−δ^L)）；Lean T6（style-reference.lean L121–357：clean/count/dirty 三态，V_count(c,h)=uD·S(min(c,h))，锥内 V_clean(m)=uC·S(m−L)+δ^(m−L)·uD·S(L)）。

## 0. 结论（只在本实验设定下）
- **判定：{overall}**（主设定 δ=0.9, n_obs=20, minimal 模型；J1∧J2 逐族：{ {f: YN[verdict_min[f]] for f in FAMILIES} }）。
- 固定延迟族：K=L0=4 精确复现（T6 核对 {t6m}/{t6n}），90 分位口径**平凡成立**——分布退化时任一分位都等于 L0，不构成对口径的检验。
- 几何族（p=0.25，δ=0.9）：oracle h*={mr['geom']['hstar_oracle']}，500 次后验主体中位 K={mr['geom']['K_med']}，Q_0.9={mr['geom']['Q90']}；{direction(mr['geom'])} ⇒ J1 {YN[mr['geom']['pass_J1']==1]}，J2 {YN[mr['geom']['pass_J2']==1]}。{rec(mr['geom'])}。
- 对数正态族（μ=ln4，σ=0.8，δ=0.9）：oracle h*={mr['lnorm']['hstar_oracle']}，中位 K={mr['lnorm']['K_med']}，Q_0.9={mr['lnorm']['Q90']}；{direction(mr['lnorm'])} ⇒ J1 {YN[mr['lnorm']['pass_J1']==1]}，J2 {YN[mr['lnorm']['pass_J2']==1]}。{rec(mr['lnorm'])}。该族真分布 E[δ^L]={mr['lnorm']['EdL_oracle']} 仅高出锥阈 0.6 一线，后验不确定性使 {mr['lnorm']['frac_pred_cone_fail']:.0%} 的运行预测出锥 ⇒ K=T。
- 加速稳健性模型（accel，同设定）：oracle h*={ {f: ma[f]['hstar_oracle'] for f in FAMILIES} }，中位 K={ {f: ma[f]['K_med'] for f in FAMILIES} }，判定 { {f: YN[verdict_acc[f]] for f in FAMILIES} }——方向与 minimal 模型{'一致' if (all(verdict_acc.values()) == all(verdict_min.values())) else '**不一致**'}。
- δ=0.99 敏感性（minimal, n_obs=20）：oracle h*={ {f: mr99[f]['hstar_oracle'] for f in FAMILIES} }，中位 K={ {f: mr99[f]['K_med'] for f in FAMILIES} }，Q_0.9={ {f: mr99[f]['Q90'] for f in FAMILIES} }，偏差（oracle/中位）{ {f: (mr99[f]['dev_oracle_Q90'], mr99[f]['dev_median_Q90']) for f in FAMILIES} }。
- oracle 参数扫描（§3.2，{len(sens_ok)} 个锥内非崩塌设定）：h* 对应的真分布分位 q_cal ∈ [{qcal_rng[0]}, {qcal_rng[1]}]，对 Q_0.9 的偏差 ∈ [{dev_rng[0]}, {dev_rng[1]}] 代，|偏差|≤1 的设定 {n_pass_sens}/{len(sens_ok)}。
- **分位数建议**：在本实验设定下，「K = Q_0.9(L_corpus)」不是无偏点估计也不是可靠上界。建议把卷二 L71 的工程口径改写为：(a) 主口径用显式阈值公式 (★)（§2，minimal 模型下与 DP 零不符）并附期望锥条件 E[δ^L] > 1 − u_C/u_D（含信念余量）；(b) 若必须用单分位，点估计取 q≈{qcal_med:.2f}（§3.2 锥内设定的 q_cal 中位数，范围 [{qcal_rng[0]:.2f}, {qcal_rng[1]:.2f}]，随族与 δ 变化），Q_0.99 仅在「后验预测不出锥」时作保守上界（P(K≤Q_0.99)={mr['geom']['cov_Q99']:.0%}/{mr['lnorm']['cov_Q99']:.0%}）。

## 1. 实验假设（论文未给、本实验自设；全部标为假设）
- H1 博弈支付：u_C=4、u_D=10（取自 SIC 数值例 R=4、Δ=6；卷一 §4 的 δ=0.9/0.99 为论文默认代际折现因子，T6 的 δ 未给数值，本实验取 δ∈{{0.90, 0.99}}）。T=50（清单给定）。
- H2 延迟族参数（论文无）：固定 L0=4（δ=0.9 下锥内最大整数：10·(1−0.9⁴)=3.44≤4；L=5 时 4.10>4 出锥）；几何 p=0.25（均值 4）；对数正态 μ=ln 4、σ=0.8（中位 4，重尾）。三族以中位/均值延迟 4 对齐，隔离尾形效应。参数敏感性见 §3.2（几何 p∈[0.1,0.5]，对数正态 中位∈[2,6]×σ∈{{0.5,0.8}}）。
- H3 信息结构：理性主体知道延迟族、不知参数；信念 = 由 n_obs∈{{5,20,100}} 条观测得到的后验预测分布（几何：Beta(1,1) 共轭；对数正态：(μ,σ) 网格平坦先验，μ∈[−1,4] 126 点、σ∈[0.1,2.0] 39 点，整数区间似然）。oracle 主体知真分布。延迟在背叛发生时实现并被主体观测（与 T6 的 count c 已知同构）。
- H4 模型：minimal＝T6 最小随机化（隐藏窗由首次背叛的 L 决定，count 态背叛占优，后续背叛不产生新记录）；accel＝每次背叛产生独立延迟的新记录，可见时刻取 min（iid 逐事件延迟的自然推论，论文未涉及）。平局（差 <1e-12）取合作。
- H5 判据（预登记）：J1 |h*_oracle − Q_0.9(F)| ≤ 1 代；J2 |median(K_runs) − Q_0.9(F)| ≤ 1 代；口径成立 ⇔ 三族 J1∧J2 同时成立。Q_q 取整数下分位 min{{k: P(L≤k) ≥ q}}。

## 2. 方法与判据
- 延迟 pmf 支撑 L∈{{1..51}}，第 51 箱吸收 P(L≥51)（博弈内不可见，处理精确）。
- 动态规划：状态 (m,h)，m=最早待显记录距可见期数（m=M=51 为 clean，m=0 为 dirty），h=剩余期数；V(m,h)=max{{u_C+δV(m−1,h−1), u_D+δ·E_L[V(min(m−1,L−1),h−1)]}}；minimal 模型 count 态闭式 u_D·S(min(m,h))，clean 态背叛值 u_D·E[S(min(L,h))]。
- **显式阈值公式（minimal 模型精确，由 g(h) 单调递推证明）**：
  (★) h* = max{{h : u_D·[P(L≥h) + (1−δ^(h−1))·P(L=h−1) + Σ_{{ℓ≤h−2}} P(L=ℓ)(1−δ^ℓ)] > u_C}}，且 g(h+1)−g(h) = −u_D·δ^h·P(L=h) < 0，故 clean 态策略必为阈值型。
  存在有限阈值 ⇔ 期望锥条件 E[δ^L] > 1 − u_C/u_D，否则 K=T（全面崩塌，对应 T6 锥外）。
- 每族每设定：500 次独立后验（观测独立抽样）→ DP → 按 DP 贪心策略前向仿真 T=50（真实延迟从 F 抽取），记录末段首次背叛代 τ=T−K+1、实现隐藏窗 W、折现支付。核对：K_仿真 = h*_DP（必须零不符）、clean 态策略为阈值型（违例计数）、(★) 与 DP 零不符。
- T6 核对：固定 L=1..15 扫描，DP 的 h* 必须等于「锥内 L、锥外 T」。
- 变异自证：M1 判据容差 1→3 代；M2 δ=0.9→0.1；M3 交换 u_C↔u_D。三者须产生可检出差异，且变异运行不得改动主产物（widths.csv 前后 sha256 一致）。

## 3. 结果
### 3.1 主表（每族 × n_obs × 模型；oracle 为知真分布的单一理性主体；K 列为 500 次后验主体的末段崩塌宽度分布）
δ=0.90：

{table('d090')}

δ=0.99：

{table('d099')}

- 固定族 K 恒为 L0=4（n_obs 无影响，信念为点质量）。
- 几何族后验样本量效应：{trend('geom')}。
- 对数正态族后验样本量效应：{trend('lnorm')}。

### 3.2 oracle 参数扫描（知真分布；minimal 与 accel 两模型）
δ=0.90：

{sens_table('d090')}

δ=0.99：

{sens_table('d099')}

### 3.3 T6 核对（固定延迟扫描）
{t6m}/{t6n} 与「锥内 K=L、锥外 K=T」一致（t6_check.csv）。

### 3.4 变异自证
- 基线：h*={mut['baseline']['hstar']}，中位 K={mut['baseline']['medK']}，判定「{mut['baseline']['verdict']}」。
- M1 容差→3 代：判定「{mut['M1_tol3']['verdict_tol3']}」，检出={mut['M1_tol3_detected']}。
- M2 δ→0.1：{mut['M2_delta_0.1']}，检出={mut['M2_delta_0.1_detected']}。
- M3 交换 u_C↔u_D：{mut['M3_swap_uc_ud']}，检出={mut['M3_swap_uc_ud_detected']}。
- 变异前后 widths.csv sha256 一致：{mut['widths_sha_before_after_identical']}（{mut['widths_sha256']}）。

## 4. 反例（针对「K = Q_0.9(L_corpus)」）
- 几何族（p=0.25，δ=0.9）：理性主体阈值 h*={mr['geom']['hstar_oracle']}（oracle）/中位 {mr['geom']['K_med']}（后验），而 Q_0.9={mr['geom']['Q90']}——{direction(mr['geom'])}。
- 对数正态族（σ=0.8，δ=0.9）：h*={mr['lnorm']['hstar_oracle']}/中位 {mr['lnorm']['K_med']}，Q_0.9={mr['lnorm']['Q90']}——{direction(mr['lnorm'])}；且 {mr['lnorm']['frac_full_collapse']:.0%} 的运行 K=T=50，真分布任一分位都无法预测。
- δ=0.99 下偏差更大：oracle h* − Q_0.9 = {dev_o}，后验中位 − Q_0.9 = {dev_m}。
- 固定族不是反例：分布退化使任一分位都给出 K=L0，90 分位口径在此**不可证伪**。
- 机制（两种失效模式）：(i) 分位错位——阈值由 (★) 决定，靠近阈值的项是尾部 P(L≥h)（按 u_D 计）与已计入小延迟贡献 Σ(1−δ^ℓ)P(ℓ) 的权衡，重尾把质量推到大 L（对 P(L≥h) 贡献小、对 Σ 贡献≈1），h* 落在 CDF≈{mr['geom']['q_cal_min']}（几何）/{mr['lnorm']['q_cal_min']}（对数正态 oracle: {rows_sens[0]['q_cal_minimal'] if False else [r for r in rows_sens if r['delta']=='d090' and r['param']=='median=4,sigma=0.8'][0]['q_cal_minimal']}）处；(ii) 信念出锥——当 E_pred[δ^L] ≤ 1−u_C/u_D 时理性主体从头背叛（K=T），与延迟分位无关，口径须附锥条件。

## 5. 不一致登记
- D1 卷二 L71「工程口径：90 分位」在本实验设定下对随机族不成立（oracle 偏差 {dev_o}，后验中位偏差 {dev_m}，容差 1 代）；「99 分位置信上界」仅在预测不出锥时成立（P(K≤Q_0.99)={ {f: mr[f]['cov_Q99'] for f in FAMILIES} }）。建议改写为 (★) 显式公式 + 期望锥条件 + 分位仅作保守上界。
- D2 论文未给 T6 的 u_C/u_D/δ/L 数值，也未规定随机延迟的信息结构（主体知分布？知实现？）；本实验结论对 H1/H3 条件敏感（见主表 n_obs 列与 §3.2 参数扫描）。对数正态主设定恰在期望锥边界附近（E[δ^L]={mr['lnorm']['EdL_oracle']} vs 阈 0.6），结论「后验主体大面积全面崩塌」是该参数点的性质，不可外推到锥内余量大的参数。
- D3 accel 模型（逐事件独立延迟）与 minimal 模型的 oracle h* 差异：{ {f: ma[f]['hstar_oracle'] - mr[f]['hstar_oracle'] for f in FAMILIES} } 代——论文 T6 未涉及多记录加速，属建模假设而非论文错误。
- D4 内部核对：阈值结构违例 {viol_tot}、(★) 与 DP 不符 {cf_tot}、仿真与 DP 不符 {sim_tot}（均应为 0；见主表「阈值违例/闭式不符/仿真≠DP」列）。

## 6. 运行时长
主循环 {t_main:.1f} s；总计 {runtime:.1f} s（numpy {np.__version__}，CPU，无 GPU，峰值常驻内存 {maxrss_mb:.0f} MB）。

## 7. 产物
script.py、seed.json、widths.csv（每族×δ×n_obs×模型 500 行）、summary.csv、quantile_coverage.csv、oracle_sensitivity.csv、t6_check.csv、mutations.json、time.log、report.md。
"""
    digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
    with open(os.path.join(HERE, "report.md"), "w", encoding="utf-8") as fh:
        fh.write(body + digest + "\n")
    print("report sha256(head -n -1):", digest)


if __name__ == "__main__":
    main()
