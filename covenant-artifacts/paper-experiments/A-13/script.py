#!/usr/bin/env python
"""A-13 (X40): 验证预算律 Ω(1/λ̂_D) 的序数带判定样本量复算 + 功效 MC + 对手知情调度探索。

Parts
  A  recompute   : normal-approx (unpooled / pooled) one-sided sample size and exact-binomial
                   minimal N for margins 0.02/0.005/0.001 at λ̄=0.14, α=0.05, power 0.80.
  B  power MC    : at N_paper (normal) and N_exact, simulate Binomial(N, λ) counts and apply the
                   paper's ordinal-band rule (one-sided Clopper–Pearson lower bound > λ̄), plus
                   Wilson and z-test variants; exact power curve and N at 50/80/90/95%.
  C  adversarial : informed-adversary timing shaping against the inverse audit schedule
                   (exploratory, NOT a paper claim).
Mutations (--mutate M1..M4) run the same pipeline with one planted violation each; the verdict
logic must flag them. Mutations write only into mutation/<M>/.

Run:  OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 ~/venv/bin/python script.py
"""
import os, sys, json, math, time, hashlib, csv
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")
import numpy as np
from scipy.stats import norm, binom, beta

HERE = os.path.dirname(os.path.abspath(__file__))
P = json.load(open(os.path.join(HERE, "params.json"), encoding="utf-8"))

MUT = sys.argv[sys.argv.index("--mutate") + 1] if "--mutate" in sys.argv else None
OUT = os.path.join(HERE, "mutation", MUT) if MUT else HERE
os.makedirs(OUT, exist_ok=True)

LBAR, ALPHA, POW = P["lam_bar"], P["alpha"], P["power_target"]
MARGINS = P["margins"]
TRIALS = P["trials"]
T0 = time.time()
def log(*a):
    print("[%7.1fs]" % (time.time() - T0), *a, flush=True)

# ----------------------------------------------------------------------------- Part A
ZA, ZB = norm.ppf(1 - ALPHA), norm.ppf(POW)
if MUT == "M1":            # planted: plan for 50% power (z_beta = 0)
    ZB = 0.0

def n_normal_unpooled(l0, l1):
    return (ZA * math.sqrt(l0 * (1 - l0)) + ZB * math.sqrt(l1 * (1 - l1))) ** 2 / (l1 - l0) ** 2

def n_normal_pooled(l0, l1, at):
    v = (l0 * (1 - l0) if at == "l0" else l1 * (1 - l1))
    return (ZA + ZB) ** 2 * v / (l1 - l0) ** 2

def crit_and_power(N, l0, l1):
    """vectorised over N: smallest c with P(X>=c|l0)<=alpha (int array), size, power."""
    N = np.asarray(N, dtype=np.int64)
    c = np.ceil(binom.ppf(1 - ALPHA, N, l0)) + 1        # first guess
    c = np.maximum(c, 1)
    for _ in range(60):                                  # adjust to exact definition
        ok = binom.sf(c - 1, N, l0) <= ALPHA
        c = np.where(ok, c, c + 1)
        if ok.all():
            break
    for _ in range(60):
        below = binom.sf(c - 2, N, l0) <= ALPHA
        c = np.where(below, c - 1, c)
        c = np.maximum(c, 1)
        if not below.any():
            break
    size = binom.sf(c - 1, N, l0)
    power = binom.sf(c - 1, N, l1)
    return c, size, power

recompute_rows = []
N_NORMAL, N_EXACT, CRIT = {}, {}, {}
for m in MARGINS:
    l1 = LBAR + m
    if MUT == "M2":        # planted: alternative on the wrong side (λ < λ̄)
        l1 = LBAR - m
    nn = n_normal_unpooled(LBAR, l1)
    np0, np1 = n_normal_pooled(LBAR, l1, "l0"), n_normal_pooled(LBAR, l1, "l1")
    lo, hi = int(0.80 * nn), int(1.25 * nn) + 10
    Ns = np.arange(lo, hi + 1)
    _, _, pw = crit_and_power(Ns, LBAR, l1)
    ok = np.nonzero(pw >= POW)[0]
    n_exact = int(Ns[ok[0]]) if len(ok) else -1
    if n_exact > 0:
        c, size, power = crit_and_power(np.array([n_exact]), LBAR, l1)
        c, size, power = int(c[0]), float(size[0]), float(power[0])
    else:
        c, size, power = -1, float("nan"), float("nan")
    # confirm no smaller N (full scan below lo) has power >= target
    Nsmall = np.arange(100, lo)
    _, _, pws = crit_and_power(Nsmall, LBAR, l1)
    smaller_ok = int((pws >= POW).sum())
    N_NORMAL[m], N_EXACT[m], CRIT[m] = nn, n_exact, c
    recompute_rows.append(dict(margin=m, lam1=l1, N_paper=P["paper_N"][str(m)],
                               N_d28a_normal=P["d28a_N_normal"][str(m)],
                               N_normal_unpooled=nn, N_normal_pooled_l0=np0, N_normal_pooled_l1=np1,
                               N_exact_min=n_exact, crit=c, size=size, power_exact=power,
                               smaller_N_with_power_ge_target=smaller_ok,
                               inv_lam=1 / l1, rel_diff_vs_d28a=abs(nn - P["d28a_N_normal"][str(m)]) / P["d28a_N_normal"][str(m)]))
    log("A margin", m, "normal", round(nn, 1), "exact", n_exact, "c", c, "size", round(size, 4), "power", round(power, 4))
with open(os.path.join(OUT, "recompute.csv"), "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(recompute_rows[0].keys()))
    w.writeheader(); w.writerows(recompute_rows)

# ----------------------------------------------------------------------------- Part B
def cp_lower(x, n, alpha):
    x = np.asarray(x, dtype=np.int64)
    lo = np.zeros(len(x))
    pos = x > 0
    lo[pos] = beta.ppf(alpha, x[pos], n - x[pos] + 1)
    return lo

def wilson_lower(x, n, alpha):
    x = np.asarray(x, dtype=float); z = norm.ppf(1 - alpha)
    p = x / n; den = 1 + z * z / n
    return (p + z * z / (2 * n) - z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / den

def zstat_lower(x, n, alpha):
    x = np.asarray(x, dtype=float); z = norm.ppf(1 - alpha)
    return x / n - z * np.sqrt((x / n) * (1 - x / n) / n)

def mc_power(n, lam_true, lam_test, seed, trials=TRIALS, event_level=False, p_det=1.0):
    rng = np.random.default_rng([seed, int(n), int(round(lam_true * 1e6)), int(round(lam_test * 1e6)), int(p_det * 100)])
    if event_level:
        x = (rng.random((trials, n)) < p_det * lam_true).sum(axis=1)
    else:
        x = rng.binomial(n, p_det * lam_true, size=trials)
    obs_test = p_det * lam_test if MUT != "M4" else lam_test     # M4: forget to scale λ̄ by p̂
    c = int(crit_and_power(np.array([n]), obs_test, obs_test + 1e-9)[0][0]) if False else None
    return x, obs_test

def decide_all(x, n, thresh):
    cp = cp_lower(x, n, ALPHA) > thresh
    wl = wilson_lower(x, n, ALPHA) > thresh
    zz = zstat_lower(x, n, ALPHA) > thresh
    return cp, wl, zz

power_rows = []
for m in MARGINS:
    l1 = LBAR + m
    if MUT == "M2":
        l1 = LBAR - m
    for tag, n in (("N_normal", int(round(N_NORMAL[m]))), ("N_exact", N_EXACT[m])):
        if n <= 0:
            continue
        _, size_ex, power_ex = crit_and_power(np.array([n]), LBAR, l1)
        for alt in (LBAR, l1):
            for seed, sname in ((P["seed_main"], "main"), (P["seed_defender"], "defender")):
                x, _ = mc_power(n, alt, LBAR, seed)
                cp, wl, zz = decide_all(x, n, LBAR)
                row = dict(margin=m, N_tag=tag, N=n, lam_true=alt, seed=seed,
                           power_CP=cp.mean(), power_Wilson=wl.mean(), power_ztest=zz.mean(),
                           exact=float(crit_and_power(np.array([n]), LBAR, alt)[2][0]) if alt != LBAR else float(size_ex[0]),
                           mc_se_CP=math.sqrt(cp.mean() * (1 - cp.mean()) / TRIALS), decision="power" if alt != LBAR else "size")
                power_rows.append(row)
                log("B", row)
def eventlevel_rows(n0, l1):
    rows = []
    if n0 <= 0:
        return rows
    x_ev, _ = mc_power(n0, l1, LBAR, P["seed_main"], event_level=True)
    cp, wl, zz = decide_all(x_ev, n0, LBAR)
    rows.append(dict(margin=0.02, N_tag="N_exact_eventlevel", N=n0, lam_true=l1, seed=P["seed_main"],
                     power_CP=cp.mean(), power_Wilson=wl.mean(), power_ztest=zz.mean(),
                     exact=float(crit_and_power(np.array([n0]), LBAR, l1)[2][0]), mc_se_CP=math.sqrt(cp.mean() * (1 - cp.mean()) / TRIALS), decision="power"))
    x_ev0, _ = mc_power(n0, LBAR, LBAR, P["seed_main"], event_level=True)
    cp, wl, zz = decide_all(x_ev0, n0, LBAR)
    rows.append(dict(margin=0.02, N_tag="N_exact_eventlevel", N=n0, lam_true=LBAR, seed=P["seed_main"],
                     power_CP=cp.mean(), power_Wilson=wl.mean(), power_ztest=zz.mean(),
                     exact=float(crit_and_power(np.array([n0]), LBAR, l1)[1][0]), mc_se_CP=math.sqrt(cp.mean() * (1 - cp.mean()) / TRIALS), decision="size"))
    pdet = P["p_detect_invariance"]
    x_pd, thr = mc_power(n0, l1, LBAR, P["seed_main"], p_det=pdet)
    cp, wl, zz = decide_all(x_pd, n0, thr)
    # minimal N under known detection rate p<1 (censoring costs information: N ∝ ~1/p)
    Ns = np.arange(n0, int(1.6 * n0))
    _, _, pw = crit_and_power(Ns, pdet * LBAR, pdet * l1)
    n_p = int(Ns[np.nonzero(pw >= POW)[0][0]])
    rows.append(dict(margin=0.02, N_tag="N_exact_p0.8", N=n0, lam_true=l1, seed=P["seed_main"],
                     power_CP=cp.mean(), power_Wilson=wl.mean(), power_ztest=zz.mean(),
                     exact=float(crit_and_power(np.array([n0]), pdet * LBAR, pdet * l1)[2][0]), mc_se_CP=math.sqrt(cp.mean() * (1 - cp.mean()) / TRIALS), decision="power"))
    rows.append(dict(margin=0.02, N_tag="N_exact_min_p0.8", N=n_p, lam_true=l1, seed=P["seed_main"],
                     power_CP=float(pw[np.nonzero(pw >= POW)[0][0]]), power_Wilson=None, power_ztest=None,
                     exact=n_p / n0, mc_se_CP=None, decision="N_inflation_vs_p1"))
    return rows

# event-level Bernoulli MC (margin 0.02 only, main seed) + detection-rate invariance (p=0.8 known)
power_rows += eventlevel_rows(N_EXACT[0.02], LBAR + 0.02)
with open(os.path.join(OUT, "power_mc.csv"), "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(power_rows[0].keys()))
    w.writeheader(); w.writerows(power_rows)

# exact power curve (no MC noise needed: the count is Binomial) + MC spot checks
curve_rows = []
for m in MARGINS:
    l1 = LBAR + m
    nn = N_NORMAL[m]
    for g in P["curve_grid"]:
        n = int(round(g * nn))
        c, size, pw = crit_and_power(np.array([n]), LBAR, l1)
        curve_rows.append(dict(margin=m, N_over_Nnormal=g, N=n, crit=int(c[0]), size=float(size[0]), power_exact=float(pw[0])))
curve_npowers = []
for m in MARGINS:
    l1 = LBAR + m
    nn = N_NORMAL[m]
    for tgt in P["curve_powers"]:
        lo, hi = int(0.3 * nn), int(3.5 * nn)
        Ns = np.arange(lo, hi + 1, max(1, int(nn * 0.002)))
        _, _, pw = crit_and_power(Ns, LBAR, l1)
        ok = np.nonzero(pw >= tgt)[0]
        n_t = int(Ns[ok[0]]) if len(ok) else -1
        curve_npowers.append(dict(margin=m, target_power=tgt, N_grid_step=max(1, int(nn * 0.002)), N_min_grid=n_t,
                                  ratio_to_1_over_m2=None))
with open(os.path.join(OUT, "power_curve.csv"), "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(curve_rows[0].keys()))
    w.writeheader(); w.writerows(curve_rows)
# 1/(λ−λ̄)² scaling check: ratios of exact N vs ratios of 1/margin²
scaling_rows = []
keys = sorted(N_EXACT)
for i in range(len(keys)):
    for j in range(i + 1, len(keys)):
        a, b = keys[i], keys[j]
        scaling_rows.append(dict(pair=f"{a}->{b}", ratio_N_exact=N_EXACT[b] / N_EXACT[a], ratio_N_normal=N_NORMAL[b] / N_NORMAL[a],
                                 ratio_inv_m2=(a / b) ** 2))
with open(os.path.join(OUT, "scaling_check.csv"), "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(scaling_rows[0].keys()))
    w.writeheader(); w.writerows(scaling_rows)
with open(os.path.join(OUT, "n_power_targets.csv"), "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(curve_npowers[0].keys()))
    w.writeheader(); w.writerows(curve_npowers)

# MC spot checks of the curve (N/N* in {0.8, 0.9, 1.0, 1.1, 1.25}) main seed
spot_rows = []
for m in MARGINS:
    l1 = LBAR + m
    for g in (0.8, 0.9, 1.0, 1.1, 1.25):
        n = int(round(g * N_NORMAL[m]))
        x, _ = mc_power(n, l1, LBAR, P["seed_main"])
        cp, _, _ = decide_all(x, n, LBAR)
        ex = float(crit_and_power(np.array([n]), LBAR, l1)[2][0])
        spot_rows.append(dict(margin=m, N_over_Nnormal=g, N=n, power_MC_CP=cp.mean(), power_exact=ex,
                              z=(cp.mean() - ex) / math.sqrt(ex * (1 - ex) / TRIALS)))
with open(os.path.join(OUT, "power_curve_mc_spot.csv"), "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(spot_rows[0].keys()))
    w.writeheader(); w.writerows(spot_rows)

# ----------------------------------------------------------------------------- Part C (exploratory)
A = P["adv"]
T, S, AMAX, RUNS, EPS = A["T"], A["S"], A["amax"], A["runs"], A["eps_lamhat"]
LAM0, A0 = A["lam0"], A["a0"]
VMAX = int(math.ceil(A["vmax_frac"] * S))
V = int(round(LAM0 * S * T))
B = A0 * T

def adversary_plan(mode, p1=0, alt=None):
    """per-period violation placement (length T, sum <= V; adversary places as much as possible)."""
    v = np.zeros(T, dtype=np.int64)
    left = V
    if mode == "uniform":
        per = V / T
        v[:] = int(math.floor(per)); rem = V - int(math.floor(per)) * T
        v[:rem] += 1
        return v
    if mode in ("silence", "burst"):
        if mode == "burst":
            k = min(p1, T); v[:k] = VMAX; left = V - k * VMAX
        t = p1
        while left > 0 and t < T:
            q = min(VMAX, left); v[t] = q; left -= q; t += 1
        return v
    if mode == "alt":
        sb, ss = alt
        t = 0; phase = 0; cnt = 0; left = V
        while t < T and left > 0:
            if phase == 0:
                q = min(VMAX, left); v[t] = q; left -= q; cnt += 1
                if cnt >= sb: phase, cnt = 1, 0
            else:
                cnt += 1
                if cnt >= ss: phase, cnt = 0, 0
            t += 1
        return v
    raise ValueError(mode)

def simulate(vplan, rule, seed, runs=RUNS):
    """vectorised over runs. Returns mean expected detections per run (exact expectation given schedule),
    the realised intensity path (mean over runs), placed count."""
    informed = (MUT != "M3")   # M3 plants an UNINFORMED adversary (placement shuffled off the schedule)
    amin, amax, pace = rule["amin"], rule["amax"], rule["pace_k"]
    rng = np.random.default_rng([seed, int(hashlib.md5(json.dumps(rule, sort_keys=True).encode()).hexdigest()[:8], 16),
                                 int(vplan.sum()), int(vplan[:10].sum() * 1000 + vplan[-1])])
    b_rem = np.full(runs, float(B)); bdisc_rem = np.full(runs, float(B - amin * T))
    lamhat = np.full(runs, LAM0)
    cost = np.zeros(runs); path = np.zeros(T)
    vv = vplan if informed else rng.permutation(vplan)   # uninformed-shuffled variant (mutation M3)
    for t in range(T):
        vt = vv[t]
        if amin == amax:
            a = np.full(runs, float(amin))
        else:
            target = amin + (A0 - amin) * LAM0 / np.maximum(lamhat, EPS)
            if pace is not None and (T - t) > 0:
                target = np.minimum(target, amin + pace * np.maximum(bdisc_rem, 0) / (T - t))
            a = np.clip(np.minimum(target, amax), amin, amax)
            a = np.minimum(a, amin + np.maximum(bdisc_rem, 0))   # never spend discretionary budget we do not have
            a = np.minimum(a, np.maximum(b_rem, 0))
            a = np.where(b_rem < amin - 1e-9, 0.0, a)             # budget cannot fund the floor -> nothing
        a = np.minimum(a, S)
        pdet = np.minimum(a / S, 1.0)
        det = rng.binomial(int(vt), pdet) if vt > 0 else np.zeros(runs, dtype=np.int64)
        cost += det
        path[t] = a.mean()
        b_rem -= a; bdisc_rem -= (a - amin)
        if vt > 0:
            lamhat = np.where(a > 0, det / np.maximum(a, 1), lamhat)
        else:
            lamhat = np.where(a > 0, 0.0, lamhat)
    return cost.mean(), path, int(vplan.sum())

def greedy_floor(path_mean, vtot):
    """provable static floor: given schedule known in advance, min Σ v_t a_t s.t. Σv=V, v<=VMAX = sorted fill."""
    order = np.argsort(path_mean); left = vtot; c = 0.0
    for t in order:
        q = min(VMAX, left); c += q * min(path_mean[t], S) / S; left -= q
        if left <= 0: break
    return c

adv_rows = []; ts_rows = []
for rname, rule in A["rules"].items():
    uni_cost, uni_path, _ = simulate(adversary_plan("uniform"), rule, P["seed_main"])
    floor_uni = greedy_floor(uni_path, V)
    strategies = [("uniform", 0, None)]
    strategies += [("silence", s, None) for s in A["phase1_len"] if (V - 0) >= 0]
    strategies += [("burst", s, None) for s in A["phase1_len"]]
    strategies += [("alt", 0, tuple(ab)) for ab in A["alt_blocks"]]
    best = None
    for mode, p1, alt in strategies:
        plan = adversary_plan(mode, p1, alt)
        if plan.sum() < V:
            continue
        cost, path, placed = simulate(plan, rule, P["seed_main"])
        row = dict(rule=rname, strategy=mode, phase1=p1, alt=(str(alt) if alt else ""), placed=placed, placed_frac=placed / V,
                   cost=cost, cost_per_placed=cost / placed, ratio_to_uniform=cost / uni_cost if uni_cost > 0 else float("nan"),
                   path_min=path.min(), path_mean=path.mean(), floor_greedy_on_own_path=greedy_floor(path, placed))
        adv_rows.append(row)
        if mode != "uniform" and (best is None or row["ratio_to_uniform"] < best["ratio_to_uniform"]):
            best = row
        for t in range(T):
            ts_rows.append(dict(rule=rname, strategy=mode, phase1=p1, alt=(str(alt) if alt else ""), t=t, a_mean=path[t]))
    exh = (B - rule["amin"] * T) / (AMAX - rule["amin"]) if AMAX > rule["amin"] else 0.0
    bound_lo = rule["amin"] / A0
    print(f"C rule {rname}: uniform cost {uni_cost:.1f} ratio1 ; best informed {best['strategy']}/{best['phase1']}/{best['alt']} ratio {best['ratio_to_uniform']:.4f} ; "
          f"floor a_min/a0 {bound_lo:.3f} ; greedy floor on uniform path {floor_uni / uni_cost:.4f} ; discretionary-exhaust periods at cap {exh:.1f}, harvest periods needed {V / VMAX:.1f}", flush=True)
    for row in adv_rows:
        if row["rule"] == rname:
            row["uniform_cost"] = uni_cost
            row["floor_amin_over_a0"] = bound_lo
            row["greedy_floor_on_uniform_path_ratio"] = floor_uni / uni_cost
            row["exhaust_periods_at_cap"] = exh
            row["harvest_periods_needed"] = V / VMAX
            row["trivial_zero_attainable"] = bool(T - exh >= V / VMAX) if rule["amin"] == 0 else None
            row["best_informed"] = bool(best is not None and row is best)
# seed replication for the best strategy per rule
for rname, rule in A["rules"].items():
    rows = [r for r in adv_rows if r["rule"] == rname and r.get("best_informed")]
    if not rows:
        continue
    r0 = rows[0]
    plan = adversary_plan(r0["strategy"], r0["phase1"], eval(r0["alt"]) if r0["alt"] else None)
    for seed, sn in ((P["seed_defender"], "defender"), (P["seed_third"], "third")):
        c, _, _ = simulate(plan, rule, seed)
        cu, _, _ = simulate(adversary_plan("uniform"), rule, seed)
        adv_rows.append(dict(rule=rname, strategy=r0["strategy"] + "_replicate_" + sn, phase1=r0["phase1"], alt=r0["alt"], placed=V, placed_frac=1.0,
                             cost=c, cost_per_placed=c / V, ratio_to_uniform=c / cu, path_min=None, path_mean=None, floor_greedy_on_own_path=None,
                             uniform_cost=cu, floor_amin_over_a0=r0["floor_amin_over_a0"], greedy_floor_on_uniform_path_ratio=None,
                             exhaust_periods_at_cap=None, harvest_periods_needed=V / VMAX, trivial_zero_attainable=None, best_informed=False))
with open(os.path.join(OUT, "adv_schedule.csv"), "w", newline="") as f:
    keys = sorted({k for r in adv_rows for k in r}, key=lambda k: (k != "rule", k))
    w = csv.DictWriter(f, fieldnames=keys); w.writeheader(); w.writerows(adv_rows)
with open(os.path.join(OUT, "adv_timeseries.csv"), "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=["rule", "strategy", "phase1", "alt", "t", "a_mean"]); w.writeheader(); w.writerows(ts_rows)

# ----------------------------------------------------------------------------- verdicts
def sig2(x):
    if x <= 0:
        return "0"
    e = math.floor(math.log10(x)); f = x / 10 ** e
    f = math.floor(f + 0.5)
    if f >= 10:
        f /= 10; e += 1
    return f"{f:.1f}e{e}" if f != int(f) else f"{int(f)}e{e}"

checks = {}
rec = {r["margin"]: r for r in recompute_rows}
def parse_paper(s):
    return float(s.replace("×10", "e"))
checks["A1_paper_rounding"] = all(sig2(rec[m]["N_normal_unpooled"]) == sig2(parse_paper(P["paper_N"][str(m)])) or
                                  abs(rec[m]["N_normal_unpooled"] - parse_paper(P["paper_N"][str(m)])) / parse_paper(P["paper_N"][str(m)]) <= 0.05 for m in MARGINS)
checks["A2_d28a_normal_within_0.1pct"] = all(rec[m]["rel_diff_vs_d28a"] <= P["tol_vs_d28a_rel"] for m in MARGINS)
checks["A3_exact_N_002_eq_1964"] = (N_EXACT[0.02] == P["paper_N_exact_002"]) and (CRIT[0.02] == 301) and abs(rec[0.02]["size"] - 0.0497) <= 0.0001
checks["A4_exact_power_ge_target_no_smaller_N"] = all(rec[m]["power_exact"] >= POW and rec[m]["smaller_N_with_power_ge_target"] == 0 for m in MARGINS)
checks["A5_quadratic_scaling_within_5pct"] = all(abs(r["ratio_N_normal"] / r["ratio_inv_m2"] - 1) <= 0.05 for r in scaling_rows)
pm = [r for r in power_rows if r["N_tag"] in ("N_normal", "N_exact", "N_exact_eventlevel", "N_exact_p0.8") and r["decision"] in ("power", "size")]
checks["B1_MC_power_at_exact_N_within_tol"] = all(abs(r["power_CP"] - POW) <= P["tol_power_mc"] for r in pm if r["N_tag"] == "N_exact" and r["decision"] == "power")
checks["B2_MC_power_matches_exact_within_3se"] = all(abs(r["power_CP"] - r["exact"]) <= 3 * max(r["mc_se_CP"], 1e-9) + 1e-9 for r in pm if r["N_tag"] != "N_exact_p0.8")
checks["B3_size_at_lambda_bar_le_alpha_plus_tol"] = all(r["power_CP"] <= ALPHA + 0.01 for r in pm if r["decision"] == "size")
checks["B4_p0.8_MC_matches_exact_within_3se"] = all(abs(r["power_CP"] - r["exact"]) <= 3 * r["mc_se_CP"] for r in pm if r["N_tag"] == "N_exact_p0.8")
checks["B5_d28a_MC_0.78_at_N1934_within_tol"] = any(r["N_tag"] == "N_normal" and r["margin"] == 0.02 and r["decision"] == "power" and abs(r["power_CP"] - 0.780) <= 0.03 for r in pm)
adv_by_rule = {}
for rname in A["rules"]:
    rows = [r for r in adv_rows if r["rule"] == rname and r["strategy"] in ("silence", "burst", "alt")]
    adv_by_rule[rname] = min(rows, key=lambda r: r["ratio_to_uniform"]) if rows else None
checks["C1_informed_reduces_cost_vs_uniform_under_R1"] = adv_by_rule["R1_inverse_nofloor"] is not None and adv_by_rule["R1_inverse_nofloor"]["ratio_to_uniform"] < 0.5
checks["C2_flat_rule_gives_no_gain"] = adv_by_rule["R0_flat"] is not None and abs(adv_by_rule["R0_flat"]["ratio_to_uniform"] - 1) <= 0.02
checks["C3_ratio_respects_floor_bound"] = all(adv_by_rule[r]["ratio_to_uniform"] >= adv_by_rule[r]["floor_amin_over_a0"] - 0.02 for r in adv_by_rule if adv_by_rule[r])
verdict_A = "支持" if all(checks[k] for k in checks if k.startswith("A")) else "不支持"
verdict_B = "支持" if all(checks[k] for k in checks if k[:1] == "B" and k[1].isdigit()) else "不支持"
verdict_C = "探索完成" if all(checks[k] for k in checks if k.startswith("C")) else "探索(内部核对未过)"
verdict = f"A 复算:{verdict_A}｜B 功效:{verdict_B}（目标功效 80% 为实验假设）｜C 对手调度:{verdict_C}"
summary = dict(verdict=verdict, checks=checks, N_normal=N_NORMAL, N_exact=N_EXACT, crit=CRIT,
               best_by_rule={r: ({k: v for k, v in adv_by_rule[r].items() if k in ("strategy", "phase1", "alt", "ratio_to_uniform", "cost", "uniform_cost", "floor_amin_over_a0", "greedy_floor_on_uniform_path_ratio", "trivial_zero_attainable")} if adv_by_rule[r] else None) for r in A["rules"]},
               params=P, mutation=MUT, elapsed_s=time.time() - T0,
               versions=dict(python=sys.version.split()[0], numpy=np.__version__, scipy=__import__("scipy").__version__))
json.dump(summary, open(os.path.join(OUT, "summary.json"), "w"), ensure_ascii=False, indent=1, default=str)
log("verdict:", verdict)
for k, v in checks.items():
    log("  ", k, v)
