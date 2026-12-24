#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""make_report.py —— 由 script.py 落盘的 CSV/JSON 生成 report.md（§1–§6）；末行 sha 由调用方追加。"""
import csv, hashlib, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))


def rd(name):
    with open(os.path.join(HERE, name), newline="") as f:
        return list(csv.DictReader(f))


def js(name):
    with open(os.path.join(HERE, name)) as f:
        return json.load(f)


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for ch in iter(lambda: f.read(1 << 20), b""):
            h.update(ch)
    return h.hexdigest()


def pct(x, d=2):
    return "—" if x is None or x == "" else f"{float(x)*100:.{d}f}%"


def sci(x):
    v = float(x)
    return "0（恒等）" if v == 0 else f"{v:.2e}"


def num(x, d=3):
    return "—" if x is None or x == "" else f"{float(x):.{d}f}"


per_gen, grid, conc, gn, summ = rd("per_gen.csv"), rd("sensitivity_grid.csv"), rd("concentration_scan.csv"), rd("gamma_noise.csv"), rd("sensitivity_summary.csv")
S, V, M, P = js("summary.json"), js("verdict.json"), js("mutation_summary.json"), js("params.json")
sc = S["selfcheck"]
rows = lambda **kw: sorted([r for r in per_gen if all(r[k] == v for k, v in kw.items())], key=lambda r: int(r["T"]))
L = []
w = L.append

w("# A-10 固定集中参数近似 vs 精确 pushforward（盘点 X14）——实验报告")
w("")
w("- 日期：2026-12-23（CST）；执行：Hermes 子代理；写面仅 `/home/spark/briefs/paper-experiments/A-10/`（新建）。")
w(f"- 验证对象：卷一 §4 估计链（`paper-companions/v5/readable/1-第一卷-代际基础.md`，sha256 `{S['paper_sha'][:16]}…`，勘误 D-109 后现行文本）。引句（现 L362–365）：「这是对演化中不确定性的固定集中参数近似，不是确定性棘轮映射下的精确 pushforward 分布——若把该映射逐点作用于每个 q₀ ∈ [0,1]，四代后 q 的支撑集将被映射到 [1−0.85⁴, 1] ≈ [0.478, 1]，已越过 q\\* = 0.404，将给出 P(q < q\\*) = 0」。相关定义同行号：R₀ = P(q < q\\*) ≈ 30%（L339）、q\\* = 0.404（L352）、棘轮更新 μ(t+1) = μ(t) + 0.15(1−μ(t))（L357）、四代风险 0.7% 与 2.3% / 表 1 ≈ 0.5–3%（L367–369、L386）。")
w(f"- 工件：`lean-papers/covenant-artifacts/estimation_chain.py`（只 import 其 `calibrate_beta`/`qstar`，不改；运行前后 sha256 均 `{S['ec_sha_before'][:16]}…`，零改动）。")
w(f"- 运行环境：Python {S['python'].split()[0]}，numpy {S['numpy']}，scipy {S['scipy']}；单进程向量化；主种子 {S['seed']}；MC 每格 N = {S['n_mc']:,}。计算时长 {S['runtime_s']:.1f} s（§6）。")
w("")
w(f"## 0. 结论：**{V['verdict']}**")
w("")
c1, c2, c3, c4 = V["c1_detail"], V["c2_detail"], V["c3_detail"], V["c4_detail"]
band = c2["table1_fourth_band"]["values"]
w(f"- **论文句的三项可检内容全部复现（在本实验设定下）**：(i) 四代后支撑集下沿 1−0.85⁴ = {sc['support_T4']:.5f} ≈ 0.478 ✓；(ii) 精确 pushforward 的 P(q < q\\*) = 0 **恒等成立**（解析：x₄ = 1 − (1−q\\*)/0.85⁴ = {c1['max_x_T']:+.4f} < 0，与先验无关；MC 全部 6 格 0/{S['n_mc']:,}，Clopper–Pearson 95% 上界 {c1['mc_upper95_cp']:.1e}）；(iii) 论文所报四代风险 0.7% / 2.3% 是固定集中参数近似的情景估计，复算 {pct(c2['fourth_gen_shape1']['value'])} / {pct(c2['fourth_gen_shape2']['value'])} ✓。")
w(f"- **误差量级判决**：近似**恒高估**风险（全部 {c3['n_per_gen']} 个逐代格 + {c3['n_grid']} 个敏感性网格格无一例外，方向保守）。绝对误差 = 近似值本身（精确值 ≥ 0）：论文中心参数（Δq = 0.15）四代处 **{max(c2['fourth_gen_shape1']['value'], c2['fourth_gen_shape2']['value'])*100:.2f} pp 以内**（形状 1 {pct(c2['fourth_gen_shape1']['value'])}、形状 2 {pct(c2['fourth_gen_shape2']['value'])}）；表 1 口径（Δq 0.1–0.2、两形状、T ≤ 4）最大 **{c4['table1_band_max_abs_gap_pp']['value']:.2f} pp**（形状 2、Δq = 0.10、T = {c4['table1_band_max_abs_gap_pp']['T']}；四代处 {c4['table1_band_T4_max_abs_gap_pp']['value']:.2f} pp）。**相对误差随代数发散**：T = 3 处近似/精确 = {float(rows(shape='1', dq='0.15', T='3')[0]['ratio']):,.0f}×（形状 1）/ {float(rows(shape='2', dq='0.15', T='3')[0]['ratio']):,.0f}×（形状 2），T ≥ 4 为「非零 vs 恒 0」。")
w(f"- **「= 0」是精确的，不是近似为零**：仅在 T ≥ T_min = {sc['T_min_0.404']}（q\\* = 0.404、γ = 0.15）成立且与先验无关；T = 3 时精确值为 {sci(rows(shape='1', dq='0.15', T='3')[0]['exact_closed'])} / {sci(rows(shape='2', dq='0.15', T='3')[0]['exact_closed'])}（小正数）。但该「= 0」是 q\\* ≤ 0.478 与 γ 确定性的**刀锋性质**：q\\* = 0.50 / 0.55 时四代精确值为 {sci([r for r in grid if r['shape']=='2' and r['dq']=='0.15' and r['gamma']=='0.15' and r['qs']=='0.5' and r['T']=='4'][0]['exact_closed'])} / {sci([r for r in grid if r['shape']=='2' and r['dq']=='0.15' and r['gamma']=='0.15' and r['qs']=='0.55' and r['T']=='4'][0]['exact_closed'])}（形状 2）；γ 逐样本逐代 ~ U(0.10, 0.20) 时四代精确值为 {float([r for r in gn if r['shape']=='2' and r['T']=='4'][0]['p_noise']):.1e}（20/10⁷，形状 2）。")
w(f"- **不一致（§4）**：表 1 四代带「≈ 0.5–3%」复算为 **{min(band)*100:.2f}–{max(band)*100:.2f}%**（上端超 0.15 pp、下端低 0.08 pp；「≈」读法下属舍入级，严格带判据上端超出 ±0.1 pp 容差——判「部分成立」的唯一原因）；四代风险数字在 `estimation_chain.py` 中**不可复算**（脚本第 5 步只打印 q₀ = 0.60 的示意轨迹，无逐代重拟合风险计算），与卷一 L345–346「以下每个数字都可在 estimation_chain.py 中复算」不符。")
w("")
w("## 1. 实验假设")
w("")
w("| # | 假设 | 取法 | 既定 / 自加 |")
w("|---|---|---|---|")
w("| A1 | 棘轮映射 f(q) = q + γ(1−q)，γ = 0.15/代 ⇒ q_T = 1 − (1−q₀)·0.85^T | 卷一 L357「μ(t+1) = μ(t) + 0.15(1−μ(t))」；estimation_chain.py L105、`RATCHET_GAMMA = 0.15` | 论文既定 |")
w("| A2 | q\\* = 0.404（δ = 0.99，主口径）；q\\* = 0.444（δ = 0.9，先验标定用） | 卷一 L351–352；`qstar()` = ℓ/(a+ℓ−(1−δ)b)，(a,b,ℓ) = (3,5,2) | 论文既定 |")
w("| A3 | q₀ 的先验族：Beta，两形状标定 P(q < 0.444) = 0.30，先验均值 0.545 / 0.575 | 卷一 L349–350；`calibrate_beta()`（brentq 求 α） | 论文既定 |")
w("| A4 | 第三步移位：均值 +Δq、集中参数 c = α+β 不变；Δq = 0.15（表 1 带 0.10–0.20） | 卷一 L352–354；`beta_risk()` 的 a₂ = μ₂c | 论文既定 |")
w("| A5 | **近似口径**：第 T 代分布 = Beta(μ_T·c, (1−μ_T)·c)，μ_T = 1 − (1−μ₀)·0.85^T | 卷一 L361–363「每一代…以更新后的均值重新参数化、集中参数保持不变」 | 论文既定 |")
w("| A6 | **精确口径**：映射逐点作用于每个 q₀，P(q_T < q\\*) = F₀(x_T)，x_T = 1 − (1−q\\*)/0.85^T；x_T ≤ 0 时恒 0 | 卷一 L363–365 | 论文既定 |")
w("| S1 | 精确口径的 q₀ 取 A4 移位后的 Beta（论文 (b) 用法「起点是第三步移位后的先验均值」推得；论文未明写 q₀ 的分布） | 只影响 T < T_min 的精确值；T ≥ T_min 的「= 0」与先验无关 | **自加（实验假设）** |")
w("| S2 | 数值路径：闭式 Beta CDF 为主；数值积分 `quad`（分段 50 段）与大样本 MC（N = 10⁷/格，对 q₀ 逐代**迭代**施加映射，不用闭式）为独立校验 | 三路互证 | **自加** |")
w("| S3 | 敏感性网格：γ ∈ {0.05, 0.10, 0.15, 0.20, 0.30}，q\\* ∈ {0.35, 0.404, 0.444, 0.50, 0.55}，c ∈ {2, 3.70, 6.66, 10, 20}（均值固定为论文移位后均值），Δq ∈ {0.10, 0.15, 0.20}，T ≤ 8 | 论文只给 γ = 0.15、q\\* ∈ {0.404, 0.444}；其余为本实验扫描范围 | **自加** |")
w("| S4 | γ 噪声变体：γ_t ~ U(0.10, 0.20) 逐样本逐代 iid（检验「= 0」对确定性的依赖） | 论文无此设定 | **自加** |")
w("| S5 | 判据容差：论文点值 ±0.1 pp；表 1 带 ±0.1 pp；T_min ≔ min{T : 0.85^T ≤ 1−q\\*} | 为 MC/显示舍入自定 | **自加** |")
w("")
w("**术语澄清**：任务简报写「集中参数 0.85」；论文的「集中参数」指 Beta 的 α+β（6.66 / 3.70），0.85 = 1−γ 是棘轮保留率。本实验对两者均做敏感性（S3 的 c 与 γ）。")
w("")
w("## 2. 方法与判据")
w("")
w("- **两口径同均值**：μ_T = 1 − (1−μ₀)(1−γ)^T（近似口径的 Beta 均值；精确口径 E[q_T] 相同）。差别只在分布形状：精确口径是 q₀ 的线性压缩（SD_T = 0.85^T·SD₀，几何收缩，支撑集 [1−0.85^T, 1]），近似口径保持 Beta 族、SD_T = √(μ_T(1−μ_T)/(c+1))（慢收缩）。")
w("- **精确值三路计算**：(a) 闭式 F₀(x_T)（`scipy.stats.beta.cdf`）；(b) 数值积分 ∫₀^{x_T} pdf（`quad`）；(c) MC：q₀ ~ Beta(α₀,β₀) 抽 N = 10⁷，逐代 q ← q + γ(1−q) 迭代 T 次，计数 q_T < q\\*；随机流 `default_rng([20261223, 形状, Δq×100, T])`。")
w("- **判据（运行前写定）**：")
w("  - C1 精确 pushforward 四代恒为 0：全部 6 格（2 形状 × Δq∈{0.10,0.15,0.20}）x₄ < 0 **且**闭式值 = 0 **且** MC 计数 = 0/N。")
w(f"  - C2 近似复现论文数字（容差 ±0.1 pp）：首代 {pct(P['PAPER_FIRST_GEN']['1'])} / {pct(P['PAPER_FIRST_GEN']['2'])}；第四代 {pct(P['PAPER_FOURTH_GEN']['1'],1)} / {pct(P['PAPER_FOURTH_GEN']['2'],1)}；表 1 四代带 [{pct(P['PAPER_TABLE1_FOURTH_BAND'][0],1)}, {pct(P['PAPER_TABLE1_FOURTH_BAND'][1],0)}] 覆盖 Δq∈{{0.10,0.20}}×两形状的 4 格。")
w("  - C3 近似方向保守：approx ≥ exact 于全部逐代格与全部敏感性网格格（容差 1e-12）。任一反例 ⇒ 判「不成立」。")
w("  - C4 误差量级（描述性）：表 1 口径与敏感性网格的 max_T(近似−精确)（pp）及其位置。")
w("  - 判决映射：C1 ∧ C2 ∧ C3 ⇒ 成立；C1 ∧ C3 ∧ ¬C2 ⇒ 部分成立；¬C1 ∨ ¬C3 ⇒ 不成立。")
w("")
w("## 3. 结果")
w("")
w("### 3.1 自检：论文既定数字复现（全文精度）")
w("")
w("| 项 | 论文（L349–368） | 本实验 | 偏差 |")
w("|---|---|---|---|")
w(f"| q\\*（δ=0.9 / δ=0.99） | 0.444 / 0.404 | {sc['qstar_0.9']:.4f} / {sc['qstar_0.99']:.4f} | 显示舍入 |")
w(f"| 形状 1 先验 | Beta(3.63, 3.03)，均值 0.545 | Beta({sc['shape1']['prior'][0]:.3f}, {sc['shape1']['prior'][1]:.3f})，P(q<0.444) = {sc['shape1']['prior_cdf_at_0.444']:.4f} | 显示舍入 |")
w(f"| 形状 2 先验 | Beta(2.13, 1.57)，均值 0.576 | Beta({sc['shape2']['prior'][0]:.3f}, {sc['shape2']['prior'][1]:.3f})，均值 {sc['shape2']['prior'][0]/sum(sc['shape2']['prior']):.4f} | 0.001（§4 D4） |")
w(f"| 移位后形状 1（Δq=0.15） | Beta(4.63, 2.03)，均值 0.695，集中参数 6.66 | Beta({sc['shape1']['shifted'][0]:.3f}, {sc['shape1']['shifted'][1]:.3f})，均值 {sc['shape1']['mean_shifted']:.3f}，c = {sc['shape1']['conc']:.3f} | 显示舍入 |")
w(f"| 移位后形状 2 | Beta(2.685, 1.015)，均值 0.726，集中参数 3.70 | Beta({sc['shape2']['shifted'][0]:.3f}, {sc['shape2']['shifted'][1]:.3f})，均值 {sc['shape2']['mean_shifted']:.3f}，c = {sc['shape2']['conc']:.3f} | 0.001（D4） |")
w(f"| 首代风险 P(q<0.404) | 0.058 / 0.090 | {pct(sc['shape1']['first_gen_risk_0.404'])} / {pct(sc['shape2']['first_gen_risk_0.404'])} | ✓ |")
w(f"| 均值轨迹 T=0..4 | 0.695→0.741→0.780→0.813→0.841；0.726→0.766→0.801→0.831→0.857 | {' → '.join(f'{x:.3f}' for x in sc['shape1']['traj_T0_4'])}；{' → '.join(f'{x:.3f}' for x in sc['shape2']['traj_T0_4'])} | ≤ {sc['shape1']['traj_max_abs_dev']:.4f} / ≤ {sc['shape2']['traj_max_abs_dev']:.3f} |")
w(f"| 四代支撑集 [1−0.85⁴, 1] | ≈ [0.478, 1] | [{sc['support_T4']:.5f}, 1]；三代下沿 {sc['support_T3']:.5f} < 0.404 | ✓；T_min = {sc['T_min_0.404']}（q\\*=0.444 时亦为 {sc['T_min_0.444']}） |")
w(f"| 三路互证 | — | quad 对闭式 max|Δ| = {sc['quad_vs_closed_max_abs']:.1e}；MC 对闭式（18 个有命中格）max|z| = {sc['mc_vs_closed_max_abs_z']:.2f} | ✓ |")
w("")
w("### 3.2 逐代对照表（论文中心参数：γ = 0.15，q\\* = 0.404，Δq = 0.15）")
w("")
w("| 形状 | T | μ_T | x_T | 近似 P(q_T<q\\*) | 精确（闭式） | 精确（MC 命中/N） | 0 命中时 95% 上界 | 差（pp） | 近似/精确 | 近似 SD | 精确 SD |")
w("|---|---|---|---|---|---|---|---|---|---|---|---|")
for s in ("1", "2"):
    for r in rows(shape=s, dq="0.15"):
        T = int(r["T"])
        mc = "—" if r["mc_count"] == "" else f"{int(r['mc_count']):,}/{int(r['mc_n']):,}"
        ub = "—" if r["mc_upper95_cp"] == "" else f"{float(r['mc_upper95_cp']):.1e}"
        w(f"| {s} | {T} | {float(r['mu_T']):.4f} | {float(r['x_T']):+.4f} | {pct(r['approx'])} | {sci(r['exact_closed'])} | {mc} | {ub} | {float(r['delta_pp']):.3f} | {'—' if r['ratio']=='' else f'{float(r['ratio']):,.2f}'} | {float(r['approx_sd']):.4f} | {float(r['exact_sd']):.4f} |")
w("")
r10, r14 = rows(shape="1", dq="0.15", T="0")[0], rows(shape="1", dq="0.15", T="4")[0]
r13, r23 = rows(shape="1", dq="0.15", T="3")[0], rows(shape="2", dq="0.15", T="3")[0]
z13 = [c for c in sc["mc_vs_closed"] if c["shape"] == 1 and c["dq"] == 0.15 and c["T"] == 3][0]["z"]
z23 = [c for c in sc["mc_vs_closed"] if c["shape"] == 2 and c["dq"] == 0.15 and c["T"] == 3][0]["z"]
w(f"- 机制（SD 列）：两口径均值相同；精确 SD 按 0.85^T 几何收缩（形状 1：{float(r10['exact_sd']):.3f} → {float(r14['exact_sd']):.3f}），近似 SD 仅从 {float(r10['approx_sd']):.3f} 慢降到 {float(r14['approx_sd']):.3f}——近似的下尾因此更肥，尾部概率在 T ≥ 3 处高出 2–4 个数量级。")
w(f"- 「= 0」的数值下界：T = 4 处闭式值恒为 0（x₄ = {c1['max_x_T']:+.4f}），MC 0/10⁷ 给出 P < {c1['mc_upper95_cp']:.1e}（95%）；T = 3 处为小正数（形状 1 {sci(r13['exact_closed'])}，形状 2 {sci(r23['exact_closed'])}），MC 命中 {int(r13['mc_count'])} / {int(r23['mc_count'])} 次，与闭式一致（z = {z13:.2f} / {z23:.2f}）。")
w("")
w("### 3.3 表 1 四代区间（Δq 0.10–0.20 × 两形状，T = 4）")
w("")
w("| 形状 | Δq | μ₄ | 近似 | 精确 | 差（pp） | 在「≈0.5–3%」内（±0.1 pp） |")
w("|---|---|---|---|---|---|---|")
for s in ("1", "2"):
    for dq in ("0.1", "0.15", "0.2"):
        r = [r for r in per_gen if r["shape"] == s and r["dq"] == dq and r["T"] == "4"][0]
        v = float(r["approx"])
        lo_b, hi_b = P["PAPER_TABLE1_FOURTH_BAND"]
        if v > hi_b:
            tag = f"✗（超上沿 {(v-hi_b)*100:.2f} pp）"
        elif v < lo_b:
            tag = f"✗（低于下沿 {(lo_b-v)*100:.2f} pp）"
        else:
            tag = "✓"
        w(f"| {s} | {float(dq):.2f} | {float(r['mu_T']):.4f} | {pct(v)} | 0（恒等） | {v*100:.3f} | {tag} |")
w("")
w(f"- 四格复算 {min(band)*100:.2f}%–{max(band)*100:.2f}%；论文带「≈ 0.5–3%」。**反例**：形状 2、Δq = 0.10 处 {pct([float(r['approx']) for r in per_gen if r['shape']=='2' and r['dq']=='0.1' and r['T']=='4'][0])} 超上沿 {(max(band)-hi_b)*100:.2f} pp（下沿 {min(band)*100:.2f}% 比论文 0.5% 低 {(lo_b-min(band))*100:.2f} pp，在 ±0.1 pp 容差内）。四代处的绝对误差 = 近似值本身（{min(band)*100:.2f}–{max(band)*100:.2f} pp）。")
w("")
w("### 3.4 参数敏感性主表（单轴扫描；max_T 取 T ≤ 8）")
w("")
w("| 形状 | 参数 | 值 | max_T 差（pp） | 峰值代数 T | T_min（精确归零） | 近似@T=4 | 精确@T=4 |")
w("|---|---|---|---|---|---|---|---|")
pname = {"gamma": "棘轮率 γ", "qs": "阈值 q\\*", "dq": "移位 Δq", "conc": "Beta 集中参数 c"}
for r in summ:
    w(f"| {r['shape']} | {pname[r['param']]} | {float(r['value']):g} | {float(r['max_gap_pp']):.2f} | {r['T_at_max']} | {r['T_min']} | {pct(r['approx_T4'])} | {sci(r['exact_T4'])} |")
w("")
gmax = c4["sensitivity_grid_max_abs_gap_pp"]
w("- 读法（在本实验设定下）：")
w("  - **Beta 集中参数 c 是最强杠杆**：c 从 6.66 降到 2（尾部变肥），max_T 差由 1.78 升到 7.59 pp（形状 1）；c 升到 20 则降到 0.09 pp。c 越小，固定集中参数近似对下尾的扭曲越大。")
w("  - **阈值 q\\***：q\\* 越高，T_min 越晚、精确值保持正数越久、差越大（形状 2：2.60 → 6.06 pp，q\\* 0.35 → 0.55）。q\\* ≤ 0.478 时 T = 4 处精确恒为 0；q\\* = 0.50 / 0.55 时 T = 4 精确值为 2.1e-4 / 5.1e-3（形状 2），「= 0」不再成立。")
w("  - **代数 T**：绝对差在 T ≈ 1–3 达峰（论文参数下 T = 2），T ≥ T_min 后差 = 近似值本身并缓慢衰减（形状 2：T=8 仍 0.73 pp）；相对差随 T 单调发散。")
w("  - **移位 Δq**：越小差越大（形状 2：4.58 → 2.39 pp，Δq 0.10 → 0.20），因均值更低、尾部更肥。")
w("  - **棘轮率 γ**：对 max_T 差的大小影响弱（形状 1：1.67–1.89 pp；形状 2：3.32–3.48 pp），但决定 T_min（11 → 2）与峰值出现的代数（T = 5–7 → 1）。")
w(f"  - 敏感性网格（{len(grid)} 格，闭式）全局最大差 {gmax['value']:.2f} pp：形状 {gmax['shape']}、Δq {gmax['dq']}、γ {gmax['gamma']}、q\\* {gmax['qs']}、T {gmax['T']}；网格中 {sum(1 for r in grid if float(r['exact_closed'])==0)} 格精确值为 0，其余 594 格近似均 ≥ 精确（C3 ✓）。")
w("")
w("### 3.5 自加变体：γ 逐样本逐代噪声（S4；Δq = 0.15，q\\* = 0.404，MC N = 10⁷）")
w("")
w("| 形状 | T | 精确（γ 确定闭式） | 精确（γ_t ~ U(0.10,0.20)） | 命中 | MC SE | 近似（确定 γ） |")
w("|---|---|---|---|---|---|---|")
for r in gn:
    w(f"| {r['shape']} | {r['T']} | {sci(r['exact_det'])} | {float(r['p_noise']):.2e} | {int(r['count']):,} | {float(r['mc_se']):.1e} | {pct(r['approx_det'])} |")
w("")
g13 = [r for r in gn if r["shape"] == "1" and r["T"] == "3"][0]
g23 = [r for r in gn if r["shape"] == "2" and r["T"] == "3"][0]
w(f"- 「= 0」依赖 γ 的确定性：只要每条谱系的 γ 有 ±0.05 的代际噪声，四代精确值即为小正数（形状 2：{float([r for r in gn if r['shape']=='2' and r['T']=='4'][0]['p_noise']):.1e}，20/10⁷；形状 1：< 3.0e-7），三代处尾部比确定版肥 {float(g13['p_noise'])/float(g13['exact_det']):.0f}×（形状 1）/ {float(g23['p_noise'])/float(g23['exact_det']):.0f}×（形状 2）。该变体是实验假设，非论文设定；结论只用于说明「= 0」是刀锋性质。")
w("")
w("### 3.6 反例与边界汇总")
w("")
w("1. 表 1 四代带上沿：形状 2、Δq = 0.10、T = 4 复算 3.15%（论文 ≈ 3%），严格带判据反例（§4 D1）。")
w("2. 「= 0」的适用域：q\\* ≤ 1−0.85⁴ = 0.478 且 γ 确定且 T ≥ 4；q\\* ≥ 0.50 或 γ 有噪声时为小正数（§3.4–3.5）。论文句写的是 q\\* = 0.404 下的结论，未越界。")
w("3. 近似口径的方向：无反例——全部 1254 格近似 ≥ 精确（C3 ✓）。")
w("")
w("## 4. 文档-工件不一致登记")
w("")
w(f"- **D1 表 1 四代带**：卷一 L368「表 1 的四代区间（≈ 0.5–3%）正是同一计算在 Δq = 0.1 与 0.2、两形状上的结果」——按该口径复算为 {min(band)*100:.2f}%–{max(band)*100:.2f}%（形状 1/Δq 0.2 = 0.42%，形状 2/Δq 0.1 = 3.15%）。上端超 0.15 pp、下端低 0.08 pp；若「≈」按一位有效数字读则属舍入级；按 ±0.1 pp 带判据为反例。L21、L597–598 同句「四代后约 0.5–3%」同受影响。")
w("- **D2 四代风险数字不可在 estimation_chain.py 复算**：卷一 L345–346「以下每个数字都可在 estimation_chain.py 中复算」，但脚本第 5 步（L101–110）只打印从 `RATCHET_Q0 = 0.60` 出发的示意轨迹（论文用法 (a)），**没有**「以更新后均值重参数化、集中参数不变」的逐代风险计算（用法 (b)），故 L367–369 的 0.7% / 2.3% 与表 1 四代带在该脚本中不可复算；脚本自检行「棘轮四代 0.60→0.79 ✓」核对的也只是 (a)。本实验 `script.py` 补齐该步（`approx_risk`），不改原文件。")
w("- **D3 盘点行号漂移**：inventory X14 引「L362–367…将给出 P(q<q)=0」；勘误 D-109（12-23）后现行文本为 L362–365、引句已是「P(q < q\\*) = 0」。本报告按现文本登记：近似句 L362–363、支撑集与「= 0」句 L363–365、三项假设句 L365–367。无内容不一致，仅行号与星号。")
w(f"- **D4 先验均值 0.575 vs 0.576**：estimation_chain.py `SHAPES = (0.545, 0.575)`；卷一 L350 显示形状 2 均值 0.576（Beta(2.13, 1.57) 精确均值 0.5757）。移位后起点因此为 0.725（脚本口径）而非论文轨迹的 0.726，均值轨迹最大偏差 {sc['shape2']['traj_max_abs_dev']:.3f}；对风险数字的影响在第三位小数以下（2.26% 对论文 2.3%）。舍入级，登记备查。")
w("- **D5 任务简报术语**：简报写「集中参数 0.85」；论文「集中参数」= Beta α+β（6.66 / 3.70），0.85 = 1−γ 为棘轮保留率。非论文不一致；本实验对两者均扫描（§3.4）。")
w("- **D6 「近似 vs 精确」的差本身**：论文只说近似「不是」精确 pushforward，未给差值；本实验给出：论文中心参数下绝对差 ≤ 0.70 / 2.26 pp（四代）、相对差在 T ≥ 3 发散。论文方向陈述（近似保守）成立。")
w("")
w("## 5. 变异自证")
w("")
w("对落盘的 `per_gen.csv` / `sensitivity_grid.csv` 做**单点篡改**（内存副本，不改真实文件），以 `evaluate()` 黑盒重跑判据，核对篡改前写定的应翻转标志；M0 为不篡改对照。")
w("")
w("| 例 | 植入的违反 | 应翻转的标志 | 真实值 → 篡改后值 | 抓到 | 判决翻转 |")
w("|---|---|---|---|---|---|")
desc = {
    "M0": "对照：不篡改（判读须与真实逐项一致）",
    "M1": "C1：形状 2/Δq 0.15 的 T=4 精确值植入为 0.01",
    "M2": "C2：形状 2/Δq 0.15 的 T=4 近似值植入为 0.5%（偏离论文 2.3%）",
    "M3": "C3：形状 1/Δq 0.15 的 T=2 近似值植入为 1e-6（低于精确 1.58e-3）",
    "M4": "C1：形状 1/Δq 0.10 的 T=4 MC 计数植入为 1",
    "M5": "C3：网格格 γ=0.05、q\\*=0.55、T=1 近似值植入为精确值的一半",
    "M6": "反向：表 1 四代带两端「修至合规」（形状 2/Δq 0.1 → 2.9%，形状 1/Δq 0.2 → 0.5%）",
}
for k in ("M0", "M1", "M2", "M3", "M4", "M5", "M6"):
    m = M[k]
    flip = "—" if m["expected_flag"] is None else f"{m['real_flag_value']} → {m['mutated_flag_value']}"
    w(f"| {k} | {desc[k]} | {m['expected_flag'] or 'same_as_real'} | {flip} | {'✓' if m['caught'] else '✗'} | {'（对照）一致' if k=='M0' else ('✓ → ' + m['verdict_mutated'].split('（')[0] if m['verdict_flipped'] else '判决层平凡（真实已处于该状态）；子判据层翻转 ✓')} |")
w("")
nflip = sum(1 for k in M if M[k]["verdict_flipped"])
w(f"- **7/7 例被抓**（含对照 M0）；{nflip} 例使判决翻转（M1/M3/M4/M5 → 不成立，M6 → 成立），证明判据对 C1/C2/C3 双向有检出面、不是恒真/恒假。M2 在判决层平凡（真实运行的 C2 已因 D1 处于失败态），但其子判据 `fourth_gen_shape2` 由 True 翻为 False，子判据层非平凡。")
w("- 首版判读的两处缺陷已修并留痕：首版 C1 只查 x_T 与 MC 计数、不查闭式值（M1 抓不到）；首版 M5 把近似植入 0 于精确值亦为 0 的格（非违反）。现行 C1 同时要求 x₄ < 0 ∧ 闭式 = 0 ∧ MC = 0；M5 改植于精确值 > 0 的格。")
w("")
w("## 6. 运行时长与资源")
w("")
w(f"- `script.py` 计算时长 {S['runtime_s']:.1f} s（单进程 numpy；首次运行 26.7 s，同种子两次运行的逐格数字逐行相同——`run.prev.log` 对 `run.log` 的 headline 行 `diff` 为空）。峰值内存 < 0.5 GB（10⁷ float64 ≈ 80 MB/数组）。")
w(f"- 解释器 `~/venv/bin/python`：{S['python'].split('|')[0].strip()}；numpy {S['numpy']}；scipy {S['scipy']}；无 GPU；未用进程池。")
w(f"- 结果行数：per_gen.csv {S['n_rows']['per_gen']}；sensitivity_grid.csv {S['n_rows']['grid']}；concentration_scan.csv {S['n_rows']['conc']}；gamma_noise.csv {S['n_rows']['gamma_noise']}；sensitivity_summary.csv {S['n_rows']['summ']}。")
w("- 运行史：运行 1（10:24，26.7 s）→ 修 C1/M1/M5 判读缺陷 → 运行 2（10:27，77.0 s，本报告数字来源）；两次均正常退出（EXIT 0），无中断。")
w("")
w("## 7. 产物清单与完整性")
w("")
for f in sorted(os.listdir(HERE)):
    if f in ("report.md", "make_report.stdout"):
        continue
    p = os.path.join(HERE, f)
    if os.path.isfile(p):
        w(f"- `{f}`：sha256 `{sha(p)}`")
w(f"- 论文真源 `1-第一卷-代际基础.md`：sha256 `{S['paper_sha']}`（只读，未改）；`estimation_chain.py`：运行前后 `{S['ec_sha_before']}` 相同（只 import，未改）。")
w("")
w("## 8. 读法约束")
w("")
w("- 全部结论**只在本实验设定下**成立：确定性棘轮映射 q ← q + 0.15(1−q)、q₀ 取论文第三步移位后的两形状 Beta、q\\* ∈ {0.35, …, 0.55}、T ≤ 8、MC N = 10⁷。")
w("- 本实验是对卷一 §4 一句方法论自述的量化，不是测量；不改论文、不改 `estimation_chain.py`；D1/D2 是否触发版本改动由 owner 拍板。")
w("- 「= 0」是确定性映射的解析性质，不构成对真实系统的任何概率陈述；γ 噪声变体（S4）只说明其刀锋性，不是论文设定。")
w("")

with open(os.path.join(HERE, "report.md"), "w") as f:
    f.write("\n".join(L) + "\n")
print("report.md written:", len(L), "lines")
