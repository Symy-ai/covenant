#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
A-16 (卷五 §1.4, 式 (1.5) 后): 「替代设定（纯替代性需求 σ_i=1/N+μ(s_i−s̄)）只把下文不等式中的
(α+βφ/N) 乘 (1−1/N)，定性结论不变【断言】」.

Baseline (A-1):  A = μG(α+βφ/N) [(2.2)],  B = μG(α+βφ),  region (i) B>κ, (ii) κ>A
    sync E2        δ_sync   = (κ−A)/(B−A)
    strict timing   p(δ) = (B−A)δ² + Aδ − κ ≥ 0,  δ*_strict = (−A+√(A²+4(B−A)κ))/(2(B−A))

Readings of the sentence (see plan.md §1), λ := 1−1/N:
    R1 (literal):  every μG(α+βφ/N) → λ·μG(α+βφ/N);  μG(α+βφ) untouched.  A₁=λA, B₁=B
    R2 (brief):    a' = μGβφ(N−1)²/N² = λ(B−A), b' = λA  (⇒ B₂=λB);  region kept on ORIGINAL A, B
    R3 (exact):    derive from σ_i with s_j = αγ_j+βφP for all j, s̄ = mean_j s_j:
                   u_i = μG(s_i−s̄) − κγ_i = μGα(γ_i−P) − κγ_i  ⇒ ∂u_i/∂γ_i = μGαλ − κ  (βφ cancels)

All judgements exact (fractions.Fraction); floats only for δ* values, closed-form cross-checks
and the finite-difference continuity check.  Single process, fixed seeds (seed.json).
Usage: python e2_alt_setting.py [OUT_DIR]
"""
import csv
import hashlib
import json
import math
import os
import random
import sys
import time
from fractions import Fraction as F

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else HERE
os.makedirs(OUT, exist_ok=True)
A1_DIR = os.path.join(os.path.dirname(HERE), "A-1")

BASE_SEED = 20261224            # A-16
SAMPLER_SEED = 20261221         # = A-1's seed, on purpose: same in-region sample points
N_ACCEPT_MAIN = 100_000
N_ACCEPT_STRESS = 20_000
PAPER_RAW_WINDOW = 40_000
GRID_SUBSET = 10_000
FD_POINTS = 300
R3_PROFILES = 20_000
R3_ALPHA0 = 10_000               # dedicated α=0 profiles for the T2 (N̄) comparison
TOL = 1e-12
T0 = time.time()


def sub_seed(key):
    return int(hashlib.md5(repr((BASE_SEED, key)).encode()).hexdigest()[:8], 16)


# ----------------------------------------------------------------------------- model
def marginals(muG, alpha, beta, phi, N):
    A = muG * (alpha + beta * phi / N)
    B = muG * (alpha + beta * phi)
    return A, B


def variant_AB(A, B, N, v):
    lam = F(N - 1, N)
    if v == "R0":
        return A, B
    if v == "R1":
        return lam * A, B
    if v == "R2":
        return lam * A, lam * B
    raise ValueError(v)


def coeffs(A, B):
    return B - A, A          # a, b  of  aδ² + bδ − κ


def poly(a, b, kappa, d):
    return a * d * d + b * d - kappa


def ospd_gap(A, B, kappa, d, gbar=F(1)):
    """(1−δ)(V_C−V_D)/ḡ from the strict-timing closed forms for a variant with (A,B)."""
    V_C = gbar * (d * B - kappa) / (1 - d)
    V_D = gbar * d * (B - A)
    return (1 - d) * (V_C - V_D) / gbar


def delta_strict_float(A, B, kappa):
    a = float(B - A)
    Af, kf = float(A), float(kappa)
    D = Af * Af + 4.0 * a * kf
    r1 = (-Af + math.sqrt(D)) / (2.0 * a)
    r2 = 2.0 * kf / (Af + math.sqrt(D))
    return r1, r2, D


def delta_sync(A, B, kappa):
    return (kappa - A) / (B - A)


def resid_ok(a, b, kappa, root):
    """Back-substitution test of a float root into aδ²+bδ−κ (relative tolerance TOL)."""
    r = F(root)
    res = poly(a, b, kappa, r)
    return abs(res) <= F(1, 10 ** 12) * (abs(a) + abs(b) + abs(kappa))


def root_upper(a, b, kappa, prec=60):
    """Exact Fraction UPPER bound (prec digits) of the positive root of aδ²+bδ−κ=0 (a>0, κ>0)."""
    D = b * b + 4 * a * kappa
    num = D.numerator * 10 ** (2 * prec)
    s = math.isqrt(num // D.denominator)
    sq = F(s, 10 ** prec)
    while sq * sq < D:
        s += 1
        sq = F(s, 10 ** prec)
    return (-b + sq) / (2 * a)


# ----------------------------------------------------------------------------- per-sample checker
def check_sample(muG, alpha, beta, phi, N, kappa, grid=False):
    """Exact checks for one parameter point under R1 and R2.  Returns (ok, reasons, info)."""
    reasons = []
    A, B = marginals(muG, alpha, beta, phi, N)
    lam = F(N - 1, N)
    ci, cii = (B > kappa), (kappa > A)
    if N < 2:
        reasons.append("degenerate: N<2 (lambda=0)")
    if not ci:
        reasons.append("violates (i): B<=kappa")
    if not cii:
        reasons.append("violates (ii): kappa<=A")
    if not (A > 0 and B > A):
        reasons.append("degenerate: B<=A or A<=0 (empty region)")
    r2_band = (kappa >= lam * B)          # inside original region (i)(ii) but outside R2's (i')
    info = dict(A=float(A), B=float(B), lam=float(lam), r2_band=r2_band)
    if reasons:
        return False, reasons, info

    a0, b0 = coeffs(A, B)
    AB = {}
    for v in ("R1", "R2"):
        Av, Bv = variant_AB(A, B, N, v)
        a, b = coeffs(Av, Bv)
        D = b * b + 4 * a * kappa
        p0, p1 = poly(a, b, kappa, F(0)), poly(a, b, kappa, F(1))
        if not a > 0:
            reasons.append("%s: a<=0 not a quadratic" % v)
        if not D > 0:
            reasons.append("%s: discriminant<=0" % v)
        if not p0 < 0:
            reasons.append("%s: p(0)>=0" % v)
        if p1 <= 0:
            if v == "R2" and r2_band:
                pass                 # predicted by the plan: D1 fails for R2 on the band κ∈[λB,B)
            else:
                reasons.append("%s: p(1)<=0 root not in (0,1)" % v)
        ds = delta_sync(Av, Bv, kappa)
        r1, r2, Df = delta_strict_float(Av, Bv, kappa)
        if abs(r1 - r2) > 1e-12:
            reasons.append("%s: two closed forms of δ* disagree >1e-12" % v)
        if not resid_ok(a, b, kappa, r1):
            reasons.append("%s: root back-substitution residual >1e-12" % v)
        if poly(a, b, kappa, ds) != -kappa * (1 - ds):
            reasons.append("%s: identity p(δ_sync)=−κ(1−δ_sync) fails" % v)
        if not (ds < r1 < 1.0) and not (v == "R2" and r2_band):
            reasons.append("%s: δ_sync<δ*<1 fails" % v)
        if v == "R2" and r2_band and not (r1 >= 1.0):
            reasons.append("R2: band sample but root <1 (prediction wrong)")
        AB[v] = dict(A=Av, B=Bv, a=a, b=b, D=D, ds=ds, r1=r1, Df=Df)
    if reasons:
        return False, reasons, info

    # ---- exact identities that carry the ordering predictions (plan §2 D3)
    ds0 = delta_sync(A, B, kappa)
    r0 = delta_strict_float(A, B, kappa)[0]
    if not (ds0 < AB["R1"]["ds"] < AB["R2"]["ds"]):
        reasons.append("sync ordering δ_sync<δ₁sync<δ₂sync fails")
    for d in (F(1, 7), F(1, 3), F(5, 9)):
        if poly(a0, b0, kappa, d) - poly(AB["R1"]["a"], AB["R1"]["b"], kappa, d) != (A / N) * d * (1 - d):
            reasons.append("identity p−p₁=(A/N)δ(1−δ) fails at δ=%s" % d)
            break
    for d in (F(1, 7), F(1, 3), F(5, 9)):
        if poly(AB["R1"]["a"], AB["R1"]["b"], kappa, d) - poly(AB["R2"]["a"], AB["R2"]["b"], kappa, d) != (B / N) * d * d:
            reasons.append("identity p₁−p₂=(B/N)δ² fails at δ=%s" % d)
            break
    # exact ordering via a 60-digit upper bound of a root: r_up ≥ root, p_other(r_up) < 0 ⇒ root_other > r_up ≥ root
    r0u = root_upper(a0, b0, kappa)
    r1u = root_upper(AB["R1"]["a"], AB["R1"]["b"], kappa)
    if not poly(AB["R1"]["a"], AB["R1"]["b"], kappa, r0u) < 0:
        reasons.append("δ₁*>δ*_strict fails (p₁(r_up(δ*))≥0)")
    if not poly(AB["R2"]["a"], AB["R2"]["b"], kappa, r0u) < 0:
        reasons.append("δ₂*>δ*_strict fails (p₂(r_up(δ*))≥0)")
    if not r2_band and not poly(AB["R2"]["a"], AB["R2"]["b"], kappa, r1u) < 0:
        reasons.append("δ₂*>δ₁* fails (p₂(r_up(δ₁*))≥0)")
    # float bracket corroboration (δ*+1e−9); reported separately, not a pass/fail criterion near κ→B
    def eps_for(x):
        return min(F(1, 10 ** 9), F(x) / 2, (1 - F(x)) / 2)
    info["bracket_unresolved"] = int(not poly(AB["R1"]["a"], AB["R1"]["b"], kappa, F(r0) + eps_for(r0)) < 0)
    # ---- OSDP gap (one-shot deviation, strict timing) equals the quadratic for each variant
    for v in ("R1", "R2"):
        Av, Bv = AB[v]["A"], AB[v]["B"]
        for d in (F(1, 7), F(1, 3), F(5, 9)):
            if ospd_gap(Av, Bv, kappa, d) != poly(AB[v]["a"], AB[v]["b"], kappa, d):
                reasons.append("%s: OSDP gap ≠ quadratic at δ=%s" % (v, d))
                break
        if ospd_gap(Av, Bv, kappa, F(2, 7), F(3, 7)) != poly(AB[v]["a"], AB[v]["b"], kappa, F(2, 7)):
            reasons.append("%s: ḡγ does not cancel" % v)
    # ---- δ-grid OSDP sign check (exact) against the float root
    if grid:
        for v in ("R1", "R2"):
            if v == "R2" and r2_band:
                continue
            Av, Bv = AB[v]["A"], AB[v]["B"]
            bad = 0
            for k in range(1, 100):
                d = F(k, 100)
                holds = ospd_gap(Av, Bv, kappa, d) >= 0
                predicted = d >= F(AB[v]["r1"]) - F(1, 10 ** 9)
                if holds != predicted:
                    bad += 1
            if bad:
                reasons.append("%s: δ-grid OSDP sign disagrees with δ* on %d points" % (v, bad))

    info.update(a_R0=float(a0), b_R0=float(b0), delta_sync_A1=ds0, delta_strict_A1=r0)
    for v in ("R1", "R2"):
        info[v] = dict(a=AB[v]["a"], b=AB[v]["b"], D=AB[v]["D"], ds=AB[v]["ds"], r1=AB[v]["r1"])
    return (len(reasons) == 0), reasons, info


# ----------------------------------------------------------------------------- samplers (verbatim A-1)
def draw_main(rnd):
    N = rnd.randint(2, 50)
    muG = F(rnd.randint(0, 2000), 1000)
    alpha = F(rnd.randint(0, 2000), 1000)
    beta = F(rnd.randint(0, 2000), 1000)
    phi = F(rnd.randint(0, 2000), 1000)
    kappa = F(rnd.randint(0, 2000), 1000)
    return muG, alpha, beta, phi, N, kappa


def loguni(rnd, lo, hi):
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


HEADER = ["raw_idx", "N", "muG", "alpha", "beta", "phi_shape", "kappa", "A_(2.2)", "B", "lambda", "R2_kappa_lt_lambdaB",
          "a_R1", "b_R1", "D_R1", "delta_sync_R1", "delta_strict_R1",
          "a_R2", "b_R2", "D_R2", "delta_sync_R2", "delta_strict_R2",
          "delta_sync_A1", "delta_strict_A1", "passed", "reasons"]


def row_of(raw, p, info, ok, reasons):
    muG, alpha, beta, phi, N, kappa = p
    lam = F(N - 1, N) if N >= 1 else F(0)
    return [raw, N, float(muG), float(alpha), float(beta), float(phi), float(kappa),
            info.get("A"), info.get("B"), float(lam), int(not info.get("r2_band", False)),
            float(info["R1"]["a"]) if "R1" in info else None, float(info["R1"]["b"]) if "R1" in info else None,
            float(info["R1"]["D"]) if "R1" in info else None,
            float(info["R1"]["ds"]) if "R1" in info else None, info["R1"]["r1"] if "R1" in info else None,
            float(info["R2"]["a"]) if "R2" in info else None, float(info["R2"]["b"]) if "R2" in info else None,
            float(info["R2"]["D"]) if "R2" in info else None,
            float(info["R2"]["ds"]) if "R2" in info else None, info["R2"]["r1"] if "R2" in info else None,
            float(info["delta_sync_A1"]) if "delta_sync_A1" in info else None,
            info.get("delta_strict_A1"), int(ok), ";".join(reasons)]


def run_set(sampler, n_accept, rnd, paper_window=False):
    rows, raw, accepted, failures, fail_reasons = [], 0, 0, [], {}
    paper_win = dict(raw=0, accepted=0, failed=0)
    n_band = 0
    n_bracket = 0
    n_alpha0 = 0
    while accepted < n_accept:
        p = sampler(rnd)
        raw += 1
        muG, alpha, beta, phi, N, kappa = p
        A, B = marginals(muG, alpha, beta, phi, N)
        if not ((B > kappa) and (kappa > A)):
            if paper_window and raw <= PAPER_RAW_WINDOW:
                paper_win["raw"] += 1
            continue
        accepted += 1
        ok, reasons, info = check_sample(*p, grid=(accepted <= GRID_SUBSET))
        if paper_window and raw <= PAPER_RAW_WINDOW:
            paper_win["raw"] += 1
            paper_win["accepted"] += 1
            paper_win["failed"] += (0 if ok else 1)
        if info.get("r2_band"):
            n_band += 1
        if info.get("bracket_unresolved"):
            n_bracket += 1
        if alpha == 0:
            n_alpha0 += 1
        if not ok:
            failures.append((raw, p, reasons))
            for r in reasons:
                fail_reasons[r] = fail_reasons.get(r, 0) + 1
        rows.append(row_of(raw, p, info, ok, reasons))
    return rows, dict(accepted=accepted, raw_draws=raw, acceptance_rate=accepted / raw, failures=len(failures),
                      fail_reasons=fail_reasons, paper_window=paper_win, R2_band_samples=n_band,
                      float_bracket_unresolved_but_exact_ordering_ok=n_bracket,
                      alpha0_samples=n_alpha0), failures


# ----------------------------------------------------------------------------- continuity (finite differences)
def continuity_check(rnd, rows):
    names = ["muG", "alpha", "beta", "phi_shape", "N(real)", "kappa"]
    pts = [(F(1), F(0), F(1), F(1, 2), 8, F(3, 10))]
    for r in rnd.sample(rows, FD_POINTS):
        pts.append((F(r[2]).limit_denominator(10 ** 9), F(r[3]).limit_denominator(10 ** 9),
                    F(r[4]).limit_denominator(10 ** 9), F(r[5]).limit_denominator(10 ** 9),
                    int(r[1]), F(r[6]).limit_denominator(10 ** 9)))
    hs = [1e-3, 1e-4, 1e-5, 1e-6]
    out = {}
    for v in ("R1", "R2"):
        worst_slope = {n: 0.0 for n in names}
        worst_unstable = {n: 0.0 for n in names}
        n_eval = [0]
        for pt in pts:
            theta = [float(x) for x in pt]

            def dstar(x):
                Nf = x[4]
                lam = 1.0 - 1.0 / Nf
                muG, alpha, beta, phi, kappa = [F(t).limit_denominator(10 ** 12) for t in (x[0], x[1], x[2], x[3], x[5])]
                Nq = F(Nf).limit_denominator(10 ** 12)
                A = muG * (alpha + beta * phi / Nq)
                B = muG * (alpha + beta * phi)
                lamq = 1 - 1 / Nq
                Av = lamq * A
                Bv = B if v == "R1" else lamq * B
                if not (B > kappa > A):           # original region
                    return None
                if v == "R2" and not (Bv > kappa):  # narrowed region (i')
                    return None
                n_eval[0] += 1
                return delta_strict_float(Av, Bv, kappa)[0]

            for j in range(6):
                slopes = []
                for h in hs:
                    tp, tm = list(theta), list(theta)
                    tp[j] += h
                    tm[j] -= h
                    dp, dm = dstar(tp), dstar(tm)
                    slopes.append(None if (dp is None or dm is None) else (dp - dm) / (2 * h))
                good = [s for s in slopes if s is not None]
                if len(good) < 2:
                    continue
                worst_slope[names[j]] = max(worst_slope[names[j]], max(abs(s) for s in good))
                if all(s is not None for s in slopes):
                    worst_unstable[names[j]] = max(worst_unstable[names[j]], abs(slopes[1] - slopes[3]))
        out[v] = dict(points=len(pts), max_abs_slope=worst_slope,
                      max_FD_instability_h1e4_vs_h1e6=worst_unstable, evals=n_eval[0])
    return out


# ----------------------------------------------------------------------------- R3: exact derivation from σ_i
def r3_checks(rnd):
    """(a) identity u_i^σ = μGα(γ_i−P) − κγ_i on random profiles; (b) private marginal is μGαλ−κ,
    independent of βφ, ≠ the sentence's μG(α+βφ/N)λ when βφ>0; (c) α=0 ⇒ γ=0 unique BR ∀N while the
    sentence's replacement admits a positive stage equilibrium on some samples; (d) grim trigger
    unsustainable ∀δ; Σ_i u_i^σ = −κΣγ_i (social marginal 0)."""
    mism_identity = 0
    mism_sum = 0
    mism_marginal = 0
    claimed_ne_exact = 0
    alpha0_total = alpha0_claimed_pos = 0
    grim_total = grim_unsustainable = grim_strict_order = 0
    phi_indep_fail = 0
    forced_alpha0 = 0
    forced_alpha0_claimed_pos = 0
    for it in range(R3_PROFILES + R3_ALPHA0):
        muG, alpha, beta, phi, N, kappa = draw_main(rnd)
        if it >= R3_PROFILES:
            alpha = F(0)                      # dedicated α=0 set (α=0 is rare under draw_main)
            forced_alpha0 += 1
        gam = [F(rnd.randint(0, 1000), 1000) for _ in range(N)]
        P = sum(gam) / N

        def u_sigma(g, phi_):
            P = sum(g) / N
            s = [alpha * g[j] + beta * phi_ * P for j in range(N)]
            sbar = sum(s) / N
            return [muG * (s[j] - sbar) - kappa * g[j] for j in range(N)]

        u = u_sigma(gam, phi)
        rhs = [muG * alpha * (gam[j] - P) - kappa * gam[j] for j in range(N)]
        if u != rhs:
            mism_identity += 1
        if sum(u) != -kappa * sum(gam):
            mism_sum += 1
        # exact private marginal from the definition (finite difference on an affine function)
        g1 = list(gam); g1[0] = F(1)
        g0 = list(gam); g0[0] = F(0)
        exact_marg = u_sigma(g1, phi)[0] - u_sigma(g0, phi)[0]
        if exact_marg != muG * alpha * F(N - 1, N) - kappa:
            mism_marginal += 1
        if exact_marg != u_sigma(g1, F(1, 3))[0] - u_sigma(g0, F(1, 3))[0]:
            phi_indep_fail += 1
        claimed_marg = muG * (alpha + beta * phi / N) * F(N - 1, N) - kappa
        if claimed_marg != exact_marg:
            claimed_ne_exact += 1
        A, B = marginals(muG, alpha, beta, phi, N)
        if alpha == 0:
            alpha0_total += 1
            if muG * (beta * phi / N) * F(N - 1, N) >= kappa and kappa > 0:   # sentence's T2 condition
                alpha0_claimed_pos += 1
            if it >= R3_PROFILES and muG * (beta * phi / N) * F(N - 1, N) >= kappa and kappa > 0:
                forced_alpha0_claimed_pos += 1
        if (B > kappa) and (kappa > A):
            grim_total += 1
            gb = F(1)
            uC = -kappa * gb
            uD = muG * alpha * (0 - (N - 1) * gb / N) * 1          # γ_i=0, others gb: s_i−s̄ = −α(N−1)gb/N
            uP = F(0)
            grim_strict_order += int(uP > uD > uC)
            ok_unsust = True                                    # one-shot deviation: u_C ≥ (1−δ)u_D + δu_P never holds
            for k in range(1, 100):
                d = F(k, 100)
                if uC >= (1 - d) * uD + d * uP:
                    ok_unsust = False
                    break
            grim_unsustainable += int(ok_unsust)
    return dict(profiles=R3_PROFILES + R3_ALPHA0, identity_mismatch=mism_identity, social_sum_mismatch=mism_sum,
                marginal_identity_mismatch=mism_marginal, phi_independence_fail=phi_indep_fail,
                claimed_marginal_ne_exact=claimed_ne_exact,
                alpha0_profiles_total=alpha0_total, alpha0_sentence_T2_admits_positive_curation_total=alpha0_claimed_pos,
                alpha0_profiles_forced=R3_ALPHA0, alpha0_sentence_T2_admits_positive_curation_forced=forced_alpha0_claimed_pos,
                alpha0_exact_Nbar="0 for every profile (private marginal = −κ < 0)",
                in_original_region=grim_total, grim_unsustainable_all_delta=grim_unsustainable,
                grim_strict_order_uP_gt_uD_gt_uC=grim_strict_order)


# ----------------------------------------------------------------------------- boundary / limits
def boundary_and_limits():
    out = {}
    muG, alpha, beta, phi, N, kappa = F(1), F(0), F(1), F(1, 2), 8, F(3, 10)
    A, B = marginals(muG, alpha, beta, phi, N)
    base = {}
    for v in ("R0", "R1", "R2"):
        Av, Bv = variant_AB(A, B, N, v)
        a, b = coeffs(Av, Bv)
        ds = delta_sync(Av, Bv, kappa)
        r1, _, _ = delta_strict_float(Av, Bv, kappa)
        base[v] = dict(A=str(Av), B=str(Bv), a=str(a), b=str(b), D=str(b * b + 4 * a * kappa),
                       delta_sync=str(ds), delta_sync_f=float(ds), delta_strict=r1)
    out["baseline_N8"] = base
    # κ → B⁻ (R0,R1) / κ → (λB)⁻ (R2)  and  κ → A⁺
    seq = []
    lam = F(N - 1, N)
    for k in range(1, 13):
        e = F(1, 10 ** k)
        row = dict(k=k)
        for v, kB in (("R1", B), ("R2", lam * B)):
            Av, Bv = variant_AB(A, B, N, v)
            row[v] = dict(kappa_to_B=delta_strict_float(Av, Bv, kB - e)[0],
                          kappa_to_A=delta_strict_float(Av, Bv, A + e)[0])
        seq.append(row)
    out["boundary"] = seq
    limA = {}
    for v in ("R1", "R2"):
        Av, Bv = variant_AB(A, B, N, v)
        a, b = coeffs(Av, Bv)
        limA[v] = (-float(b) + math.sqrt(float(b * b + 4 * a * A))) / (2 * float(a))
    out["limit_kappa_to_A"] = dict(closed_form="(−b+√(b²+4aA))/(2a)", values=limA, numeric_at_k12={v: seq[-1][v]["kappa_to_A"] for v in ("R1", "R2")})
    # α=0, N→∞, x = κ/(μGβφ):  closed forms (plan D4)
    lim = []
    for x in [F(1, 20), F(1, 10), F(1, 5), F(1, 3), F(1, 2), F(2, 3), F(9, 10)]:
        xf = float(x)
        Nmin = max(int(math.ceil(1 / xf)) + 1, int(math.ceil(1 / (1 - xf))) + 1)
        grid = sorted({n for n in (Nmin, 10, 100, 10 ** 4, 10 ** 6, 10 ** 8) if n >= Nmin})
        d1, d2, c1, c2, s1, s2 = [], [], [], [], [], []
        for n in grid:
            An, Bn = marginals(F(1), F(0), F(1), F(1), n)
            A1, B1 = variant_AB(An, Bn, n, "R1")
            A2, B2 = variant_AB(An, Bn, n, "R2")
            if n <= 10 ** 6:
                d1.append(delta_strict_float(A1, B1, x)[0])
                d2.append(delta_strict_float(A2, B2, x)[0])
                s1.append(float(delta_sync(A1, B1, x)))
                s2.append(float(delta_sync(A2, B2, x)))
            nn = float(n)
            c1.append((-(nn - 1) + math.sqrt((nn - 1) ** 2 + 4 * xf * nn ** 2 * (nn ** 2 - nn + 1))) / (2 * (nn ** 2 - nn + 1)))
            c2.append((math.sqrt(1 + 4 * xf * nn ** 2) - 1) / (2 * (nn - 1)))
        k = len(d1)
        lim.append(dict(x=xf, Nmin=Nmin, grid=grid,
                        R1_direct=d1, R1_closed=c1[:k], R2_direct=d2, R2_closed=c2[:k],
                        R1_closed_form_diff=max(abs(a - b) for a, b in zip(d1, c1[:k])),
                        R2_closed_form_diff=max(abs(a - b) for a, b in zip(d2, c2[:k])),
                        R1_at_1e8=c1[-1], R2_at_1e8=c2[-1], sqrt_x=math.sqrt(xf),
                        R1_rel_gap_sqrtx=abs(c1[-1] - math.sqrt(xf)) / math.sqrt(xf),
                        R2_rel_gap_sqrtx=abs(c2[-1] - math.sqrt(xf)) / math.sqrt(xf),
                        R1_sync=s1, R2_sync=s2, R1_sync_rel_gap_x=abs(s1[-1] - xf) / xf, R2_sync_rel_gap_x=abs(s2[-1] - xf) / xf,
                        R1_monotone=all(c1[i] < c1[i + 1] for i in range(len(c1) - 1)),
                        R2_monotone=all(c2[i] < c2[i + 1] for i in range(len(c2) - 1))))
    out["N_limit_alpha0"] = lim
    # βφ=0, α>0: baseline has NO free-ride region at κ=0.47 (κ<A=B ⇒ stage game already T1), but R1's formal
    # replacement satisfies (i)(ii) (A₁=λA=0.4375<κ<B) and yields a quadratic with a root in (0,1)
    A0, B0 = marginals(F(1), F(1, 2), F(1), F(0), 8)
    A1, B1 = variant_AB(A0, B0, 8, "R1")
    out["beta_phi_zero_alpha_pos"] = dict(kappa="0.47", baseline_A=str(A0), baseline_B=str(B0), baseline_a=str(B0 - A0),
                                          baseline_region="(ii) fails: κ<A", R1_A=str(A1), R1_B=str(B1), R1_a=str(B1 - A1),
                                          R1_in_region=bool(B1 > F(47, 100) > A1),
                                          R1_delta_sync=str(delta_sync(A1, B1, F(47, 100))),
                                          R1_delta_strict=delta_strict_float(A1, B1, F(47, 100))[0])
    # R3 counter-example for T2 (α=0): claimed N̄' >0 vs exact N̄=0
    c, k_ = F(1, 2), F(1, 20)
    x = k_ / c
    disc = 1 - 4 * float(x)
    lo = (1 - math.sqrt(disc)) / (2 * float(x)) if disc >= 0 else None
    hi = (1 + math.sqrt(disc)) / (2 * float(x)) if disc >= 0 else None
    claimed_Ns = [n for n in range(2, 200) if c * (n - 1) / (n * n) >= k_]
    out["R3_T2_counterexample"] = dict(muG=1.0, beta=1.0, phi=0.5, kappa=0.05, x=float(x),
                                       baseline_Nbar=str(c / k_), sentence_Nbar_interval=[lo, hi],
                                       sentence_admits_N=claimed_Ns, exact_Nbar=0,
                                       exact_private_marginal=str(-k_))
    return out


# ----------------------------------------------------------------------------- A-1 cross-check (read-only)
def crosscheck_A1(rows, fname):
    path = os.path.join(A1_DIR, fname)
    if not os.path.exists(path):
        return dict(found=False)
    with open(path, newline="") as fh:
        rd = csv.DictReader(fh)
        a1 = list(rd)
    n = min(len(a1), len(rows))
    mism = dict(raw_idx=0, N=0, params=0, delta_sync=0, delta_strict=0)
    maxd = 0.0
    for i in range(n):
        r, q = rows[i], a1[i]
        if int(q["raw_idx"]) != int(r[0]):
            mism["raw_idx"] += 1
        if int(q["N"]) != int(r[1]):
            mism["N"] += 1
        if any(abs(float(q[k]) - r[j]) > 0 for k, j in (("muG", 2), ("alpha", 3), ("beta", 4), ("phi_shape", 5), ("kappa", 6))):
            mism["params"] += 1
        if abs(float(q["delta_sync_E2"]) - float(r[21])) > 0:
            mism["delta_sync"] += 1
        dd = abs(float(q["delta_strict"]) - float(r[22]))
        maxd = max(maxd, dd)
        if dd > 0:
            mism["delta_strict"] += 1
    return dict(found=True, file=os.path.relpath(path, os.path.dirname(HERE)), rows_compared=n,
                rows_A1=len(a1), mismatch_counts=mism, max_abs_diff_delta_strict=maxd)


# ----------------------------------------------------------------------------- mutation (self-proof)
def mutation_tests():
    base = dict(muG=F(1), alpha=F(0), beta=F(1), phi=F(1, 2), N=8, kappa=F(3, 10))
    A, B = marginals(*[base[k] for k in ("muG", "alpha", "beta", "phi", "N")])
    lam = F(7, 8)
    A1, B1 = variant_AB(A, B, 8, "R1")
    A2, B2 = variant_AB(A, B, 8, "R2")
    a1, b1 = coeffs(A1, B1)
    a2, b2 = coeffs(A2, B2)
    kappa = base["kappa"]
    cases = []
    # M1: a coefficient written back to A-1's (a=B−A) while b is the variant's
    r_mis1 = (-float(b1) + math.sqrt(float(b1) ** 2 + 4 * float(B - A) * float(kappa))) / (2 * float(B - A))
    cases.append(("M1 R1 root with a=B−A (A-1's a) instead of B−λA", not resid_ok(a1, b1, kappa, r_mis1)))
    r_mis2 = (-float(b2) + math.sqrt(float(b2) ** 2 + 4 * float(B - A) * float(kappa))) / (2 * float(B - A))
    cases.append(("M1b R2 root with a=B−A instead of λ(B−A)", not resid_ok(a2, b2, kappa, r_mis2)))
    # M2 / M3 / M4 / M5
    c = dict(base); c["kappa"] = F(3, 5); cases.append(("M2 κ=0.6>B=0.5 violates (i)", check_sample(**c)))
    c = dict(base); c["kappa"] = F(1, 20); cases.append(("M3 κ=0.05<A=0.0625 violates (ii)", check_sample(**c)))
    c = dict(base); c["N"] = 1; cases.append(("M4 N=1", check_sample(**c)))
    c = dict(base); c["kappa"] = F(0); cases.append(("M5 κ=0", check_sample(**c)))
    # M6: root back-substitution with δ×(1+1e−6)
    r1 = delta_strict_float(A1, B1, kappa)[0]
    cases.append(("M6 δ₁*×(1+1e−6) fed as root of p₁", not resid_ok(a1, b1, kappa, r1 * (1 + 1e-6))))
    # M7: limit formula wrong (x instead of √x) at N=1e8, x=0.6
    n = 1e8; xf = 0.6
    val = (-(n - 1) + math.sqrt((n - 1) ** 2 + 4 * xf * n ** 2 * (n ** 2 - n + 1))) / (2 * (n ** 2 - n + 1))
    cases.append(("M7 N→∞ limit taken as x instead of √x", abs(val - xf) / xf > 1e-4))
    # M8: R2 band κ∈(λB,B) treated as having a root in (0,1)
    ok, reasons, info = check_sample(F(1), F(0), F(1), F(1, 2), 8, F(47, 100))
    cases.append(("M8 R2 with κ=0.47∈(λB=0.4375, B=0.5) root presented as ∈(0,1)",
                  (not ok) or info.get("r2_band", False)))
    # M9: sentence's marginal μG(α+βφ/N)λ fed as ∂u_i^σ/∂γ_i of the σ_i model
    muG, alpha, beta, phi, N, kappa = F(1), F(1, 5), F(1), F(1, 2), 4, F(3, 10)
    gam = [F(1, 2), F(1, 3), F(1, 4), F(1, 5)]
    P = sum(gam) / N

    def u0(g):
        P = sum(g) / N
        s = [alpha * g[j] + beta * phi * P for j in range(N)]
        sbar = sum(s) / N
        return muG * (s[0] - sbar) - kappa * g[0]
    g1 = list(gam); g1[0] = F(1)
    g0 = list(gam); g0[0] = F(0)
    exact_marg = u0(g1) - u0(g0)
    cases.append(("M9 sentence marginal μG(α+βφ/N)λ−κ presented as ∂u_i^σ/∂γ_i",
                  exact_marg != muG * (alpha + beta * phi / N) * F(N - 1, N) - kappa))
    # M10: R2 closed form written as R1's
    n = 100.0
    c_wrong = (math.sqrt(1 + 4 * 0.6 * n ** 2 * (n - 1)) - 1) / (2 * (n - 1))   # A-1's form, not R1's
    An, Bn = marginals(F(1), F(0), F(1), F(1), 100)
    direct = delta_strict_float(*variant_AB(An, Bn, 100, "R2"), F(3, 5))[0]
    c_R2 = (math.sqrt(1 + 4 * 0.6 * n ** 2) - 1) / (2 * (n - 1))
    cases.append(("M10 R2 limit closed form replaced by another form (N=100, x=0.6)", abs(c_wrong - direct) > 1e-12 and abs(c_R2 - direct) <= 1e-12))
    # M11: ordering claim reversed (δ*_strict presented as larger than δ₁*): p at the upper bound of δ₁* is ≥0
    r1u = root_upper(a1, b1, kappa)
    cases.append(("M11 ordering reversed: δ*_strict claimed > δ₁*", poly(B - A, A, kappa, r1u) >= 0))
    # CONTROL: a legitimate root must PASS (the back-substitution test is not vacuous)
    cases.append(("CONTROL legitimate δ₁* passes back-substitution", resid_ok(a1, b1, kappa, r1)))
    res = []
    for name, payload in cases:
        if isinstance(payload, tuple):
            okc, reasons, _ = payload
            res.append(dict(name=name, caught=(not okc), reasons=reasons))
        else:
            res.append(dict(name=name, caught=bool(payload), reasons=["custom probe"]))
    return res


# ----------------------------------------------------------------------------- main
def main():
    rnd = random.Random(SAMPLER_SEED)
    seeds = dict(base_seed=BASE_SEED, sampler_seed=SAMPLER_SEED,
                 sampler_seed_note="= A-1's seed, reused on purpose so the in-region points coincide with A-1",
                 continuity=sub_seed("continuity"), r3_profiles=sub_seed("r3_profiles"),
                 derivation="int(md5(repr((BASE_SEED,key))).hexdigest()[:8],16)")
    with open(os.path.join(OUT, "seed.json"), "w") as fh:
        json.dump(seeds, fh, indent=1)
    summary = dict(seed=seeds, python=sys.version.split()[0], lambda_def="1−1/N")

    bl = boundary_and_limits()
    summary["baseline_N8"] = bl["baseline_N8"]
    summary["boundary"] = bl["boundary"]
    summary["limit_kappa_to_A"] = bl["limit_kappa_to_A"]
    summary["N_limit_alpha0"] = bl["N_limit_alpha0"]
    summary["beta_phi_zero_alpha_pos"] = bl["beta_phi_zero_alpha_pos"]
    summary["R3_T2_counterexample"] = bl["R3_T2_counterexample"]

    # ---- main run (same sampler, same seed as A-1 ⇒ identical in-region points)
    t = time.time()
    rows, st, failures = run_set(draw_main, N_ACCEPT_MAIN, rnd, paper_window=True)
    st["seconds"] = time.time() - t
    summary["main"] = st
    with open(os.path.join(OUT, "samples.csv"), "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(HEADER); w.writerows(rows)
    summary["main"]["A1_crosscheck"] = crosscheck_A1(rows, "samples.csv")
    # R2 on the ORIGINAL region vs the narrowed region (i')
    summary["main"]["D1_R2"] = dict(in_original_region=st["accepted"], band_kappa_ge_lambdaB=st["R2_band_samples"],
                                    root_in_01_on_original_region=st["accepted"] - st["R2_band_samples"],
                                    failures_on_narrowed_region=st["failures"])
    # monotonic in N for α=0 (observation) under R1/R2 strict
    t = time.time()
    rows2, st2, failures2 = run_set(draw_stress, N_ACCEPT_STRESS, rnd)
    st2["seconds"] = time.time() - t
    st2.update(N_max=max(r[1] for r in rows2), muG_min=min(r[2] for r in rows2), muG_max=max(r[2] for r in rows2),
               kappa_min=min(r[6] for r in rows2), kappa_max=max(r[6] for r in rows2))
    summary["stress"] = st2
    with open(os.path.join(OUT, "samples_stress.csv"), "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(HEADER); w.writerows(rows2)
    summary["stress"]["A1_crosscheck"] = crosscheck_A1(rows2, "samples_stress.csv")
    summary["stress"]["D1_R2"] = dict(in_original_region=st2["accepted"], band_kappa_ge_lambdaB=st2["R2_band_samples"],
                                      root_in_01_on_original_region=st2["accepted"] - st2["R2_band_samples"],
                                      failures_on_narrowed_region=st2["failures"])
    with open(os.path.join(OUT, "counterexamples.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["set", "raw_idx", "N", "muG", "alpha", "beta", "phi_shape", "kappa", "reasons"])
        for setname, fl in (("main", failures), ("stress", failures2)):
            for raw, p, reasons in fl:
                w.writerow([setname, raw, p[4], float(p[0]), float(p[1]), float(p[2]), float(p[3]), float(p[5]), ";".join(reasons)])
    # direction stats (exact columns): count orderings directly from rows
    for name, rw in (("main", rows), ("stress", rows2)):
        inc1 = sum(1 for r in rw if r[21] < r[14] < r[19])
        inc2 = sum(1 for r in rw if r[22] < r[15] < r[20])
        gap_min = min(r[15] - r[22] for r in rw)
        summary[name]["orderings"] = dict(sync_lt_R1_lt_R2=inc1, strict_A1_lt_R1_lt_R2=inc2, total=len(rw),
                                          min_float_gap_strict_R1_minus_A1=gap_min)

    # ---- continuity
    t = time.time()
    cont = continuity_check(random.Random(seeds["continuity"]), rows)
    cont["seconds"] = time.time() - t
    summary["continuity"] = cont

    # ---- R3
    t = time.time()
    r3 = r3_checks(random.Random(seeds["r3_profiles"]))
    r3["seconds"] = time.time() - t
    summary["R3_exact_from_sigma"] = r3

    # ---- mutation self-proof
    mut = mutation_tests()
    summary["mutation_tests"] = mut
    control_ok = [m["caught"] for m in mut if m["name"].startswith("CONTROL")]
    planted = [m["caught"] for m in mut if not m["name"].startswith("CONTROL")]
    summary["mutation_all_caught"] = all(planted) and all(control_ok)
    summary["mutation_counts"] = dict(planted=len(planted), caught=sum(planted), control_pass=all(control_ok))

    summary["runtime_s_total"] = time.time() - T0
    with open(os.path.join(OUT, "summary.json"), "w") as fh:
        json.dump(summary, fh, indent=1, ensure_ascii=False)
    with open(os.path.join(OUT, "run_time.txt"), "w") as fh:
        fh.write("wall_seconds_total=%.1f\nmain=%.1f stress=%.1f continuity=%.1f R3=%.1f\npython=%s\ncommand=%s\n" % (
            summary["runtime_s_total"], st["seconds"], st2["seconds"], cont["seconds"], r3["seconds"],
            sys.version.split()[0], " ".join(sys.argv)))
    slim = {k: v for k, v in summary.items() if k not in ("boundary", "N_limit_alpha0", "continuity", "baseline_N8")}
    print(json.dumps(slim, indent=1, ensure_ascii=False, default=str))
    print("BASELINE_N8:", json.dumps(summary["baseline_N8"], default=str))
    print("CONTINUITY:", json.dumps(summary["continuity"], default=str))
    print("N_LIMIT:", json.dumps([{k: v for k, v in r.items() if k in ("x", "Nmin", "R1_at_1e8", "R2_at_1e8", "sqrt_x", "R1_rel_gap_sqrtx", "R2_rel_gap_sqrtx", "R1_sync_rel_gap_x", "R2_sync_rel_gap_x", "R1_closed_form_diff", "R2_closed_form_diff", "R1_monotone", "R2_monotone")} for r in summary["N_limit_alpha0"]], default=str))
    if not summary["mutation_all_caught"]:
        print("MUTATION SELF-PROOF FAILED", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
