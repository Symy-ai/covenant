#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
A-16 auxiliary: exact check of what the sentence's replacement does to 定理 2 (α=0, N̄).

Baseline T2:  positive-curation stage equilibrium exists  ⇔  μGβφ/N ≥ κ  ⇔  N ≤ N̄ = 1/x,   x = κ/(μGβφ).
Replacement (every μG(α+βφ/N) → μG(α+βφ/N)(1−1/N); identical under R1 and R2 since α=0):
              μG(βφ/N)(1−1/N) ≥ κ  ⇔  (N−1)/N² ≥ x  ⇔  xN² − N + 1 ≤ 0.
Exact Fraction enumeration on N ∈ {1,…,N_MAX}; output t2_exact.json.  Deterministic, no RNG.
"""
import json
import math
import os

HERE = os.path.dirname(os.path.abspath(__file__))
N_MAX = 100_000
out = []
for x_num, x_den in ((1, 20), (1, 10), (1, 5), (1, 4), (3, 10), (1, 2), (3, 5), (9, 10)):
    x = (x_num, x_den)
    # exact test: x*N^2 - N + 1 <= 0  ⇔  x_num*N^2 - x_den*N + x_den <= 0
    adm = [N for N in range(1, N_MAX + 1) if x_num * N * N - x_den * N + x_den <= 0]
    xf = x_num / x_den
    disc = 1 - 4 * xf
    closed = [(1 - math.sqrt(disc)) / (2 * xf), (1 + math.sqrt(disc)) / (2 * xf)] if disc >= 0 else None
    base_Nbar = x_den / x_num
    out.append(dict(x="%d/%d" % (x_num, x_den), x_float=xf, baseline_Nbar=base_Nbar,
                    baseline_admits="1<=N<=%s (half-line)" % (base_Nbar if base_Nbar == int(base_Nbar) else "%.3f" % base_Nbar),
                    replacement_admits_N=(adm if len(adm) <= 12 else "%d..%d (%d values)" % (adm[0], adm[-1], len(adm))),
                    replacement_shape=("empty" if not adm else ("interval" if adm[-1] < N_MAX else "half-line")),
                    closed_interval=[math.ceil(closed[0]), math.floor(closed[1])] if closed and closed[1] <= N_MAX else None,
                    shape_changed=(not adm) or (adm[-1] != N_MAX and adm[-1] < base_Nbar)))
with open(os.path.join(HERE, "t2_exact.json"), "w") as fh:
    json.dump(dict(N_MAX=N_MAX, test="x_num*N^2 - x_den*N + x_den <= 0 (exact integers)", rows=out), fh, indent=1)
for r in out:
    print(r)
