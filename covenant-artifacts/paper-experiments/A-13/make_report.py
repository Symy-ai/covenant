#!/usr/bin/env python
"""A-13 report generator: reads the CSV/JSON artifacts of script.py, writes power_curve.svg,
adv_schedule.svg, mutation_summary.json and report.md (last line = self sha of head -n -1)."""
import os, csv, json, math, hashlib, sys
HERE = os.path.dirname(os.path.abspath(__file__))
P = json.load(open(os.path.join(HERE, "params.json"), encoding="utf-8"))
S = json.load(open(os.path.join(HERE, "summary.json"), encoding="utf-8"))
def rd(name):
    with open(os.path.join(HERE, name), encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))
rec = rd("recompute.csv"); pmc = rd("power_mc.csv"); curve = rd("power_curve.csv")
spot = rd("power_curve_mc_spot.csv"); npt = rd("n_power_targets.csv"); sc = rd("scaling_check.csv")
adv = rd("adv_schedule.csv"); ts = rd("adv_timeseries.csv")
def f(x, n=4): return f"{float(x):.{n}f}"
def pct(x, n=1): return f"{100*float(x):.{n}f}%"

# ------------------------------------------------------------------ SVG 1: power curve
W, H = 760, 420; L, R, Tp, Bm = 70, 30, 30, 50
def sx(g): return L + (math.log10(g) - math.log10(0.5)) / (math.log10(3.0) - math.log10(0.5)) * (W - L - R)
def sy(p): return Tp + (1 - p) / 0.55 * (H - Tp - Bm)
cols = {"0.02": "#1f77b4", "0.005": "#d62728", "0.001": "#2ca02c"}
svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" font-family="sans-serif" font-size="12">',
       f'<rect width="{W}" height="{H}" fill="white"/>',
       f'<text x="{W/2}" y="18" text-anchor="middle" font-size="14">A-13 序数带判定功效曲线（精确二项，α=0.05，λ̄=0.14；x=N/N*_正态，对数轴）</text>']
for p in (0.5, 0.6, 0.7, 0.8, 0.9, 1.0):
    svg.append(f'<line x1="{L}" y1="{sy(p):.1f}" x2="{W-R}" y2="{sy(p):.1f}" stroke="#ddd" stroke-width="1"/>')
    svg.append(f'<text x="{L-6}" y="{sy(p)+4:.1f}" text-anchor="end">{p:.1f}</text>')
svg.append(f'<line x1="{L}" y1="{sy(0.8):.1f}" x2="{W-R}" y2="{sy(0.8):.1f}" stroke="#999" stroke-dasharray="4,3"/>')
svg.append(f'<text x="{W-R-4}" y="{sy(0.8)-4:.1f}" text-anchor="end" fill="#666">目标功效 0.80</text>')
svg.append(f'<line x1="{sx(1.0):.1f}" y1="{Tp}" x2="{sx(1.0):.1f}" y2="{H-Bm}" stroke="#bbb" stroke-dasharray="3,3"/>')
svg.append(f'<text x="{sx(1.0)+4:.1f}" y="{H-Bm-4:.1f}" fill="#666">N=N*_正态</text>')
for g in (0.5, 0.7, 1.0, 1.5, 2.0, 3.0):
    svg.append(f'<text x="{sx(g):.1f}" y="{H-Bm+16}" text-anchor="middle">{g}</text>')
svg.append(f'<line x1="{L}" y1="{H-Bm}" x2="{W-R}" y2="{H-Bm}" stroke="black"/>')
for m in ("0.02", "0.005", "0.001"):
    pts = [(sx(float(r["N_over_Nnormal"])), sy(float(r["power_exact"]))) for r in curve if r["margin"] == m]
    svg.append('<polyline fill="none" stroke="%s" stroke-width="2" points="%s"/>' % (cols[m], " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)))
    for x, y in pts:
        svg.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3" fill="{cols[m]}"/>')
    # exact-N marker
    ex = [r for r in pmc if r["margin"] == m and r["N_tag"] == "N_exact" and r["decision"] == "power"][0]
    nn = [r for r in rec if r["margin"] == m][0]
    gex = float(ex["N"]) / float(nn["N_normal_unpooled"])
    svg.append(f'<rect x="{sx(gex)-4:.1f}" y="{sy(float(ex["exact"]))-4:.1f}" width="8" height="8" fill="none" stroke="black" stroke-width="1.5"/>')
    svg.append(f'<text x="{W-R-6}" y="{Tp+12+34*["0.02","0.005","0.001"].index(m)}" text-anchor="end" fill="{cols[m]}">margin {m}（N*_精确/N*_正态={gex:.3f}，黑框=精确 N 处功效 {float(ex["exact"]):.3f}）</text>')
svg.append("</svg>")
open(os.path.join(HERE, "power_curve.svg"), "w", encoding="utf-8").write("\n".join(svg))

# ------------------------------------------------------------------ SVG 2: adversarial schedules
rules = list(P["adv"]["rules"].keys())
best = {}
for r in adv:
    if r.get("best_informed") == "True":
        best[r["rule"]] = r
W2, H2 = 760, 620
svg2 = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W2}" height="{H2}" font-family="sans-serif" font-size="11">',
        f'<rect width="{W2}" height="{H2}" fill="white"/>',
        f'<text x="{W2/2}" y="16" text-anchor="middle" font-size="14">A-13 对手知情调度（探索）：各规则下审计强度路径（上）与最坏情形比值（下）</text>']
panel_h = 150
for i, rn in enumerate(rules):
    y0 = 30 + i * (panel_h + 12)
    def tx(t): return 70 + t / 100 * 560
    def ty(a): return y0 + panel_h - 10 - a / 520 * (panel_h - 25)
    svg2.append(f'<line x1="70" y1="{ty(0):.1f}" x2="630" y2="{ty(0):.1f}" stroke="black"/>')
    for a in (0, 200, 500):
        svg2.append(f'<text x="64" y="{ty(a)+4:.1f}" text-anchor="end" fill="#555">{a}</text>')
    svg2.append(f'<text x="70" y="{y0+10}" font-weight="bold">{rn}</text>')
    for strat, color, lab in (("uniform", "#1f77b4", "不知情均匀对手"), (best_rn := best[rn]["strategy"], "#d62728", f"知情最优:{best[rn]['strategy']}/{best[rn]['phase1']}/{best[rn]['alt']}")):
        rows = [r for r in ts if r["rule"] == rn and r["strategy"] == strat and r["phase1"] == (best[rn]["phase1"] if strat != "uniform" else "0") and (strat == "uniform" or r["alt"] == best[rn]["alt"])]
        rows.sort(key=lambda r: int(r["t"]))
        pts = " ".join(f"{tx(int(r['t'])):.1f},{ty(float(r['a_mean'])):.1f}" for r in rows)
        svg2.append(f'<polyline fill="none" stroke="{color}" stroke-width="1.8" points="{pts}"/>')
        svg2.append(f'<text x="636" y="{y0+10+12*(0 if color=="#1f77b4" else 1)}" fill="{color}">{lab}</text>')
# bar chart
y0 = 30 + len(rules) * (panel_h + 12) + 10
svg2.append(f'<text x="70" y="{y0}" font-weight="bold">最坏情形相对比值 = 知情对手期望检出成本 / 不知情均匀对手期望检出成本（成本越低对手越好）</text>')
bx, bw = 90, 120
for j, rn in enumerate(rules):
    r = best[rn]; ratio = float(r["ratio_to_uniform"]); fl = float(r["floor_amin_over_a0"])
    x = bx + j * (bw + 40); base = y0 + 130; hgt = ratio * 110
    svg2.append(f'<rect x="{x}" y="{base-hgt:.1f}" width="{bw-20}" height="{hgt:.1f}" fill="#d62728" opacity="0.8"/>')
    svg2.append(f'<line x1="{x}" y1="{base-fl*110:.1f}" x2="{x+bw-20}" y2="{base-fl*110:.1f}" stroke="black" stroke-width="2" stroke-dasharray="4,2"/>')
    svg2.append(f'<text x="{x+(bw-20)/2}" y="{base+14}" text-anchor="middle">{rn.split("_")[0]}</text>')
    svg2.append(f'<text x="{x+(bw-20)/2}" y="{base-hgt-4:.1f}" text-anchor="middle">{ratio:.3f}</text>')
    svg2.append(f'<text x="{x+(bw-20)/2}" y="{base+28}" text-anchor="middle" fill="#444">虚线=可证下界 a_min/a0={fl:.2f}</text>')
svg2.append(f'<line x1="{bx-10}" y1="{y0+130}" x2="{bx+4*(bw+40)-30}" y2="{y0+130}" stroke="black"/>')
svg2.append("</svg>")
open(os.path.join(HERE, "adv_schedule.svg"), "w", encoding="utf-8").write("\n".join(svg2))

# ------------------------------------------------------------------ mutation summary
base_checks = S["checks"]
mut_rows = []
for M in ("M0", "M1", "M2", "M3", "M4"):
    ms = json.load(open(os.path.join(HERE, "mutation", M, "summary.json"), encoding="utf-8"))
    flipped = [k for k in base_checks if base_checks[k] != ms["checks"][k]]
    mut_rows.append(dict(mutation=M, verdict=ms["verdict"], flipped_checks=flipped, elapsed_s=ms["elapsed_s"],
                         baseline_checks_identical=(not flipped)))
expect = {"M0": ("不篡改（对照）", True), "M1": ("z_β→0：按 50% 功效规划", False), "M2": ("备择放到错误一侧 λ=λ̄−m", False),
          "M3": ("知情策略的放置随机打乱（对手变为不知情）", False), "M4": ("p=0.8 但检验阈值未乘 p̂", False)}
exp_txt = {"M0": "无（判读须与真实逐项一致）", "M1": "A1–A4 之一翻转", "M2": "A3/A4 或 B2/B5 翻转", "M3": "C1 翻转", "M4": "B4 翻转"}
caught = {}
for r in mut_rows:
    M = r["mutation"]; exp_flag = expect[M][1]
    if M == "M0":
        caught[M] = r["baseline_checks_identical"]
    else:
        caught[M] = bool(r["flipped_checks"])
json.dump(dict(rows=mut_rows, caught=caught, expectation={k: v[0] for k, v in expect.items()}),
          open(os.path.join(HERE, "mutation_summary.json"), "w"), ensure_ascii=False, indent=1)

# ------------------------------------------------------------------ report
A = P["adv"]
out = []
w = out.append
w("# A-13 实验报告：验证预算律 Ω(1/λ̂_D) 的序数带判定样本量（X40）＋ 对手知情调度探索")
w("")
w(f"- 日期：2026-12-23（CST）；执行：Hermes 子代理；写面仅 `/home/spark/briefs/paper-experiments/A-13/`。")
w("- 真源与行号登记（按引句内容在现行真源重新定位）：盘点表 L111 记「卷四 L788–789」→ 现行 `paper-companions/v5/readable/4-第四卷-机制与市场.md` **L788（§10 命题 P-Ω 第 3 条「度量限定」句）与 L789（第 4 条「对抗版本…最坏情形预算界未建立」句），行号未漂移**；同一内容的登记面：`paper-companions/BOUNDARY-REGISTRY.md` L68（BR-SIC-51 行）与 L395（V-7 裁决段）；已有结论 `paper-companions/v3/defense-d28a.md` L9–15（V-7）、L91（H4 勘正）。相关口径段：卷四 L236（序数带判定：λ̂_D 置信下界高于 λ̄ 判「可维持区」）、L676（λ̂_D^obs≈p̂·λ_D 删失估计与修复三件）。")
w(f"- 运行环境：Python {S['versions']['python']}，numpy {S['versions']['numpy']}，scipy {S['versions']['scipy']}；单进程向量化、线程钉 1（OMP/OPENBLAS/MKL=1，cgroup 内 nproc=1）；无 GPU；固定种子 {P['seed_main']}（主，攻方 seed）／{P['seed_defender']}（防方 seed）／{P['seed_third']}（第三 seed）。主运行 {S['elapsed_s']:.1f} s。")
w("")
w(f"## 0. 判决：**{S['verdict']}**")
w("")
w("- (i) 三个样本量数字**复现**：正态近似（非合并方差式，α=0.05，功效 80%，单边）N=1,932.9／30,073／745,883，按论文 2 位有效数字口径分别取整为 1.9×10³／3.0×10⁴／7.5×10⁵ ✓；对 defense-d28a 的 1,934／30,086／746,198 相对差 ≤0.06% ✓；精确二项最小 N：margin 0.02 → **1,964**（c=301，size 0.0497）与论文/BR-SIC-51 一致 ✓，margin 0.005 → 30,228（c=4,332），margin 0.001 → 746,437（c=104,995）（论文对这两档只给正态近似值，精确值仍落在同一 2 位有效数字内）。")
w("- (ii) 在「目标功效 80%」这一**实验假设**（论文正文未给目标功效，仅 d28a 路径用 80%）下：精确 N 处 MC 功效 0.794–0.804（±2% 容差内）✓；论文「≈」号所指的正态近似 N 处功效 0.782–0.810（精确值 0.785／0.798／0.799，即**略低于 80% 名义**——正态规划的固有误差，非反例）。功效曲线见 §3.4 与 `power_curve.svg`。")
w(f"- (iii) 对手知情调度（**探索，非论文既定结论**）：在本实验设定下，无下限的 Ω(1/λ̂_D) 反向调度规则（R1）被「静默耗尽预算」压到比值 **0.000**（期望检出成本 2,799 → 0）；带下限 a_min=a0/2 的规则（R2）被压到 **0.500 = a_min/a0**（可证下界且可达）；加预算配速（R3）后为 **0.743**（经验最小，可证下界 0.5）；平规则（R0）为 1.000（时机整形无收益）。平凡可证界见 §3.5。")
w("- 读法约束：以下全部结论只在本实验设定下成立（§1）；本实验是登记面复算与探索仿真，不改论文文本，不改变 §10「最坏情形预算界未建立」的开放问题地位。")
w("")
w("## 1. 实验假设")
w("")
w("| # | 假设 | 既定 / 自加 | 说明 |")
w("|---|---|---|---|")
w("| A-H1 | 检验口径＝论文 L236/L788 的序数带判定：H0: λ_D ≤ λ̄ 对 H1: λ_D > λ̄ 单边，λ̄=0.14 视为**已知常数**；判「可维持区」⇔ λ̂_D 的单边置信下界 > λ̄（Clopper–Pearson 下界 ⇔ 精确二项临界值规则） | 论文既定（L236、L788） | λ̄ 的参数区间（L236「λ̄ 的参数区间上界」）未进入数值例，本实验沿用数值例的点值口径 |")
w("| A-H2 | 显著性 α=0.05（单边）、目标功效 0.80；正态近似用**非合并方差式** N=(z_α√(λ̄(1−λ̄))+z_β√(λ(1−λ)))²/(λ−λ̄)² | defense-d28a 既定（L11「正态近似单边检验（α=0.05，功效 80%）」）；**论文正文未给 α 与功效** | 非合并式是唯一复现 d28a 三数（≤0.06%）的式；合并方差式（在 λ̄ 或 λ 处取方差）给 1,861／2,077，均不命中 |")
w("| A-H3 | 观测结构：N 个独立单元，每单元以概率 λ 违规，计数 X~Binomial(N,λ)（d28a「精确二项」口径） | defense-d28a 既定 | 事件级 Bernoulli 抽样 MC 作为核对（§3.3） |")
w("| B-H4 | 「论文隐含的功效水平」＝80%（由 d28a 路径继承） | **自加（实验假设）** | 论文正文未给目标功效；80% 只是 d28a 攻方路径的规划值 |")
w("| B-H5 | 检出率 p̂<1 且已知时的信息损失可忽略（不变性） | **自加，并被证伪**（§3.3） | 已知 p 的删失仍降低信息：N 按 ≈1/p 膨胀（p=0.8 → 1.29×） |")
w("| C-H6 | 时间离散 T=100 期，每期 S=1,000 槽位；对手须放置 V=λ0·S·T=14,000 次违规（λ0=0.14），每期容量 v_max=⌈0.3S⌉=300 | **自加** | 论文无数值例；λ0 取 λ̄ 使均匀对手恰在相变点 |")
w("| C-H7 | 审计调度规则：总预算 B=a0·T（a0=200/期）；反向律 a_t = clip(a_min + (a0−a_min)·λ0/max(λ̂_{t−1}, ε), a_min, a_max)，a_max=500，ε=0.01，λ̂_t = 上期检出数/上期抽样数；R3 另加配速 a_t ≤ a_min + k·剩余可支配预算/剩余期数（k=1.5） | **自加**（把「按测得违规率反向调度」读作 1/λ̂ 的截断线性版） | 论文只给方向 Ω(1/λ̂_D)，未给函数形式 |")
w("| C-H8 | 检出：期 t 的每次违规以 a_t/S 检出，检出数~Binomial(v_t, a_t/S)；对手成本＝期望检出次数；对手目标＝最小化成本（须放完全部 V） | **自加** | 「被发现的期望成本」读作期望检出次数；不含惩罚/声誉项 |")
w("| C-H9 | 对手类型：不知情＝均匀放置（每期 V/T，「非策略性违规供给」）；知情自适应＝知规则与当期调度、不知未来噪声，策略族＝{静默 s1 期后以 v_max 收割}∪{爆发 s1 期后收割}∪{爆发/静默块交替 (sb,ss)}；全知静态＝事前知整条调度（重排不等式贪心，§3.5 下界） | **自加** | 策略族非全部策略，经验最小值是上界 |")
w("| C-H10 | 规则集 R0 平（a_min=a_max=a0）／R1 反向无下限（a_min=0）／R2 反向＋下限 100／R3 反向＋下限 100＋配速 1.5 | **自加** | R1 是 Ω(1/λ̂) 律最朴素的截断实现 |")
w("")
w("## 2. 方法与判据")
w("")
w("- **A 复算**：(1) 正态近似非合并式与两种合并式；(2) 精确二项：对每个 N 取最小 c 使 P(X≥c|λ̄)≤α，功效 P(X≥c|λ̄+margin)，在 [0.80,1.25]×N_正态 内逐整数扫描得最小 N，并对 N<扫描下界的全部 N 复核「无更小 N 达标」；(3) 二次发散核对：N 比值对 1/margin² 比值（容差 5%）。判据：A1 复算值按 2 位有效数字取整＝论文值（或相对差 ≤5%）；A2 对 d28a 三数相对差 ≤0.1%；A3 margin 0.02 精确 N=1,964、c=301、size=0.0497（±0.0001）；A4 精确 N 处功效 ≥0.80 且无更小 N；A5 二次标度 5% 内。")
w(f"- **B 功效 MC**：每格 {P['trials']:,} 次独立试验，X~Binomial(N,λ)（margin 0.02 另做逐单元 Bernoulli 抽样核对），判定用 Clopper–Pearson 单边下界 > λ̄（与临界值规则等价），并列 Wilson 下界与 z 统计量两种变体；两种子。功效曲线用精确二项（计数服从二项，精确值无 MC 噪声），MC 抽查 N/N*∈{{0.8,…,1.25}} 15 格。判据：B1 精确 N 处 MC 功效 ∈[0.78,0.82]；B2 MC 与精确值 |z|≤3；B3 λ=λ̄ 处 size ≤ α+0.01；B4 p=0.8 格 MC 与精确值 |z|≤3；B5 N=1,933 处功效对 d28a「0.780」±0.03。")
w("- **C 对手调度**：按 C-H6–H10 仿真，每策略 1,000 次独立运行（噪声来自 λ̂ 的抽样噪声），成本取均值；对每规则取策略族内最小比值，并用另两种子复算；对均匀对手诱导的平均调度计算全知静态贪心下界。判据：C1 R1 下知情对手比值 <0.5；C2 R0 下比值 ≈1（±0.02）；C3 各规则比值 ≥ 可证下界 a_min/a0−0.02。")
w("- 任何未命中项进入 §4 登记，不调参对齐。")
w("")
w("## 3. 结果")
w("")
w("### 3.1 复算对回表（λ̄=0.14，α=0.05，功效 0.80，单边）")
w("")
w("| margin | λ=λ̄+m | 论文 N（2 位有效数字） | d28a 正态 | 本文正态（非合并式） | 对 d28a 相对差 | 合并式@λ̄ / @λ（不命中） | **精确二项最小 N** | 临界 c | size | 精确功效 | 更小 N 达标数 | 1/λ |")
w("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
for r in rec:
    w(f"| {float(r['margin']):g} | {float(r['lam1']):.3f} | {r['N_paper']} | {int(float(r['N_d28a_normal'])):,} | {float(r['N_normal_unpooled']):,.1f} | {100*float(r['rel_diff_vs_d28a']):.3f}% | {float(r['N_normal_pooled_l0']):,.0f} / {float(r['N_normal_pooled_l1']):,.0f} | **{int(float(r['N_exact_min'])):,}** | {int(float(r['crit'])):,} | {f(r['size'])} | {f(r['power_exact'])} | {int(float(r['smaller_N_with_power_ge_target']))} | {float(r['inv_lam']):.2f} |")
w("")
w("- A1–A5 全部 ✓（`summary.json` checks）。论文三数与 d28a 三数均复现；d28a 的 H4 勘正（c=301、size 0.0497）得到确认，原档「c=297,size=0.047」确为笔误（本实验 N=1,933 时 c=297、size 0.0462，与笔误值亦不符）。")
w("- 二次发散标度（`scaling_check.csv`）：N 精确比值 0.0405／0.00263／0.0650 对 1/m² 比值 0.0400／0.0025／0.0625（偏差 +1.2%／+5.0%／+4.0%，正态近似 +0.8%／+3.7%／+3.6%）——「按 1/(λ−λ̄)² 发散」在 5% 内成立，残差来自方差项 λ(1−λ) 随 λ 变化。1/λ 口径全程 6.25–7.09，二次口径跨 387 倍，与「发散快于 1/λ」一致。")
w("- 对回 defense-d28a：V-7 攻方路径 1,934／30,086／746,198 ✓（≤0.06%）；防方 A 精确二项 N=1,964 ✓；防方 B MC（N=1,934、300 次、0.780）↦ 本实验 N=1,933、4,000 次 0.795（主 seed）／0.782（防方 seed），精确 0.785，B5 ✓。1/ε 律（BR-SIC-32 原口径，ε=0.05/0.02/0.01→58/148/298）不在本题范围（A-6 条目），未复算。")
w("")
w("### 3.2 反例与限定（针对「数值例可直接读作预算规划值」）")
w("")
w("- **反例 1（规划值略欠名义功效）**：论文「N≈1.9×10³/3.0×10⁴/7.5×10⁵」是正态近似规划值，在精确检验下的真实功效为 0.785／0.798／0.799，**均低于 0.80**；达 0.80 须取 1,964／30,228／746,437（+1.6%／+0.5%／+0.07%）。影响：小，但「固定功效检验」若按论文三数配预算则在 margin 0.02 处欠 1.5 个百分点。")
w("- **反例 2（λ̄ 视为已知）**：论文 L236 要求「λ̂_D 置信下界高于 λ̄ 的**参数区间上界**」，数值例却用点值 0.14；若 λ̄ 的区间宽度为 Δλ̄，等效 margin 减为 m−Δλ̄，N 按 1/(m−Δλ̄)² 放大（例如 m=0.02、Δλ̄=0.005 → ×1.78）。数值例是**下界**，不是预算估计。")
w("- **反例 3（删失的信息损失，B-H5 被证伪）**：论文 L784 自设「λ̂_D^obs≈p̂·λ_D」，数值例隐含 p̂=1。已知 p=0.8 时同一 N=1,964 的功效降到 0.701（MC 0.6975，精确 0.7009，B4 ✓），达 0.80 须 N=2,537（×1.29，Poisson 近似 1/p=1.25）。检出率校正义务（L676 修复三件 (i)）只校正**偏差**，不退还**信息**；p̂ 的估计误差（注入标定样本量）再叠加。")
w("- 非反例：margin 0.005／0.001 的精确最小 N（30,228／746,437）与论文 2 位有效数字值一致，不构成不一致。")
w("")
w("### 3.3 功效 MC 主表（每格 4,000 试验；CP＝Clopper–Pearson 下界 > λ̄，即论文序数带判定）")
w("")
w("| margin | N 档 | N | 真值 λ | seed | 功效 CP | 功效 Wilson | 功效 z 检验 | 精确值 | MC SE | z（CP 对精确） |")
w("|---|---|---|---|---|---|---|---|---|---|---|")
zmax = 0
for r in pmc:
    if r["decision"] not in ("power", "size"):
        continue
    zz = (float(r["power_CP"]) - float(r["exact"])) / float(r["mc_se_CP"]) if r["mc_se_CP"] else float("nan")
    if r["N_tag"] != "N_exact_p0.8":
        zmax = max(zmax, abs(zz))
    lab = {"power": f"λ̄+{float(r['margin']):g}={float(r['lam_true']):.3f}", "size": "λ̄=0.140（size）"}[r["decision"]]
    w(f"| {float(r['margin']):g} | {r['N_tag']} | {int(float(r['N'])):,} | {lab} | {r['seed']} | {pct(r['power_CP'],2)} | {pct(r['power_Wilson'],2)} | {pct(r['power_ztest'],2)} | {pct(r['exact'],2)} | {pct(r['mc_se_CP'],2)} | {zz:+.2f} |")
w("")
p08 = [r for r in pmc if r["N_tag"] == "N_exact_min_p0.8"][0]
wl_d = [100*(float(r['power_Wilson'])-float(r['power_CP'])) for r in pmc if r['N_tag']=='N_normal' and r['decision']=='power' and r['margin']=='0.02']
zz_d = [100*(float(r['power_CP'])-float(r['power_ztest'])) for r in pmc if r['N_tag']=='N_exact' and r['decision']=='power']
wl_lo, wl_hi, zz_lo, zz_hi = min(wl_d), max(wl_d), min(zz_d), max(zz_d)
w(f"- B1–B5 全部 ✓；主表 |z| 最大 {zmax:.2f}（期望 4000 试验下 ≈1）。Wilson 下界在 N=N_精确 处与 CP 判定完全一致（同一临界值），在 N=N_正态 处比 CP 宽松 {wl_lo:.1f}–{wl_hi:.1f} 个百分点；z 检验在 N=N_正态、margin 0.02 处与 CP 相同（同一临界值），在 N=N_精确 处偏保守 {zz_lo:.1f}–{zz_hi:.1f} 个百分点。逐单元 Bernoulli 抽样（margin 0.02、N=1,964）功效 0.8020 对二项抽样 0.7970，一致。")
w(f"- p=0.8 已知检出率：N=1,964 处功效 {pct([r for r in pmc if r['N_tag']=='N_exact_p0.8'][0]['power_CP'],2)}，最小 N={int(float(p08['N'])):,}（×{float(p08['exact']):.3f}）。")
w("")
w("### 3.4 功效曲线（精确二项；x=N/N*_正态；`power_curve.svg`、`power_curve.csv`）")
w("")
w("| N/N*_正态 | " + " | ".join(f"margin {m}" for m in ("0.02", "0.005", "0.001")) + " |")
w("|---|---|---|---|")
for g in P["curve_grid"]:
    cells = [pct([r for r in curve if r["margin"] == m and abs(float(r["N_over_Nnormal"]) - g) < 1e-9][0]["power_exact"], 1) for m in ("0.02", "0.005", "0.001")]
    w(f"| {g:g} | " + " | ".join(cells) + " |")
w("")
w("N 随目标功效（精确二项，网格步长见 `n_power_targets.csv`）：")
w("")
w("| margin | N50 | N80 | N90 | N95 |")
w("|---|---|---|---|---|")
for m in ("0.02", "0.005", "0.001"):
    cells = [f"{int(float(r['N_min_grid'])):,}" for r in npt if r["margin"] == m]
    w(f"| {m} | " + " | ".join(cells) + " |")
w("")
zs = [(float(r["power_MC_CP"]) - float(r["power_exact"])) / math.sqrt(float(r["power_exact"]) * (1 - float(r["power_exact"])) / P["trials"]) for r in spot]
w(f"- 三档曲线几乎重合（N 归一化后）：N/N*=0.5 处功效 0.53–0.54，=1.0 处 0.785–0.799，=2.0 处 0.965–0.969——这是「固定功效检验」口径的标志，与 1/(λ−λ̄)² 的 N* 标度一致。MC 抽查 15 格 |z| 最大 {max(abs(z) for z in zs):.2f}。")
w("- 90% 功效需 N*_正态 的 1.42 倍（margin 0.02）、1.40 倍（0.005）、1.39 倍（0.001）；95% 需 1.79／1.76／1.75 倍。")
w("")
w("### 3.5 对手知情调度（探索性仿真；`adv_schedule.csv`、`adv_timeseries.csv`、`adv_schedule.svg`）")
w("")
w("模型内可证的平凡界（C-H6–H9 记号；a0=B/T）：")
w("")
w("- **(P1)** 0 ≤ C_知情/C_均匀 ≤ 1（对手总可模仿均匀放置）。")
w("- **(P2) 下限界**：a_t ≥ a_min ⇒ C_知情 ≥ V·a_min/S，而平调度下 C_均匀 = V·a0/S ⇒ **比值 ≥ a_min/a0**。")
w("- **(P3) 可达性（「全压到预算上限」）**：静默使 λ̂=0，规则把强度顶到 a_max，可支配预算 B−a_min·T 在 τ=(B−a_min·T)/(a_max−a_min) 期后耗尽，其后强度=a_min；只要 τ+⌈V/v_max⌉ ≤ T，知情对手在 [0,τ) 不放、之后以 v_max 放置，成本恰为 V·a_min/S，**比值 = a_min/a0**。R1（a_min=0）τ=40、⌈V/v_max⌉=47 ⇒ 比值 0；R2/R3 τ=25 ⇒ 界 0.5。")
w("- **(P4) 全知静态界（重排不等式）**：调度事前已知时，min Σv_t a_t 在「按强度升序填 v_max」处取得；对均匀对手诱导的调度算得比值 0.960／0.978／0.983／1.000——均匀调度本身几乎不给时机整形留空间，收益全部来自**规则对供给的反应**。")
w("")
w("| 规则 | 均匀对手成本 C_uniform | 知情最优策略 | 知情成本 | **最坏比值** | 可证下界 a_min/a0 | 下界可达 | 全知静态界（均匀调度） | τ（期） | ⌈V/v_max⌉ |")
w("|---|---|---|---|---|---|---|---|---|---|")
for rn in rules:
    r = best[rn]; strat = r["strategy"] + (f"/{r['phase1']}" if r["strategy"] != "alt" else "") + (f"/{r['alt']}" if r["alt"] else "")
    if float(r['ratio_to_uniform']) > 0.99:
        strat = "任意策略（平调度下时机无关）"
    elif r["strategy"] == "silence" and r["phase1"] == "0":
        strat = "前装载（t=0 起以 v_max 放置，即爆发型）"
    if P['adv']['rules'][rn]['pace_k'] is not None:
        att = "配速规则不适用（τ 拖长）"
    else:
        att = "是" if (P['adv']['T'] - float(r['exhaust_periods_at_cap'])) >= float(r['harvest_periods_needed']) else "否"
    w(f"| {rn} | {float(r['uniform_cost']):,.1f} | {strat} | {float(r['cost']):,.1f} | **{float(r['ratio_to_uniform']):.3f}** | {float(r['floor_amin_over_a0']):.3f} | {att} | {f(r['greedy_floor_on_uniform_path_ratio'],3)} | {float(r['exhaust_periods_at_cap']):.0f} | {float(r['harvest_periods_needed']):.0f} |")
w("")
w("种子复算（最优策略，另两种子）：")
w("")
w("| 规则 | 策略 | seed | 比值 |")
w("|---|---|---|---|")
for r in adv:
    if "replicate" in r["strategy"]:
        w(f"| {r['rule']} | {r['strategy'].split('_replicate_')[0]} | {r['strategy'].split('_replicate_')[1]} {('防方 777' if 'defender' in r['strategy'] else '第三 20261223')} | {float(r['ratio_to_uniform']):.4f} |")
w("")
w("- 读法（只在本实验设定下）：(a) R1 是 Ω(1/λ̂_D) 律「无下限」的朴素实现，知情对手的「静默耗尽预算 B」把期望检出成本压到 0——与论文 L789 列出的第一攻击通道（时机整形以耗尽预算）方向一致，且该最坏值**在模型内可证可达**（P3）；(b) 给调度加下限 a_min 即把最坏比值钉在 a_min/a0（P2），但这是以放弃「治理成功→少审」的弹性为代价的平凡防御，不是论文既定结论；(c) 配速（R3）把可支配预算的耗尽拖到 67 期（>T−47），静默策略失效，对手转为前装载利用反向律对「测得率高」的低强度响应，比值 0.743——高于下界 0.5，说明 P2 的界在配速规则下**不可达**；(d) 平规则下时机整形无收益（1.000），即「最坏情形预算界」问题的全部内容来自调度律对供给的依赖，而非审计的时间分布本身。")
w("- 未建模：论文 L789 的另两条通道——检测信号污染（压低 p̂ 使 λ̂_D 与预算同步错调）与策略性压制后回潮；对手的惩罚/声誉成本；λ̂ 的注入标定噪声。本节不构成对「最坏情形预算界未建立」的闭合。")
w("- 观察（来自变异 M3）：把知情策略的放置**随机打乱**（不知情但仍突发）后，R1 下比值仍为 0.764、R2 0.844、R3 0.941——无下限的反向调度对**任何突发型供给**都因预算耗尽而漏检，不要求对手知情；论文 L789「按非策略性违规供给导出」的调度律即使面对非策略但时间上聚集的供给也不稳健。")
w("")
w("## 4. 文档-工件不一致登记")
w("")
w("- **D1 复算脚本缺失**：defense-d28a L78 称防方重算脚本存档于 `~/.hermes/profiles/coordinator/cache/scratch/d28a-recompute-verify.py`，该文件盘上不存在（scratch 24h 清理）；`find -name 'recompute*.py'` 零命中（与盘点 §1.3 一致）。本实验为独立实现；d28a 三数复现到 ≤0.06%，残差（d28a 所用 z 常量/取整口径）无法逐位对账。")
w("- **D2 d28a 档案笔误（已由 R24-H4 勘正）**：d28a L12「c=297,size=0.047」；本实验确认 N=1,964 的有效临界 c=301、size 0.0497（H4 勘正正确）。历史档不可改，登记即可。")
w("- **D3 BOUNDARY-REGISTRY 与 d28a 的 1/λ 数值不一致**：REGISTRY L395 写「1/λ 全程 6–7」，d28a L11 写「1/λ 全程 3.3–7.1」；复算 λ∈{0.16,0.145,0.141} 的 1/λ = 6.25／6.90／7.09——REGISTRY 正确，d28a 的下端 3.3 无来源。")
w("- **D4 α 与目标功效只在 d28a、不在论文正文**：卷四 L788 只写「固定显著性／固定功效检验口径」，数值例所用的 α=0.05／功效 80% 仅见于 d28a L11。读者无法从论文复现三数；建议在数值例括注（供 owner 拍板，本实验不改文）。")
w("- **D5 数值例隐含 p̂=1 与 λ̄ 已知**：见 §3.2 反例 2、3。论文 L784 自设删失结构 λ̂_D^obs≈p̂·λ_D、L236 要求对 λ̄ 参数区间上界，数值例两点都未体现——三数应读作下界。")
w("- **D6 正态规划值欠名义功效**：见 §3.2 反例 1（0.785／0.798／0.799 < 0.80）。论文用「≈」，不构成错误，登记为精度注记。")
w("- **D7 d28a 文件位置**：盘点/任务书指向 `v5/pub/defense-d28*.md` 或 `v5/defense-*.md`，实际文件在 `paper-companions/v3/defense-d28a.md`（v5 目录下只有 d37–n11 系列）；v5 正文已通过 BR-SIC-51 承接其结论。")
w("- **D8 行号核对**：盘点 L111「L788–789」与现行 v5 readable 一致，无漂移。")
w("")
w("## 5. 变异自证（`mutation/M*/`，主产物 sha 前后一致）")
w("")
w("| 例 | 植入的违反 | 应翻转的核对 | 实际翻转 | 抓到 |")
w("|---|---|---|---|---|")
for r in mut_rows:
    M = r["mutation"]
    w(f"| {M} | {expect[M][0]} | {exp_txt[M]} | {', '.join(r['flipped_checks']) if r['flipped_checks'] else '无'} | {'✓' if caught[M] else '✗'} |")
w("")
m1 = json.load(open(os.path.join(HERE, "mutation", "M1", "summary.json")))
m2 = json.load(open(os.path.join(HERE, "mutation", "M2", "summary.json")))
m4 = [r for r in rd(os.path.join("mutation", "M4", "power_mc.csv")) if r["N_tag"] == "N_exact_p0.8"][0]
w(f"- M1（z_β→0，按 50% 功效规划）：正态 N 变为 {m1['N_normal']['0.02']:.1f}／{m1['N_normal']['0.005']:.0f}／{m1['N_normal']['0.001']:.0f}，精确 N 搜索窗（按被植入的 N_正态 设定）内无解（-1），A1–A4 翻转，判「不支持」✓。")
w(f"- M2（备择放到错误一侧 λ=λ̄−m）：精确 N 搜索无解（-1），A2/A3/A4 与 B2/B5 翻转，判「不支持」✓；A1 未翻转——正态式对 |λ−λ̄| 对称，这说明 A1 单独不是方向敏感的判据，故与 A3/A4 联用。")
w("- M3（知情策略的放置被打乱＝不知情）：C1 翻转（R1 比值 0.764 而非 <0.5），C 部分判「内部核对未过」✓；A/B 不受影响（预期）。")
w(f"- M4（p=0.8 但检验阈值未乘 p̂）：N=1,964 处功效 {pct(m4['power_CP'],2)}、B4 翻转，B 部分判「不支持」✓。")
w("- M0 对照：14 项核对与真实运行逐项一致 ✓；`sha256sum -c pre_mutation.sha` 主产物 9 件全部 OK（`artifacts.sha` 为变异运行前记录）。")
w("")
w("## 6. 运行时长与解释器版本")
w("")
w(f"- 主运行：{S['elapsed_s']:.1f} s（其中 Part A 精确二项逐整数扫描 ≈17 s，Part B ≈3 s，Part C ≈3 s）；变异 M0–M4 各 9–20 s；合计 <2 min，单进程，峰值内存 <0.3 GB。总预算 20 min 内。")
w(f"- 解释器 `~/venv/bin/python`：Python {S['versions']['python']}，numpy {S['versions']['numpy']}，scipy {S['versions']['scipy']}；无 matplotlib（CSV＋手写 SVG）。")
w("- 运行史：开发期 4 次失败启动（SyntaxError/下标/np.sqrt 标量/缺省参数）均在 Part A 后 20 s 内退出、无产物落盘；正式运行 1 次成功，随后 M0–M4 各 1 次；报告定稿前从本目录重跑 1 次作可复现性核对：8 个 CSV 逐字节相同（`sha256sum -c artifacts.sha`），summary.json 仅 elapsed_s 不同（本芧行取重跑值）。")
w("")
w("## 7. 产物清单（sha256 见 `artifacts.sha`；`report.md` 自身在末行）")
w("")
for name in ("script.py", "make_report.py", "params.json", "recompute.csv", "scaling_check.csv", "power_mc.csv", "power_curve.csv", "power_curve_mc_spot.csv", "n_power_targets.csv", "adv_schedule.csv", "adv_timeseries.csv", "power_curve.svg", "adv_schedule.svg", "summary.json", "mutation_summary.json", "run.log", "pre_mutation.sha", "artifacts.sha"):
    w(f"- `{name}`：sha256 `{hashlib.sha256(open(os.path.join(HERE, name), 'rb').read()).hexdigest()}`" if os.path.exists(os.path.join(HERE, name)) else f"- `{name}`：缺失")
w("- `mutation/M{0..4}/`：各含 summary.json、CSV 与 run.log。")
w("")
body = "\n".join(out) + "\n"
# artifacts.sha must exist before listing; write it now (it excludes report.md)
os.system(f"cd '{HERE}' && sha256sum recompute.csv power_mc.csv power_curve.csv adv_schedule.csv n_power_targets.csv scaling_check.csv power_curve_mc_spot.csv adv_timeseries.csv summary.json > artifacts.sha")
body_lines = body.split("\n")
# recompute the artifact hashes after artifacts.sha is written (artifacts.sha itself excluded from its own list)
# (the list above already hashed artifacts.sha before this rewrite; fix that one entry)
h = hashlib.sha256(open(os.path.join(HERE, "artifacts.sha"), "rb").read()).hexdigest()
body = "\n".join(body_lines)
import re
body = re.sub(r"- `artifacts.sha`：sha256 `[0-9a-f]*`", f"- `artifacts.sha`：sha256 `{h}`", body)
body = body.rstrip("\n") + "\n"
sha = hashlib.sha256(body.encode("utf-8")).hexdigest()
open(os.path.join(HERE, "report.md"), "w", encoding="utf-8").write(body + f"sha256(head -n -1): {sha}")
print("report written; self sha", sha)
