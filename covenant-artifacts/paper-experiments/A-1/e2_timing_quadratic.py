#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
A-1 (X39, 卷四 L1108 / 卷五 L475): E2 under strict generational timing.

Claim under test (paper L1108, flagged 【断言】 by the paper itself):
    "严格分代时 (2.2) 与 u 各乘 δ 因子，E2 变为 δ 的二次不等式，解仍在且连续依赖参数；定性结论全部不变"

Timing model (卷五 unified model (1.1)-(1.6)): curation γ(t) at generation t
 -> corpus P(t) -> product / market revenue at t+1.  V_i = Σ_t δ^t[Π_i(t) − κγ_i(t)],
Π_i(t) = μG(αγ_i(t−1) + βφ_shape P(t−1)).  Re-indexing the revenue stream:
    V_i = const + Σ_t δ^t [ δ·μG(αγ_i(t) + βφ_shape P(t)) − κγ_i(t) ].
=> effective per-generation payoff u^strict_i = δ·(revenue (2.1)) − κγ_i ; the private
   marginal (2.2) becomes δ·M^priv.  This is the only reading of "(2.2) 与 u 各乘 δ
   因子" that yields a *quadratic* in δ (if the whole u incl. cost were delayed, V
   would merely scale by δ and E2 would stay linear).

One-shot deviation (grim trigger; deviate to γ_i=0 at t; all γ=0 from t+1; MA4 audit):
    A := μG(α+βφ/N)  [(2.2)],   B := μG(α+βφ)
    V_C = ḡ(δB − κ)/(1−δ),      V_D = ḡ·δ(B−A)
    V_C ≥ V_D  ⟺  p(δ) := (B−A)δ² + Aδ − κ ≥ 0          (a = B−A, b = A, c = −κ)
    δ*_strict = (−A + √(A²+4(B−A)κ)) / (2(B−A)) = 2κ / (A + √(A²+4(B−A)κ))
    (synchronous baseline E2: δ*_sync = (κ−A)/(B−A))

Region (i)+(ii) of Theorem 7:  (i) B > κ   (ii) κ > A.

All judgements are exact (fractions.Fraction); floats are only used for δ* values and
for the finite-difference continuity check.  Single process, fixed seed.
"""
import csv
import json
import math
import os
import random
import sys
import time
from fractions import Fraction as F

SEED = 20261221
HERE = os.path.dirname(os.path.abspath(__file__))
N_ACCEPT_MAIN = 100_000          # in-region accepted samples (inventory card: 10^5)
N_ACCEPT_STRESS = 20_000         # wide / log-uniform stress set
PAPER_RAW_WINDOW = 40_000        # "论文口径 20,000 组并加倍": stats over first 40,000 raw draws
GRID_SUBSET = 10_000             # samples that get the full 99-point δ-grid OSDP sign check
FD_POINTS = 500                  # finite-difference continuity points

T0 = time.time()


# ----------------------------------------------------------------------------- model
def marginals(muG, alpha, beta, phi, N):
    """Exact A = (2.2) and B = social marginal."""
    A = muG * (alpha + beta * phi / N)
    B = muG * (alpha + beta * phi)
    return A, B


def coeffs(muG, alpha, beta, phi, N, kappa):
    A, B = marginals(muG, alpha, beta, phi, N)
    return B - A, A, -kappa          # a, b, c  of  aδ²+bδ+c ≥ 0


def in_region(muG, alpha, beta, phi, N, kappa):
    A, B = marginals(muG, alpha, beta, phi, N)
    return (B > kappa), (kappa > A)   # (i), (ii)


def poly(a, b, c, d):
    return a * d * d + b * d + c


def ospd_gap(A, B, kappa, d, gbar=F(1)):
    """Exact (1−δ)·(V_C − V_D)/ḡ from the strict-timing closed forms (geometric sums)."""
    V_C = gbar * (d * B - kappa) / (1 - d)
    V_D = gbar * d * (B - A)
    return (1 - d) * (V_C - V_D) / gbar


def ospd_truncated(A, B, kappa, d, gbar, T):
    """Direct evaluation of V_i = Σ_{t<T} δ^t[δ·r_i(t) − κγ_i(t)] from the sequence
    definition (no closed form): cooperation path vs one-shot deviation at t=0."""
    r_C = gbar * B
    r_D = gbar * (B - A)
    VC = sum((d ** t) * (d * r_C - kappa * gbar) for t in range(T))
    # deviation at t=0 (γ_i=0, cost 0): revenue at t=1 = δ·r_D ; all-zero from t=1 ⇒ nothing further
    VD = d * r_D
    return VC, VD


def delta_strict_float(A, B, kappa):
    a = float(B - A)
    Af, kf = float(A), float(kappa)
    D = Af * Af + 4.0 * a * kf
    r1 = (-Af + math.sqrt(D)) / (2.0 * a)
    r2 = 2.0 * kf / (Af + math.sqrt(D))
    return r1, r2, D


def delta_sync_float(A, B, kappa):
    return float((kappa - A) / (B - A))


# ----------------------------------------------------------------------------- checker
def check_sample(muG, alpha, beta, phi, N, kappa, grid=False):
    """Exact closure check for one parameter point.  Returns (ok, reasons, info)."""
    reasons = []
    A, B = marginals(muG, alpha, beta, phi, N)
    ci, cii = in_region(muG, alpha, beta, phi, N, kappa)
    if not ci:
        reasons.append("violates (i): B<=kappa")
    if not cii:
        reasons.append("violates (ii): kappa<=A")
    a, b, c = coeffs(muG, alpha, beta, phi, N, kappa)
    if not a > 0:
        reasons.append("degenerate: a=B-A<=0 (not a quadratic)")
    D = b * b - 4 * a * c
    if not D > 0:
        reasons.append("no real root: D<=0")
    p0, p1 = poly(a, b, c, F(0)), poly(a, b, c, F(1))
    if not p0 < 0:
        reasons.append("p(0)>=0")
    if not p1 > 0:
        reasons.append("p(1)<=0 : root not in (0,1)")

    info = {}
    if not reasons:
        r1, r2, Df = delta_strict_float(A, B, kappa)
        if abs(r1 - r2) > 1e-12:
            reasons.append("two closed forms of δ* disagree >1e-12")
        if not (0.0 < r1 < 1.0):
            reasons.append("float δ* outside (0,1)")
        df = F(r1)
        eps = F(1, 10 ** 9)
        if not (poly(a, b, c, df - eps) < 0 < poly(a, b, c, df + eps)):
            reasons.append("bracket check failed: p(δ*−1e-9)<0<p(δ*+1e-9)")
        # synchronous E2 must be strictly below the strict-timing root (exact identity)
        ds = (kappa - A) / (B - A)
        if poly(a, b, c, ds) != kappa * (kappa - B) / (B - A):
            reasons.append("identity p(δ_sync)=κ(κ−B)/(B−A) fails")
        if not poly(a, b, c, ds) < 0:
            reasons.append("δ_sync not below δ*_strict")
        # one-shot-deviation identity from the explicit timing (exact, 3 rational δ ⇒ quadratic identity)
        for d in (F(1, 7), F(1, 3), F(5, 9)):
            if ospd_gap(A, B, kappa, d) != poly(a, b, c, d):
                reasons.append("OSDP gap ≠ aδ²+bδ+c at δ=%s" % d)
                break
        # target curation level ḡγ cancels
        if ospd_gap(A, B, kappa, F(2, 7), F(3, 7)) != poly(a, b, c, F(2, 7)):
            reasons.append("ḡγ does not cancel")
        # punishment path (all 0) is a stage Nash: δ·A < κ on [0,1)
        if not (F(999, 1000) * A < kappa and A < kappa):
            reasons.append("punishment path not stage Nash")
        # monotonicity in N for α=0: exact ⟺ x=κ/c<1  ⟺ 1+4xN(N−1) > (1+2x(N−1))²
        mono_exact = None
        if alpha == 0:
            cpub = B
            x = kappa / cpub
            lhs = 1 + 4 * x * N * (N - 1)
            rhs = (1 + 2 * x * (N - 1)) ** 2
            mono_exact = (lhs > rhs)
            if mono_exact != (x < 1):
                reasons.append("monotonicity exact identity fails")
            dN = delta_strict_float(*marginals(muG, alpha, beta, phi, N), kappa)[0]
            dN1 = delta_strict_float(*marginals(muG, alpha, beta, phi, N + 1), kappa)[0]
            if not dN1 > dN:
                reasons.append("δ*(N+1) <= δ*(N) for α=0 (float)")
        if grid:
            bad = 0
            for k in range(1, 100):
                d = F(k, 100)
                holds = ospd_gap(A, B, kappa, d) >= 0
                predicted = d >= df - eps
                if holds != predicted:
                    bad += 1
            if bad:
                reasons.append("δ-grid OSDP sign disagrees with δ* on %d points" % bad)
        info = dict(A=float(A), B=float(B), a=float(a), D=float(D), delta_sync=float(ds),
                    delta_strict=r1, mono_exact=mono_exact)
    return (len(reasons) == 0), reasons, info


# ----------------------------------------------------------------------------- samplers
def draw_main(rnd):
    N = rnd.randint(2, 50)
    muG = F(rnd.randint(0, 2000), 1000)
    alpha = F(rnd.randint(0, 2000), 1000)
    beta = F(rnd.randint(0, 2000), 1000)
    phi = F(rnd.randint(0, 2000), 1000)
    kappa = F(rnd.randint(0, 2000), 1000)
    return muG, alpha, beta, phi, N, kappa


def loguni(rnd, lo, hi):
    """log-uniform float in [lo,hi] returned as an exact Fraction with 6 decimals."""
    v = math.exp(rnd.uniform(math.log(lo), math.log(hi)))
    return F(int(round(v * 1_000_000)), 1_000_000)


def draw_stress(rnd):
    N = int(round(math.exp(rnd.uniform(math.log(2), math.log(10_000)))))
    muG = loguni(rnd, 1e-3, 1e3)
    kappa = loguni(rnd, 1e-3, 1e3)
    alpha = F(rnd.randint(0, 2000), 1000)
    beta = F(rnd.randint(0, 2000), 1000)
    phi = F(rnd.randint(0, 2000), 1000)
    return muG, alpha, beta, phi, N, kappa


# ----------------------------------------------------------------------------- runs
def run_set(name, sampler, n_accept, rnd, paper_window=False):
    rows = []
    raw = 0
    accepted = 0
    failures = []
    fail_reasons = {}
    paper_win = dict(raw=0, accepted=0, failed=0)
    a0_inc = a0_dec = 0
    al_inc = al_dec = 0
    while accepted < n_accept:
        muG, alpha, beta, phi, N, kappa = sampler(rnd)
        raw += 1
        ci, cii = in_region(muG, alpha, beta, phi, N, kappa)
        if not (ci and cii):
            if paper_window and raw <= PAPER_RAW_WINDOW:
                paper_win["raw"] += 1
            continue
        accepted += 1
        ok, reasons, info = check_sample(muG, alpha, beta, phi, N, kappa,
                                         grid=(accepted <= GRID_SUBSET))
        if paper_window and raw <= PAPER_RAW_WINDOW:
            paper_win["raw"] += 1
            paper_win["accepted"] += 1
            paper_win["failed"] += (0 if ok else 1)
        if not ok:
            failures.append((raw, muG, alpha, beta, phi, N, kappa, reasons))
            for r in reasons:
                fail_reasons[r] = fail_reasons.get(r, 0) + 1
        else:
            if alpha == 0:
                dN = info["delta_strict"]
                dN1 = delta_strict_float(*marginals(muG, alpha, beta, phi, N + 1), kappa)[0]
                a0_inc += dN1 > dN
                a0_dec += dN1 <= dN
            else:
                dN = info["delta_strict"]
                dN1 = delta_strict_float(*marginals(muG, alpha, beta, phi, N + 1), kappa)[0]
                al_inc += dN1 > dN
                al_dec += dN1 <= dN
        rows.append((raw, N, float(muG), float(alpha), float(beta), float(phi), float(kappa),
                     info.get("A"), info.get("B"), info.get("a"), info.get("D"),
                     info.get("delta_sync"), info.get("delta_strict"), int(ok), ";".join(reasons)))
    return rows, raw, failures, fail_reasons, paper_win, (a0_inc, a0_dec, al_inc, al_dec)


def continuity_check(rnd, rows):
    """Finite-difference continuity of δ*_strict(θ) in (μG, α, β, φ, κ, N-as-real)."""
    base = (F(1), F(0), F(1), F(1, 2), 8, F(3, 10))   # paper numerical example
    pts = [base]
    pick = rnd.sample(rows, FD_POINTS)
    for r in pick:
        pts.append((F(r[2]).limit_denominator(10**9), F(r[3]).limit_denominator(10**9),
                    F(r[4]).limit_denominator(10**9), F(r[5]).limit_denominator(10**9),
                    int(r[1]), F(r[6]).limit_denominator(10**9)))
    hs = [1e-3, 1e-4, 1e-5, 1e-6]
    names = ["muG", "alpha", "beta", "phi_shape", "N(real)", "kappa"]
    worst_slope = {n: 0.0 for n in names}
    worst_unstable = {n: 0.0 for n in names}
    base_slope = {}
    n_eval = [0]
    for ip, pt in enumerate(pts):
        theta = [float(x) for x in pt]          # [muG, alpha, beta, phi, N, kappa]

        def dstar(v):
            Ap, Bp = marginals(*[F(x).limit_denominator(10 ** 12) for x in v[:5]])
            if not (Bp > F(v[5]).limit_denominator(10 ** 12) > Ap):   # stay inside region (i)+(ii)
                return None
            n_eval[0] += 1
            return delta_strict_float(Ap, Bp, F(v[5]).limit_denominator(10 ** 12))[0]

        for j in range(6):
            slopes = []
            for h in hs:
                tp = list(theta); tm = list(theta)
                tp[j] += h; tm[j] -= h
                dp, dm = dstar(tp), dstar(tm)
                slopes.append(None if (dp is None or dm is None) else (dp - dm) / (2 * h))
            good = [s for s in slopes if s is not None]
            if len(good) < 2:
                continue
            worst_slope[names[j]] = max(worst_slope[names[j]], max(abs(s) for s in good))
            if all(s is not None for s in slopes):
                worst_unstable[names[j]] = max(worst_unstable[names[j]], abs(slopes[1] - slopes[3]))
            if ip == 0:
                base_slope[names[j]] = slopes
    return worst_slope, worst_unstable, len(pts), n_eval[0], base_slope


def boundary_and_limits():
    out = {}
    # baseline exact
    muG, alpha, beta, phi, N, kappa = F(1), F(0), F(1), F(1, 2), 8, F(3, 10)
    A, B = marginals(muG, alpha, beta, phi, N)
    a, b, c = coeffs(muG, alpha, beta, phi, N, kappa)
    ds = (kappa - A) / (B - A)
    r1, r2, D = delta_strict_float(A, B, kappa)
    out["baseline"] = dict(A=str(A), B=str(B), a=str(a), b=str(b), c=str(c), D_exact=str(b * b - 4 * a * c),
                           D=D, delta_sync=str(ds), delta_sync_f=float(ds), delta_strict=r1,
                           gap=r1 - float(ds), lean_19_35=19.0 / 35.0)
    # κ → B⁻  and κ → A⁺  (baseline shape)
    seq = []
    for k in range(1, 13):
        e = F(1, 10 ** k)
        kB = B - e; kA = A + e
        seq.append(dict(k=k, kappa_to_B=dict(strict=delta_strict_float(A, B, kB)[0], sync=delta_sync_float(A, B, kB)),
                        kappa_to_A=dict(strict=delta_strict_float(A, B, kA)[0], sync=delta_sync_float(A, B, kA))))
    # exact closed form of lim_{κ→A⁺} δ*_strict = (−A+√(A(4B−3A)))/(2(B−A))   (A>0 in region)
    lim_A = (-float(A) + math.sqrt(float(A * (4 * B - 3 * A)))) / (2 * float(B - A))
    out["boundary"] = seq
    out["limit_kappa_to_A"] = dict(closed_form=lim_A, closed_form_exact="(−A+√(A(4B−3A)))/(2(B−A))",
                                   numeric_at_k12=seq[-1]["kappa_to_A"]["strict"])
    # N → ∞ for α = 0:  δ*(N) = [√(1+4N(N−1)x) − 1] / (2(N−1)),  x = κ/(μGβφ)
    lim = []
    for x in [F(1, 20), F(1, 10), F(1, 5), F(1, 3), F(1, 2), F(2, 3), F(9, 10)]:
        Nmin = int(math.ceil(1 / float(x))) + 1
        grid = sorted({n for n in (Nmin, 10, 100, 10_000, 1_000_000) if n >= Nmin})
        dN = [delta_strict_float(*marginals(F(1), F(0), F(1), F(1), n), x)[0] for n in grid]
        mono = all(dN[i] < dN[i + 1] for i in range(len(dN) - 1))
        # exact monotonicity step at Nmin: 1+4xN(N−1) > (1+2x(N−1))²  ⟺  x<1
        N0 = F(grid[0])
        mono_exact = (1 + 4 * x * N0 * (N0 - 1)) > (1 + 2 * x * (N0 - 1)) ** 2
        lim.append(dict(x=float(x), Nmin=Nmin, grid=grid, delta_on_grid=dN,
                        sqrt_x=math.sqrt(float(x)), paper_limit_x=float(x),
                        monotone_float=mono, mono_exact_at_Nmin=mono_exact,
                        rel_gap_sqrt_x=abs(dN[-1] - math.sqrt(float(x))) / math.sqrt(float(x))))
    out["N_limit_alpha0"] = lim
    return out


# ----------------------------------------------------------------------------- mutation (self-proof)
def mutation_tests():
    """Plant violations that the checker MUST catch.  Returns list of (name, caught, reasons)."""
    base = dict(muG=F(1), alpha=F(0), beta=F(1), phi=F(1, 2), N=8, kappa=F(3, 10))
    cases = []
    # M1: κ > B  (violates (i))  -> root not in (0,1)
    c = dict(base); c["kappa"] = F(3, 5); cases.append(("M1 κ=0.6>B=0.5 violates (i)", c))
    # M2: κ < A  (violates (ii)) -> out of region
    c = dict(base); c["kappa"] = F(1, 20); cases.append(("M2 κ=0.05<A=0.0625 violates (ii)", c))
    # M3: βφ=0 -> a=0 degenerate (not a quadratic)
    c = dict(base); c["phi"] = F(0); c["alpha"] = F(1, 2); c["kappa"] = F(3, 10); cases.append(("M3 βφ=0 → a=0", c))
    # M4: N=1 -> A=B, region empty / degenerate
    c = dict(base); c["N"] = 1; cases.append(("M4 N=1 → A=B", c))
    # M5: μG=0 -> A=B=0
    c = dict(base); c["muG"] = F(0); cases.append(("M5 μG=0 → A=B=0", c))
    # M6: κ=0 -> p(0)=0
    c = dict(base); c["kappa"] = F(0); cases.append(("M6 κ=0 → p(0)=0", c))
    # M7: synchronous E2 root presented as if it were the strict root -> must fail back-substitution
    muG, alpha, beta, phi, N, kappa = base["muG"], base["alpha"], base["beta"], base["phi"], base["N"], base["kappa"]
    A, B = marginals(muG, alpha, beta, phi, N)
    a, b, c_ = coeffs(muG, alpha, beta, phi, N, kappa)
    ds = (kappa - A) / (B - A)
    caught = poly(a, b, c_, ds) >= 0        # if p(δ_sync) ≥ 0 the planted error would slip through
    cases.append(("M7 δ_sync=19/35 fed as strict root (p(δ)≥0 back-substitution)",
                  dict(base, _custom=("backsub", ds), _caught=not caught)))
    # M8: strict root shrunk by 1% -> must be flagged as below the root
    r1 = delta_strict_float(A, B, kappa)[0]
    caught8 = poly(a, b, c_, F(r1 * 0.99)) >= 0
    cases.append(("M8 δ*×0.99 fed as root", dict(base, _custom=("backsub", F(r1 * 0.99)), _caught=not caught8)))
    # M9: wrong coefficient sign (a → −a) presented as the quadratic
    r_wrong = (-A + math.sqrt(float(A * A + 4 * (B - A) * kappa))) / (-2.0 * float(B - A))
    caught9 = not (0.0 < r_wrong < 1.0)
    cases.append(("M9 sign-flipped a → root negative", dict(base, _custom=("range", r_wrong), _caught=caught9)))
    results = []
    for name, c in cases:
        if "_custom" in c:
            results.append((name, c["_caught"], ["custom probe: " + c["_custom"][0]]))
        else:
            ok, reasons, _ = check_sample(**c)
            results.append((name, not ok, reasons))
    return results


# ----------------------------------------------------------------------------- main
def main():
    rnd = random.Random(SEED)
    summary = dict(seed=SEED, python=sys.version.split()[0])

    # ---- baseline exact
    bl = boundary_and_limits()
    summary["baseline"] = bl["baseline"]
    summary["limit_kappa_to_A"] = bl["limit_kappa_to_A"]
    summary["N_limit_alpha0"] = bl["N_limit_alpha0"]
    summary["boundary"] = bl["boundary"]

    # ---- main run
    t = time.time()
    rows, raw, failures, fail_reasons, paper_win, mono = run_set("main", draw_main, N_ACCEPT_MAIN, rnd, paper_window=True)
    summary["main"] = dict(accepted=len(rows), raw_draws=raw, acceptance_rate=len(rows) / raw,
                           failures=len(failures), fail_reasons=fail_reasons,
                           paper_window=paper_win,
                           mono_alpha0=dict(inc=mono[0], dec=mono[1]), mono_alpha_pos=dict(inc=mono[2], dec=mono[3]),
                           seconds=time.time() - t)
    with open(os.path.join(HERE, "samples.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["raw_idx", "N", "muG", "alpha", "beta", "phi_shape", "kappa", "A_(2.2)", "B", "a=B-A", "D",
                    "delta_sync_E2", "delta_strict", "passed", "reasons"])
        w.writerows(rows)
    with open(os.path.join(HERE, "counterexamples.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["raw_idx", "N", "muG", "alpha", "beta", "phi_shape", "kappa", "reasons"])
        for f in failures:
            w.writerow([f[0], f[5], str(f[1]), str(f[2]), str(f[3]), str(f[4]), str(f[6]), ";".join(f[7])])

    # ---- stress run (wide / log-uniform domain)
    t = time.time()
    rows2, raw2, failures2, fail_reasons2, _, mono2 = run_set("stress", draw_stress, N_ACCEPT_STRESS, rnd)
    summary["stress"] = dict(accepted=len(rows2), raw_draws=raw2, failures=len(failures2), fail_reasons=fail_reasons2,
                             mono_alpha0=dict(inc=mono2[0], dec=mono2[1]), mono_alpha_pos=dict(inc=mono2[2], dec=mono2[3]),
                             seconds=time.time() - t,
                             N_max=max(r[1] for r in rows2), muG_min=min(r[2] for r in rows2), muG_max=max(r[2] for r in rows2),
                             kappa_min=min(r[6] for r in rows2), kappa_max=max(r[6] for r in rows2))
    with open(os.path.join(HERE, "samples_stress.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["raw_idx", "N", "muG", "alpha", "beta", "phi_shape", "kappa", "A_(2.2)", "B", "a=B-A", "D",
                    "delta_sync_E2", "delta_strict", "passed", "reasons"])
        w.writerows(rows2)

    # ---- continuity (finite differences)
    t = time.time()
    worst_slope, worst_unstable, npts, n_eval, base_slope = continuity_check(rnd, rows)
    summary["continuity"] = dict(points=npts, params=list(worst_slope.keys()), max_abs_slope=worst_slope,
                                 max_FD_instability_h1e4_vs_h1e6=worst_unstable, baseline_slopes=base_slope,
                                 evals=n_eval, seconds=time.time() - t)

    # ---- truncated-sequence cross-check of the closed forms at the baseline (δ = 1/2, T = 400)
    muG, alpha, beta, phi, N, kappa = F(1), F(0), F(1), F(1, 2), 8, F(3, 10)
    A, B = marginals(muG, alpha, beta, phi, N)
    VC, VD = ospd_truncated(A, B, kappa, F(1, 2), F(1), 400)
    VC_closed = (F(1, 2) * B - kappa) / (1 - F(1, 2))
    VD_closed = F(1, 2) * (B - A)
    summary["truncated_sequence_check"] = dict(
        VC_truncated_T400=float(VC), VC_closed=float(VC_closed), VD_truncated=float(VD), VD_closed=float(VD_closed),
        VC_abs_err=float(abs(VC - VC_closed)), VD_abs_err=float(abs(VD - VD_closed)),
        p_half=float(poly(*(coeffs(muG, alpha, beta, phi, N, kappa)), F(1, 2))))

    # ---- mutation self-proof
    t = time.time()
    mut = mutation_tests()
    summary["mutation_tests"] = [dict(name=n, caught=c, reasons=r) for n, c, r in mut]
    summary["mutation_all_caught"] = all(c for _, c, _ in mut)
    summary["mutation_seconds"] = time.time() - t

    summary["runtime_s_total"] = time.time() - T0
    with open(os.path.join(HERE, "summary.json"), "w") as fh:
        json.dump(summary, fh, indent=1, ensure_ascii=False)
    print(json.dumps({k: v for k, v in summary.items() if k not in ("boundary",)}, indent=1, ensure_ascii=False))
    print("BOUNDARY:", json.dumps(summary["boundary"], indent=0))
    if not summary["mutation_all_caught"]:
        print("MUTATION SELF-PROOF FAILED", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
