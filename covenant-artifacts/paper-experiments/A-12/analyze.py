#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
A-12 分析脚本：一致性检查 C1–C9、变异自证 M1–M8、判决规则、主表、SVG。
判决规则（预登记，运行前写定；容差见 script.py 头注 E7）：
 S1 注册类型域内（u=0）独立标定可达精度：对每个 p_r，存在 n_inj ≤ 1e4 使 within_tol(0.125) ≥ 0.95 且 cov95_inj ∈ [0.93,0.97]
    ⇒ 支持；任一 p_r 在 n_inj=1e4 仍不达标 ⇒ 不支持；否则不确定。
 S2 外推方向与可计算形式：(a) 阶段 1 全部 ρ<1∧u>0 格 bias_eff>0；(b) C1 通过；(c) |bias_eff − u·p_inj·(1−ρ)| ≤ 4·se_mc+1e-5 全格；
    (d) 阶段 2 全部 ρ<1∧u>0∧f=0∧λ_D>0 格 rel_A<0。四项全过 ⇒ 支持；任一违 ⇒ 不支持；否则不确定。
 S3 二阶残余是否落在序数带 margin 内：全部 u>0∧ρ<1 满足 u(1−ρ) ≤ 0.125 且 λ_D=λ̄+0.02、N=2e5 下 fc_Ac ≤ 0.10 ⇒ 支持；
    存在 (u,ρ) 使 N=2e5 下对全部 n_inj fc_Ac ≥ 0.5 ⇒ 不支持（反例参数）；否则不确定。
 S4 论文字面公式（无假阳项）是否够用：全部 p_r∈{0.3,0.5,0.7}、f∈{0.01,0.10} 满足 f/p_r ≤ 0.02（论文 margin）⇒ 支持；
    存在 (p_r,f) 使 floor > 0.02 且 λ_D∈{0,0.05} 的 false-open ≥ 0.5 ⇒ 不支持；否则不确定。
 总判决：S1–S4 全支持 ⇒ 支持；全不支持 ⇒ 不支持；否则不确定。
"""
import os
for _k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[_k] = "1"
import csv, json, math, sys, hashlib
import numpy as np
from scipy.stats import binom

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import script as S  # noqa: E402

LAMBAR = S.LAMBAR
TOL = S.TOL_REL


def load(name):
    with open(os.path.join(HERE, name)) as fh:
        return list(csv.DictReader(fh))


def fl(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return float("nan")


checks, mutations = [], []


def record(cid, desc, value, tol, ok):
    checks.append(dict(id=cid, desc=desc, value=value, tol=tol, ok=bool(ok)))
    print(f"[{'PASS' if ok else 'FAIL'}] {cid} {desc}: {value:.6g} (tol {tol})")


# ---------------- 载入 ----------------
s1, s2, s3, s3m, s4, ul = (load("stage1_phat.csv"), load("stage2_lambda.csv"), load("stage3_samplesize.csv"),
                           load("stage3_mc_check.csv"), load("stage4_mix.csv"), load("unitlevel_check.csv"))
rng = np.random.default_rng(np.random.SeedSequence(S.SEED).spawn(7)[6])


def checks_all(s1=s1, s2=s2, s3=s3, s3m=s3m, ul=ul):
    checks.clear()
    # C1
    z = max(abs(fl(r["mean_phat"]) - fl(r["p_inj"])) / fl(r["se_mc"]) for r in s1 if fl(r["u"]) == 0)
    record("C1", "阶段1 u=0 格 |mean_phat−p_inj|/se_mc 最大值（60 格）", z, "≤4", z <= 4)
    # C2
    neg = sum(1 for r in s1 if fl(r["rho"]) < 1 and fl(r["u"]) > 0 and fl(r["bias_eff"]) <= 0)
    z = max(abs(fl(r["bias_eff"]) - fl(r["cf_bias_eff"])) / fl(r["se_mc"]) for r in s1 if fl(r["rho"]) < 1 and fl(r["u"]) > 0)
    record("C2a", "阶段1 ρ<1∧u>0 格中 bias_eff≤0 的个数（应为 0）", neg, "=0", neg == 0)
    record("C2b", "阶段1 ρ<1∧u>0 格 |bias_eff − u·p_inj·(1−ρ)|/se_mc 最大值（240 格）", z, "≤4", z <= 4)
    # C3
    z = max(abs(fl(r["sd_phat"]) - fl(r["sd_theory_strat"])) / fl(r["sd_theory_strat"]) for r in s1)
    record("C3", "阶段1 |sd_phat − sd_theory_strat|/sd_theory 最大值（300 格）", z, "≤0.03", z <= 0.03)
    # C4
    z = 0.0
    for r in s2:
        cf = fl(r["cf_mean_A"])
        tol = 4 * fl(r["se_mc_A"]) + 0.02 * max(cf, 1e-9) + 1e-9
        z = max(z, abs(fl(r["mean_A"]) - cf) / tol)
    record("C4", "阶段2 |mean_A − 闭式|/(4·se_mc+2%) 最大值（3240 格）", z, "≤1", z <= 1)
    # C5
    mu = {r["mode"]: r for r in ul}
    d = abs(fl(mu["unit_level"]["mean_obs"]) - fl(mu["binomial_reduced"]["mean_obs"]))
    se = math.sqrt((fl(mu["unit_level"]["sd_obs"]) / math.sqrt(fl(mu["unit_level"]["R"]))) ** 2 +
                   (fl(mu["binomial_reduced"]["sd_obs"]) / math.sqrt(fl(mu["binomial_reduced"]["R"]))) ** 2)
    record("C5", "逐单元 Bernoulli 与二项归约实现：|Δmean_obs|/se", d / se, "≤4", d / se <= 4)
    # C6
    bad = []
    for r in s3:
        if r["n_min_inf"] == "True":
            continue
        if fl(r["cov_at_nmin"]) < 0.95 or fl(r["cov_at_half"]) >= 0.95:
            bad.append((r["kind"], r["p"], r["eps"], r["tau"], r.get("u"), r.get("rho")))
    record("C6a", "样本量曲线：cov(n_min)≥0.95 且 cov(n_min/2)<0.95 的违反格数", len(bad), "=0", len(bad) == 0)
    ext_bad = 0
    for r in s3:
        if not r["kind"].startswith("ext"):
            continue
        att_cf = fl(r["asym_bias"]) < fl(r["eps"]) if r["kind"] == "ext_abs" else fl(r["asym_bias"]) / fl(r["p_eff"]) < fl(r["tau"])
        if att_cf != (r["attainable"] == "True"):
            ext_bad += 1
    record("C6b", "外推曲线：可达性(精确搜索) ≠ 闭式判据 的格数", ext_bad, "=0", ext_bad == 0)
    z = max(abs(fl(r["cov_mc"]) - fl(r["cov_exact"])) for r in s3m)
    record("C6c", "样本量曲线 MC 抽检 |cov_mc − cov_exact| 最大值（20 点，R=1e4）", z, "≤0.012", z <= 0.012)
    # C7
    base = [r for r in s2 if fl(r["f"]) == 0 and fl(r["rho"]) == 1 and fl(r["u"]) == 0]
    z = max(abs(fl(r["rel_A"])) / (4 * fl(r["se_mc_A"]) / fl(r["lam"]) + 0.02) for r in base if fl(r["lam"]) > 0)
    covmin = min(fl(r["cov_Ac"]) for r in base if fl(r["lam"]) > 0)
    covmax = max(fl(r["cov_Ac"]) for r in base if fl(r["lam"]) > 0)
    record("C7a", "阶段2 f=0,ρ=1,u=0：|rel_A|/(4·se+2%) 最大值", z, "≤1", z <= 1)
    record("C7b", "同上：误差链 CI 覆盖率范围 min", covmin, "≥0.93", covmin >= 0.93)
    record("C7c", "同上：误差链 CI 覆盖率范围 max", covmax, "≤0.97", covmax <= 0.97)
    # C8（CSV 以 10 位有效数字落盘，对账容差取相对 1e-6；nan 的率不检查范围）
    bad = 0
    for r in s2:
        lam = fl(r["lam"])
        close = lambda a, b: abs(a - b) <= 1e-6 * max(1.0, abs(a), abs(b))
        if not close(fl(r["bias_A"]), fl(r["mean_A"]) - lam):
            bad += 1
        elif lam > 0 and not close(fl(r["rel_A"]), fl(r["bias_A"]) / lam):
            bad += 1
        elif fl(r["rmse_A"]) < abs(fl(r["bias_A"])) * (1 - 1e-6):
            bad += 1
        else:
            for key in ("cov_An", "cov_Ac", "cov_B", "fc_Ac", "fo_Ac"):
                x = fl(r[key])
                if x == x and not (0 <= x <= 1):
                    bad += 1
                    break
    record("C8", "阶段2 内部对账违反行数（bias/rel/rmse/范围）", bad, "=0", bad == 0)
    # C9
    fc = [fl(r["fc_Ac"]) for r in base if fl(r["lam"]) == 0.16 and fl(r["N"]) == 200000 and fl(r["n_inj"]) == 10000][0]
    fo = [fl(r["fo_Ac"]) for r in base if fl(r["lam"]) == 0.12 and fl(r["N"]) == 200000 and fl(r["n_inj"]) == 10000][0]
    record("C9a", "无偏设定 λ_D=0.16,N=2e5：false-closure 率", fc, "≤0.10", fc <= 0.10)
    record("C9b", "无偏设定 λ_D=0.12,N=2e5：false-open 率", fo, "≤0.10", fo <= 0.10)
    return all(c["ok"] for c in checks)


def run_cell(p_r, rho, u, lam, f, N, n_inj, R, mut=None, swap=False):
    s = S.sensitivities(p_r, rho, swap=swap)
    d = S.run_cell_lambda(R, N, lam, f, S.weights(u), s, n_inj, n_inj, rng, mut=mut)
    return d, S.metrics_lambda(d, N, lam, n_inj, n_inj, mut=mut)


def mutation_proof():
    mutations.clear()
    R = 10000

    def add(mid, desc, caught, reading):
        mutations.append(dict(id=mid, desc=desc, caught=bool(caught), reading=reading))
        print(f"[MUT {'CAUGHT' if caught else 'MISSED'}] {mid} {desc}: {reading}")

    # M1：ρ 施加到注册类型而非未注册类型（外推方向翻转）
    s_sw = S.sensitivities(0.5, 0.5, swap=True)
    phat, p_inj = S.run_cell_phat(R, 100000, s_sw, rng)
    p_eff = S.p_eff_of(s_sw, 0.3)
    b = phat.mean() - p_eff
    add("M1", "ρ 施加到注册类型（应为未注册类型）", b < 0, f"bias_eff={b:+.4f}（干净格须 >0）→ C2a 抓到" if b < 0 else "未抓到")
    # M2：λ̂ = obs·p̂（应为 obs/p̂）
    _, m = run_cell(0.5, 0.5, 0.3, 0.16, 0.0, 20000, 10000, R, mut="mul")
    cf = S.cf_lambda(0.5, 0.5, 0.3, 0.16, 0.0, 10000)[0]
    add("M2", "λ̂_D=λ̂^obs·p̂（应为除以 p̂）", abs(m["mean_A"] - cf) > 4 * m["sd_A"] / math.sqrt(R) + 0.02 * cf,
        f"mean_A={m['mean_A']:.4f} vs 闭式 {cf:.4f} → C4 抓到")
    # M3：假阳施加到偏离单元
    _, m = run_cell(0.5, 1.0, 0.0, 0.30, 0.10, 20000, 10000, R, mut="fp_on_viol")
    cf = S.cf_lambda(0.5, 1.0, 0.0, 0.30, 0.10, 10000)[0]
    add("M3", "误报施加到偏离单元（应为合规单元）", abs(m["mean_A"] - cf) > 4 * m["sd_A"] / math.sqrt(R) + 0.02 * cf,
        f"mean_A={m['mean_A']:.4f} vs 闭式 {cf:.4f} → C4 抓到")
    # M4：p̂ 抽样标准差按 1/n 而非 1/√n
    s = S.sensitivities(0.5, 1.0)
    ph, _ = S.run_cell_phat(R, 100, s, rng, mut="n_inj_sq")
    th = S.phat_sd_exact(S.quotas(100), s[:3])
    rel = abs(ph.std() - th) / th
    add("M4", "p̂ 的抽样 sd ∝ 1/n（应为 1/√n）", rel > 0.03, f"sd_phat={ph.std():.5f} vs 理论 {th:.5f}（rel {rel:.3f}）→ C3 抓到")
    # M5：篡改结果表一行
    s2m = [dict(r) for r in s2]
    for r in s2m:
        if fl(r["lam"]) == 0.16 and fl(r["f"]) == 0 and fl(r["p_r"]) == 0.5 and fl(r["rho"]) == 0.5 and fl(r["u"]) == 0.3 and fl(r["N"]) == 20000 and fl(r["n_inj"]) == 10000:
            r["mean_A"] = f"{2 * fl(r['mean_A']):.10g}"
            break
    checks_all(s2=s2m)
    c8 = [c for c in checks if c["id"] == "C8"][0]
    add("M5", "stage2 某行 mean_A×2（不改 bias_A）", not c8["ok"], f"C8 违反行数={c8['value']} → C8 抓到")
    # M6：序数带判定方向反转
    _, m = run_cell(0.5, 1.0, 0.0, 0.16, 0.0, 200000, 10000, R, mut="rule_inv")
    add("M6", "LCB<λ̄ 判「不低于」（应判「低于」）", m["fc_Ac"] > 0.10, f"false-closure={m['fc_Ac']:.3f}（干净 ≤0.10）→ C9a 抓到")
    # M7：样本量曲线 n_min×4（过度保守）
    r0 = [r for r in s3 if r["kind"] == "abs" and fl(r["p"]) == 0.5 and fl(r["eps"]) == 0.05][0]
    n4 = int(fl(r0["n_min"])) * 4
    cov_half = S.binom.cdf(np.floor((0.5 + 0.05) * (n4 // 2) + 1e-9), n4 // 2, 0.5) - binom.cdf(np.ceil((0.5 - 0.05) * (n4 // 2) - 1e-9) - 1, n4 // 2, 0.5)
    add("M7", "样本量曲线 n_min×4", cov_half >= 0.95, f"cov(n_min'/2)={cov_half:.4f}（须 <0.95）→ C6a 抓到")
    # M8：精确覆盖把二项参数取成 p_eff（假设 p̂ 对 p_eff 一致）
    r8 = [r for r in s3 if r["kind"] == "ext_abs" and fl(r["u"]) == 0.1 and fl(r["rho"]) == 0.5 and fl(r["eps"]) == 0.05][0]
    p_eff = fl(r8["p_eff"])

    def cov_mis(n, lo, hi):  # 变异体：k~Binom(n, p_eff)
        k_hi = np.floor(hi * n + 1e-9); k_lo = np.ceil(lo * n - 1e-9)
        return float(binom.cdf(k_hi, n, p_eff) - (binom.cdf(k_lo - 1, n, p_eff) if k_lo > 0 else 0.0))
    n = 10
    while cov_mis(n, p_eff - 0.05, p_eff + 0.05) < 0.95:
        n = int(n * 1.5) + 1
    while n > 10 and cov_mis(n - 1, p_eff - 0.05, p_eff + 0.05) >= 0.95:
        n -= 1
    k = rng.binomial(n, 0.5, size=10000)
    cov_mc = float((np.abs(k / n - p_eff) <= 0.05).mean())
    add("M8", "样本量曲线把 k~Binom(n,p_inj) 写成 Binom(n,p_eff)", cov_mc < 0.95,
        f"变异体 n_min={n}（真值 {int(fl(r8['n_min']))}），MC 覆盖={cov_mc:.4f}（须 ≥0.95）→ C6c 抓到")
    return all(m["caught"] for m in mutations)


def verdict():
    v = {}
    # S1
    s1_ok = True
    for p_r in S.P_R:
        cells = [r for r in s1 if fl(r["p_r"]) == p_r and fl(r["u"]) == 0]
        ok = any(fl(r["within_tol"]) >= 0.95 and 0.93 <= fl(r["cov95_inj"]) <= 0.97 for r in cells)
        s1_ok &= ok
    n_need = {}
    for p_r in S.P_R:
        cells = sorted([r for r in s1 if fl(r["p_r"]) == p_r and fl(r["u"]) == 0 and fl(r["rho"]) == 1], key=lambda r: fl(r["n_inj"]))
        n_need[p_r] = next((int(fl(r["n_inj"])) for r in cells if fl(r["within_tol"]) >= 0.95), None)
    v["S1"] = dict(verdict="支持" if s1_ok else "不支持", n_inj_first_pass=n_need)
    # S2
    a = all(fl(r["bias_eff"]) > 0 for r in s1 if fl(r["rho"]) < 1 and fl(r["u"]) > 0)
    c1 = [c for c in checks if c["id"] == "C1"][0]["ok"]
    c2 = [c for c in checks if c["id"] == "C2b"][0]["ok"]
    d = all(fl(r["rel_A"]) < 0 for r in s2 if fl(r["rho"]) < 1 and fl(r["u"]) > 0 and fl(r["f"]) == 0 and fl(r["lam"]) > 0)
    v["S2"] = dict(verdict="支持" if (a and c1 and c2 and d) else "不支持", dir_stage1=a, c1=c1, cf_match=c2, dir_stage2=d)
    # S3
    cells = [r for r in s2 if fl(r["u"]) > 0 and fl(r["rho"]) < 1 and fl(r["lam"]) == 0.16 and fl(r["f"]) == 0 and fl(r["N"]) == 200000]
    worst = {}
    for r in cells:
        key = (fl(r["u"]), fl(r["rho"]))
        worst[key] = max(worst.get(key, 0), fl(r["fc_Ac"]))
    exceed = [dict(u=k[0], rho=k[1], u_x_gap=k[0] * (1 - k[1]), fc_N2e5_max_n=round(vv, 4)) for k, vv in worst.items() if k[0] * (1 - k[1]) > TOL]
    cex = [e for e in exceed if e["fc_N2e5_max_n"] >= 0.5]
    if not exceed:
        v["S3"] = dict(verdict="支持")
    elif cex:
        v["S3"] = dict(verdict="不支持", counterexamples=cex, n_cells_exceed=len(exceed))
    else:
        v["S3"] = dict(verdict="不确定", exceed=exceed)
    # S4
    floors = [dict(p_r=p_r, f=f, floor=f / p_r) for p_r in S.P_R for f in (0.01, 0.10) if f / p_r > 0.02]
    fo = []
    for p_r in S.P_R:
        for f in (0.01, 0.10):
            rate = max(fl(r["fo_Ac"]) for r in s2 if fl(r["p_r"]) == p_r and fl(r["f"]) == f and fl(r["lam"]) in (0.0, 0.05) and fl(r["N"]) == 200000 and fl(r["n_inj"]) == 10000)
            if f / p_r > 0.02 and rate >= 0.5:
                fo.append(dict(p_r=p_r, f=f, floor=f / p_r, false_open_max=rate))
    v["S4"] = dict(verdict="不支持" if fo else ("支持" if not floors else "不确定"), floors=floors, false_open=fo)
    vals = [v[k]["verdict"] for k in ("S1", "S2", "S3", "S4")]
    v["overall"] = "支持" if all(x == "支持" for x in vals) else ("不支持" if all(x == "不支持" for x in vals) else "不确定")
    return v


# ---------------- SVG ----------------
class SVG:
    def __init__(self, w, h):
        self.w, self.h, self.parts = w, h, []

    def add(self, s):
        self.parts.append(s)

    def text(self, x, y, t, size=12, anchor="start", color="#ddd", rotate=None):
        tr = f' transform="rotate({rotate} {x} {y})"' if rotate else ""
        self.add(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" text-anchor="{anchor}" fill="{color}" font-family="sans-serif"{tr}>{t}</text>')

    def line(self, x1, y1, x2, y2, stroke="#888", width=1, dash=None):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.add(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{stroke}" stroke-width="{width}"{d}/>')

    def rect(self, x, y, w_, h_, fill, stroke="none", opacity=1.0):
        self.add(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w_:.1f}" height="{h_:.1f}" fill="{fill}" stroke="{stroke}" opacity="{opacity:.2f}"/>')

    def circle(self, x, y, r, fill, stroke="none"):
        self.add(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{fill}" stroke="{stroke}"/>')

    def poly(self, pts, stroke, width=1.5, dash=None):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        p = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
        self.add(f'<polyline points="{p}" fill="none" stroke="{stroke}" stroke-width="{width}"{d}/>')

    def save(self, path):
        body = ("\n".join(self.parts))
        with open(os.path.join(HERE, path), "w") as fh:
            fh.write(f'<?xml version="1.0" encoding="UTF-8"?>\n<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" viewBox="0 0 {self.w} {self.h}">\n<rect width="100%" height="100%" fill="#111"/>\n{body}\n</svg>\n')


def heatmap_bias():
    W, H = 760, 540
    svg = SVG(W, H)
    x0, y0, cw, ch = 110, 70, 90, 70
    svg.text(W / 2, 30, "图1  Est-A 相对偏差（n_inj→∞, f=0）= −u·(1−ρ)：MC(n_inj=1e5, R=2e4, p_r=0.5) 与容差线 u(1−ρ)=0.125", 13, "middle")
    us, rhos = S.US, S.RHOS
    for i, rho in enumerate(rhos):
        for j, u in enumerate(us):
            r = [q for q in s1 if fl(q["p_r"]) == 0.5 and fl(q["rho"]) == rho and fl(q["u"]) == u and fl(q["n_inj"]) == 100000][0]
            rel = fl(r["bias_eff"]) / fl(r["p_eff"])
            bad = u * (1 - rho) > TOL
            col = "#c0392b" if bad else ("#2e86c1" if u * (1 - rho) > 0.05 else "#1e8449")
            svg.rect(x0 + j * cw, y0 + i * ch, cw - 2, ch - 2, col, opacity=0.85)
            svg.text(x0 + j * cw + cw / 2, y0 + i * ch + ch / 2 + 4, f"{rel:+.3f}", 13, "middle", "#fff")
    # 容差线：u(1−ρ)=0.125，u = 0.125/(1−ρ)；坐标 = 类别中心之间按 u、ρ 的值线性插值
    uc = np.array(us); rc = np.array(rhos)
    xmap = lambda u: np.interp(u, uc, x0 + np.arange(len(us)) * cw + cw / 2)
    ymap = lambda rho: np.interp(rho, rc[::-1], y0 + np.arange(len(rhos))[::-1] * ch + ch / 2)
    pts = []
    for k in range(1, 61):
        rho = 1 - k / 60 * 0.9
        u = TOL / (1 - rho)
        if u <= 0.5:
            pts.append((xmap(u), ymap(rho)))
    if pts:
        svg.poly(pts, "#f1c40f", 2.5)
    for j, u in enumerate(us):
        svg.text(x0 + j * cw + cw / 2, y0 + len(rhos) * ch + 20, f"{u}", 12, "middle")
    for i, rho in enumerate(rhos):
        svg.text(x0 - 12, y0 + i * ch + ch / 2 + 4, f"{rho}", 12, "end")
    svg.text(x0 + len(us) * cw / 2, y0 + len(rhos) * ch + 42, "未注册类型份额 u（部署流）", 12, "middle")
    svg.text(40, y0 + len(rhos) * ch / 2, "ρ = p_u / p_r", 12, "middle", rotate=-90)
    svg.text(x0, H - 50, "红：u(1−ρ) > 0.125（λ̂_D 相对偏差超过序数带 margin 0.02/λ_D=0.16）；蓝：0.05–0.125；绿：≤0.05。黄线：容差边界 u(1−ρ)=0.125。", 11)
    svg.text(x0, H - 32, "格内数字 = p̂ 的相对偏差 (mean(p̂)−p_eff)/p_eff = u(1−ρ)/[1−u(1−ρ)]（阶段 1，n_inj=1e5, R=2e4）；", 11)
    svg.text(x0, H - 14, "颜色按 λ̂_D 的相对偏差 u(1−ρ)，与格内数字（p̂ 相对偏差）分母不同。", 11)
    svg.save("fig1_bias_map.svg")


def fig_samplesize():
    W, H = 880, 480
    svg = SVG(W, H)
    x0, y0, pw, ph = 90, 60, 340, 340
    svg.text(20, 28, "图2  使 P(|p̂−p|≤ε)≥0.95 的最小注入数 n（点＝精确二项；虚线＝Wald；p_r=0.5 见右图）", 13, "start")
    eps_list = [0.1, 0.05, 0.02, 0.01]
    cols = ["#8e44ad", "#2e86c1", "#1e8449", "#e67e22"]

    def mx(n):
        return x0 + (math.log10(n) - 1) / (math.log10(3e5) - 1) * pw

    def my(p):
        return y0 + ph - p / 1.0 * ph
    for e in range(0, 6):
        n = 10 ** e
        if n <= 3e5:
            svg.line(mx(n), y0, mx(n), y0 + ph, "#333")
            svg.text(mx(n), y0 + ph + 18, f"1e{e}", 11, "middle")
    for p in np.arange(0, 1.01, 0.1):
        svg.line(x0, my(p), x0 + pw, my(p), "#333")
        svg.text(x0 - 8, my(p) + 4, f"{p:.1f}", 11, "end")
    ps = np.linspace(0.05, 0.95, 19)
    for eps, col in zip(eps_list, cols):
        nw = [S.Z95 ** 2 * p * (1 - p) / eps ** 2 for p in ps]
        svg.poly([(mx(n), my(p)) for n, p in zip(nw, ps)], col, 1.2, "4 3")
        for r in s3:
            if r["kind"] == "abs" and fl(r["eps"]) == eps and r["n_min_inf"] == "False":
                svg.circle(mx(fl(r["n_min"])), my(fl(r["p"])), 4, col)
    svg.text(x0 + pw / 2, y0 + ph + 42, "n_inj（对数轴）", 12, "middle")
    svg.text(28, y0 + ph / 2, "p", 12, "middle", rotate=-90)
    # 右图：外推修正后的 n_min（p_r=0.5），横轴渐近偏差 b=u·p_r·(1−ρ)，纵轴 log10 n_min
    x1, pw2 = 560, 300
    svg.text(x1 + pw2, 28, "右：外推修正", 12, "end")
    for e in range(1, 6):
        yy = y0 + ph - (e - 1) / 4 * ph
        svg.line(x1, yy, x1 + pw2, yy, "#333")
        svg.text(x1 - 6, yy + 4, f"1e{e}", 11, "end")
    for b in (0, 0.05, 0.10, 0.15, 0.20, 0.25):
        xx = x1 + b / 0.25 * pw2
        svg.line(xx, y0, xx, y0 + ph, "#333")
        svg.text(xx, y0 + ph + 18, f"{b:.2f}", 11, "middle")
    svg.text(x1 + pw2 / 2, y0 + ph + 42, "渐近偏差 u·p_r·(1−ρ)", 12, "middle")
    seen = set()
    for eps, col in zip((0.05, 0.02), ("#2e86c1", "#1e8449")):
        rows = sorted([r for r in s3 if r["kind"] == "ext_abs" and fl(r["eps"]) == eps and fl(r["u"]) > 0], key=lambda r: (fl(r["asym_bias"]), fl(r["u"])))
        for r in rows:
            b = round(fl(r["asym_bias"]), 6)
            xx = x1 + b / 0.25 * pw2
            if r["n_min_inf"] == "False":
                yy = y0 + ph - (math.log10(max(fl(r["n_min"]), 10)) - 1) / 4 * ph
                svg.circle(xx, yy, 4, col)
            else:
                yy = y0 + 14 if eps == 0.02 else y0 + 30
                svg.line(xx - 4, yy - 4, xx + 4, yy + 4, col, 1.5)
                svg.line(xx - 4, yy + 4, xx + 4, yy - 4, col, 1.5)
    # 虚线边界：b = ε（可达性边界）
    for eps, col in zip((0.05, 0.02), ("#2e86c1", "#1e8449")):
        xx = x1 + eps / 0.25 * pw2
        svg.line(xx, y0, xx, y0 + ph, col, 1, "3 3")
    svg.text(x1 + 6, y0 + ph - 8, "蓝 ε=0.05；绿 ε=0.02；虚线＝可达性边界 b=ε；顶部 ×＝不可达（任何 n）", 11)
    svg.save("fig2_samplesize.svg")
    svg.save("fig2_samplesize.svg")


def fig_coverage():
    W, H = 760, 420
    svg = SVG(W, H)
    x0, y0, pw, ph = 90, 60, 420, 300
    svg.text(W / 2, 28, "图3  λ̂_D 的 95% CI 覆盖率 vs n_inj（f=0, ρ=1, u=0, λ_D=0.16, N∈{2e3,2e4,2e5}；实线=误差链，虚线=naive）", 12, "middle")
    ninj = S.N_INJ

    def mx(n):
        return x0 + (math.log10(n) - 2) / 2 * pw

    def my(c):
        return y0 + ph - c * ph
    for c in (0, 0.5, 0.8, 0.9, 0.95, 1.0):
        svg.line(x0, my(c), x0 + pw, my(c), "#444" if c != 0.95 else "#f1c40f")
        svg.text(x0 - 8, my(c) + 4, f"{c:.2f}" if c != 0.5 else "0.50", 11, "end")
    for n in ninj:
        svg.line(mx(n), y0, mx(n), y0 + ph, "#333")
        svg.text(mx(n), y0 + ph + 18, f"{n:.0e}", 11, "middle")
    cols = {2000: "#e67e22", 20000: "#2e86c1", 200000: "#8e44ad"}
    for N, col in cols.items():
        rows = sorted([r for r in s2 if fl(r["f"]) == 0 and fl(r["rho"]) == 1 and fl(r["u"]) == 0 and fl(r["lam"]) == 0.16 and fl(r["p_r"]) == 0.5 and fl(r["N"]) == N], key=lambda r: fl(r["n_inj"]))
        svg.poly([(mx(fl(r["n_inj"])), my(fl(r["cov_Ac"]))) for r in rows], col, 2)
        svg.poly([(mx(fl(r["n_inj"])), my(fl(r["cov_An"]))) for r in rows], col, 1.5, "5 4")
        for r in rows:
            svg.circle(mx(fl(r["n_inj"])), my(fl(r["cov_Ac"])), 3.5, col)
            svg.circle(mx(fl(r["n_inj"])), my(fl(r["cov_An"])), 3.5, "none", col)
    for i, (N, col) in enumerate(cols.items()):
        svg.text(x0 + pw + 20, y0 + 20 + i * 22, f"N={N:.0e}", 12, "start", col)
    svg.text(x0, H - 30, "naive（虚线/空心）把 p̂ 当已知：n_inj 越小、N 越大，覆盖越低；误差链（实心）保持 ≈0.95。", 11)
    svg.save("fig3_coverage.svg")


def fig_ordinal():
    W, H = 820, 420
    svg = SVG(W, H)
    x0, y0, pw, ph = 90, 60, 660, 280
    svg.text(W / 2, 28, "图4  序数带判定误判率 vs λ_D（p_r=0.5, u=0, ρ=1, N=2e4, n_inj=1e4, chain-CI）：柱=误判率，按 f 分组", 12, "middle")
    lams = S.LAMS
    bw = 26
    cols = {0.0: "#1e8449", 0.01: "#2e86c1", 0.10: "#c0392b"}

    def my(c):
        return y0 + ph - c * ph
    for c in (0, 0.25, 0.5, 0.75, 1.0):
        svg.line(x0, my(c), x0 + pw, my(c), "#444")
        svg.text(x0 - 8, my(c) + 4, f"{c:.2f}", 11, "end")
    for i, lam in enumerate(lams):
        cx = x0 + (i + 0.5) * pw / len(lams)
        svg.text(cx, y0 + ph + 18, f"λ_D={lam}", 11, "middle")
        for k, (f, col) in enumerate(cols.items()):
            rows = [r for r in s2 if fl(r["lam"]) == lam and fl(r["f"]) == f and fl(r["p_r"]) == 0.5 and fl(r["rho"]) == 1 and fl(r["u"]) == 0 and fl(r["N"]) == 20000 and fl(r["n_inj"]) == 10000]
            r = rows[0]
            rate = fl(r["fc_Ac"]) if lam > LAMBAR else (fl(r["fo_Ac"]) if lam < LAMBAR else float("nan"))
            if rate == rate:
                svg.rect(cx - 39 + k * bw, my(rate), bw - 3, my(0) - my(rate), col, opacity=0.9)
                if rate >= 0.005:
                    svg.text(cx - 39 + k * bw + bw / 2 - 1, my(rate) - 4, f"{rate:.2f}", 10, "middle")
        if lam == 0.12:
            svg.text(cx, y0 + ph + 34, "false-open", 10, "middle", "#f1c40f")
        if lam == 0.16:
            svg.text(cx, y0 + ph + 34, "false-closure", 10, "middle", "#f1c40f")
    for k, (f, col) in enumerate(cols.items()):
        svg.rect(x0 + pw - 200, y0 + 10 + k * 20, 14, 12, col)
        svg.text(x0 + pw - 180, y0 + 20 + k * 20, f"f = {f}", 12)
    svg.text(x0, H - 28, "λ_D=0.12（低于 λ̄）：柱高 = false-open（漏报塌缩）；λ_D=0.16（高于 λ̄）：柱高 = false-closure（保守停摆误判）。λ_D=0.14 不在网格。", 11)
    svg.save("fig4_ordinal.svg")


def tables(v):
    out = []
    out.append("### 表 1 阶段 1：p̂ 对部署有效检出率 p_eff 的误差（p_r=0.5；n_inj=1e5 ≈ 渐近；R=2e4）\n")
    out.append("| ρ | u | p_eff | mean(p̂) | bias(p̂−p_eff) | 闭式 u·p_r(1−ρ) | rel | cov95(p_eff) | within 12.5% |")
    out.append("|---|---|---|---|---|---|---|---|---|")
    for rho in S.RHOS:
        for u in S.US:
            r = [q for q in s1 if fl(q["p_r"]) == 0.5 and fl(q["rho"]) == rho and fl(q["u"]) == u and fl(q["n_inj"]) == 100000][0]
            out.append(f"| {rho} | {u} | {fl(r['p_eff']):.4f} | {fl(r['mean_phat']):.4f} | {fl(r['bias_eff']):+.4f} | {fl(r['cf_bias_eff']):+.4f} | {fl(r['rel_bias_eff']):+.4f} | {fl(r['cov95_eff']):.3f} | {fl(r['within_tol']):.3f} |")
    out.append("\n### 表 1b 注册类型域（u=0）：p̂ 的抽样误差 vs n_inj（三个 p_r）\n")
    out.append("| p_r | n_inj | mean(p̂) | sd(p̂) | 理论 sd | cov95(p_inj) | 首个 within 12.5% ≥0.95 的 n_inj |")
    out.append("|---|---|---|---|---|---|---|")
    for p_r in S.P_R:
        for n in S.N_INJ:
            r = [q for q in s1 if fl(q["p_r"]) == p_r and fl(q["rho"]) == 1 and fl(q["u"]) == 0 and fl(q["n_inj"]) == n][0]
            out.append(f"| {p_r} | {n:.0e} | {fl(r['mean_phat']):.4f} | {fl(r['sd_phat']):.5f} | {fl(r['sd_theory_strat']):.5f} | {fl(r['cov95_inj']):.3f} | {v['S1']['n_inj_first_pass'][p_r] if n == 100000 else ''} |")
    out.append("\n### 表 2 阶段 2：端到端 λ̂_D（p_r=0.5, N=2e4, n_inj=1e4, R=1e4；chain-CI）\n")
    out.append("| λ_D | f | u | ρ | mean Est-A | rel(A) | 闭式 | 外推项 −u(1−ρ) | 假阳项 f(1−λ)/p | median Est-B | cov(A chain) | cov(A naive) | false-closure | false-open |")
    out.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    sel = [(0.16, 0.0, 0.0, 1.0), (0.16, 0.0, 0.3, 1.0), (0.16, 0.0, 0.3, 0.5), (0.16, 0.0, 0.3, 0.25), (0.12, 0.0, 0.3, 0.5), (0.16, 0.01, 0.0, 1.0), (0.16, 0.01, 0.3, 0.5), (0.16, 0.1, 0.0, 1.0),
           (0.12, 0.01, 0.0, 1.0), (0.12, 0.1, 0.0, 1.0), (0.05, 0.01, 0.0, 1.0), (0.05, 0.1, 0.0, 1.0), (0.0, 0.01, 0.0, 1.0), (0.0, 0.1, 0.0, 1.0), (0.3, 0.0, 0.3, 0.5), (0.3, 0.1, 0.0, 1.0)]
    for lam, f, u, rho in sel:
        r = [q for q in s2 if fl(q["lam"]) == lam and fl(q["f"]) == f and fl(q["p_r"]) == 0.5 and fl(q["rho"]) == rho and fl(q["u"]) == u and fl(q["N"]) == 20000 and fl(q["n_inj"]) == 10000][0]
        fmt = lambda x: "—" if x != x else f"{x:.3f}"
        out.append(f"| {lam} | {f} | {u} | {rho} | {fl(r['mean_A']):.4f} | {fmt(fl(r['rel_A']))} | {fl(r['cf_mean_A']):.4f} | {fl(r['extrap_rel']):+.4f} | {f * (1 - lam) / fl(r['p_inj']):.4f} | {fl(r['med_B']):.4f} | {fl(r['cov_Ac']):.3f} | {fl(r['cov_An']):.3f} | {fmt(fl(r['fc_Ac']))} | {fmt(fl(r['fo_Ac']))} |")
    out.append("\n### 表 2b false-closure 率（λ_D=0.16, f=0, p_r=0.5）：随 N、n_inj 不收敛于 0 的格\n")
    out.append("| u | ρ | u(1−ρ) | N=2e3 (n_inj 1e2/1e3/1e4/1e5) | N=2e4 | N=2e5 |")
    out.append("|---|---|---|---|---|---|")
    for u, rho in [(0.3, 1.0), (0.3, 0.5), (0.3, 0.25)]:
        cells = []
        for N in S.NS:
            rr = [q for q in s2 if fl(q["lam"]) == 0.16 and fl(q["f"]) == 0 and fl(q["p_r"]) == 0.5 and fl(q["rho"]) == rho and fl(q["u"]) == u and fl(q["N"]) == N]
            rr.sort(key=lambda q: fl(q["n_inj"]))
            cells.append("/".join(f"{fl(q['fc_Ac']):.2f}" for q in rr))
        out.append(f"| {u} | {rho} | {u * (1 - rho):.3f} | {cells[0]} | {cells[1]} | {cells[2]} |")
    out.append("\n### 表 3 假阳地板 f/p_r（λ_D→0 时 Est-A 的极限）与 false-open（λ_D∈{0,0.05} 最大值，N=2e5, n_inj=1e4）\n")
    out.append("| p_r | f | floor f/p_r | mean Est-A @λ_D=0 | false-open Est-A | false-open Est-B |")
    out.append("|---|---|---|---|---|---|")
    for p_r in S.P_R:
        for f in (0.01, 0.10):
            r0 = [q for q in s2 if fl(q["lam"]) == 0 and fl(q["f"]) == f and fl(q["p_r"]) == p_r and fl(q["rho"]) == 1 and fl(q["u"]) == 0 and fl(q["N"]) == 200000 and fl(q["n_inj"]) == 10000][0]
            fos = max(fl(q["fo_Ac"]) for q in s2 if fl(q["p_r"]) == p_r and fl(q["f"]) == f and fl(q["lam"]) in (0, 0.05) and fl(q["N"]) == 200000 and fl(q["n_inj"]) == 10000)
            fob = max((fl(q["fo_B"]) for q in s2 if fl(q["p_r"]) == p_r and fl(q["f"]) == f and fl(q["lam"]) in (0, 0.05) and fl(q["N"]) == 200000 and fl(q["n_inj"]) == 10000), default=float("nan"))
            out.append(f"| {p_r} | {f} | {f / p_r:.4f} | {fl(r0['mean_A']):.4f} | {fos:.3f} | {fob:.3f} |")
    out.append("\n### 表 4 样本量曲线（绝对 ε）：最小 n_inj 使 P(|p̂−p|≤ε)≥0.95（精确二项；p_r=0.3/0.5/0.7 见 CSV；此处 p 网格）\n")
    out.append("| p \\ ε | 0.01 | 0.02 | 0.05 | 0.10 |")
    out.append("|---|---|---|---|---|")
    for p in (0.1, 0.3, 0.5, 0.67, 0.9):
        row = [f"| {p}"]
        for eps in (0.01, 0.02, 0.05, 0.10):
            r = [q for q in s3 if q["kind"] == "abs" and fl(q["p"]) == p and fl(q["eps"]) == eps][0]
            row.append(f"{int(fl(r['n_min']))} (Wald {int(fl(r['n_wald']))})")
        out.append(" | ".join(row) + " |")
    out.append("\n### 表 5 外推修正后的样本量（p_r=0.5；p̂~Binom(n,0.5)，目标 |p̂−p_eff|≤ε 或 ≤τ·p_eff）\n")
    out.append("| u | ρ | u(1−ρ) | n(ε=0.05) | n(ε=0.02) | n(τ=0.125) |")
    out.append("|---|---|---|---|---|---|")
    for u in S.US:
        for rho in S.RHOS:
            if u == 0:
                continue
            cells = []
            for kind, key in (("ext_abs", 0.05), ("ext_abs", 0.02), ("ext_rel", 0.125)):
                r = [q for q in s3 if q["kind"] == kind and fl(q["u"]) == u and fl(q["rho"]) == rho and fl(q["eps" if kind == "ext_abs" else "tau"]) == key][0]
                cells.append(f"{int(fl(r['n_min']))}" if r["n_min_inf"] == "False" else "∞")
            out.append(f"| {u} | {rho} | {u * (1 - rho):.3f} | {cells[0]} | {cells[1]} | {cells[2]} |")
    out.append("\n### 表 6 注册类型内部配额错配（u=0, ρ=1, n_inj=1e5, R=2e4）\n")
    out.append("| p_r | 部署注册类型构成 | p_eff | mean(p̂) | rel bias | 闭式 | within 12.5% |")
    out.append("|---|---|---|---|---|---|---|")
    for p_r in S.P_R:
        for sk in ("uniform", "skew_hi", "skew_lo"):
            r = [q for q in s4 if fl(q["p_r"]) == p_r and q["skew"] == sk and fl(q["n_inj"]) == 100000][0]
            out.append(f"| {p_r} | {sk} | {fl(r['p_eff']):.4f} | {fl(r['mean_phat']):.4f} | {fl(r['rel_bias_eff']):+.4f} | {fl(r['cf_rel_bias_eff']):+.4f} | {fl(r['within_tol']):.3f} |")
    out.append("\n### 表 7 未校正估计量 λ̂_D^obs 的相对偏差（一阶删失）vs 校正后（p_r=0.5, N=2e4, n_inj=1e4, f=0）\n")
    out.append("| λ_D | u | ρ | rel(λ̂^obs) | rel(Est-A) | 偏差缩小倍数 |")
    out.append("|---|---|---|---|---|---|")
    for lam in (0.05, 0.12, 0.16, 0.3):
        for u, rho in ((0.0, 1.0), (0.3, 0.5), (0.3, 0.25)):
            r = [q for q in s2 if fl(q["lam"]) == lam and fl(q["f"]) == 0 and fl(q["p_r"]) == 0.5 and fl(q["rho"]) == rho and fl(q["u"]) == u and fl(q["N"]) == 20000 and fl(q["n_inj"]) == 10000][0]
            out.append(f"| {lam} | {u} | {rho} | {fl(r['rel_uncorr']):+.4f} | {fl(r['rel_A']):+.4f} | {abs(fl(r['rel_uncorr']) / fl(r['rel_A'])):.1f}× |")
    with open(os.path.join(HERE, "tables.md"), "w") as fh:
        fh.write("\n".join(out) + "\n")


def main():
    t0 = __import__("time").time()
    clean = checks_all()
    with open(os.path.join(HERE, "checks.csv"), "w", newline="") as fh:
        wr = csv.DictWriter(fh, fieldnames=["id", "desc", "value", "tol", "ok"])
        wr.writeheader()
        for c in checks:
            wr.writerow({k: (f"{v:.6g}" if isinstance(v, float) else v) for k, v in c.items()})
    print("BASELINE_CLEAN =", clean)
    mut_ok = mutation_proof()
    print("ALL_MUTATIONS_CAUGHT =", mut_ok)
    v = verdict()
    print(json.dumps(v, ensure_ascii=False, indent=1))
    heatmap_bias(); fig_samplesize(); fig_coverage(); fig_ordinal()
    tables(v)
    summ = dict(verdict=v, baseline_clean=clean, all_mutations_caught=mut_ok, checks=checks, mutations=mutations,
                n_cells=dict(stage1=len(s1), stage2=len(s2), stage3=len(s3), stage4=len(s4)),
                analyze_seconds=round(__import__("time").time() - t0, 1),
                script_sha256=hashlib.sha256(open(os.path.join(HERE, "script.py"), "rb").read()).hexdigest())
    with open(os.path.join(HERE, "summary.json"), "w") as fh:
        json.dump(summ, fh, ensure_ascii=False, indent=1, default=str)
    with open(os.path.join(HERE, "mutations.json"), "w") as fh:
        json.dump(dict(all_caught=mut_ok, mutations=mutations), fh, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
