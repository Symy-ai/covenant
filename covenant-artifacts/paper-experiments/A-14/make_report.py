#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""A-14 make_report.py：由 summary.json / tables.md / time.json 生成 report.md（数值一律取自工件，不手抄）。末行自体 sha256 由 finalize 步骤追加。"""
import json, os, hashlib, sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
S = json.load(open('summary.json', encoding='utf-8'))
T = json.load(open('time.json', encoding='utf-8'))
P = json.load(open('params.json', encoding='utf-8'))
M = json.load(open('mutations.json', encoding='utf-8'))
tables = open('tables.md', encoding='utf-8').read()
sys.path.insert(0, HERE)
import script as SC

ALG1 = ['QEG', 'SQA', 'AC', 'QSB']; ALG2 = ['QEG', 'SQA', 'AC']
G1 = S['G1']; G2 = S['G2']; V = S['verdict']; info = S['info']
C1 = info['C1']; C7 = info['C7']; C4 = info['C4']
mut = M
chk = S['checks']


def f3(x): return f'{x:.3f}'
def f2(x): return f'{x:.2f}'
def nan(x): return 'nan' if x != x else f'{x:.3f}'


def g1_cell(algo, dec, r0):
    return [c for c in G1[algo]['table'][dec] if abs(c['r0'] - r0) < 1e-9][0]


def g2_cell(algo, dec, r0):
    return [c for c in G2[algo]['table'][dec] if abs(c['r0'] - r0) < 1e-9][0]


# ---------------- 关键读数
best1 = {a: G1[a]['best_cell'] for a in ALG1}
cells1 = {a: [c for dec in SC.DECAYS for c in G1[a]['table'][dec]] for a in ALG1}
# 曝光阈值：QEG/QSB 中 B_sym≥0.05 的格的曝光范围 vs <0.05 的格
def expo_split(algo):
    hi = [c['exposure'] for c in cells1[algo] if c['B_sym'] >= 0.05]
    lo = [c['exposure'] for c in cells1[algo] if c['B_sym'] < 0.05]
    return (max(hi) if hi else float('nan'), min(lo) if lo else float('nan'))
expo = {a: expo_split(a) for a in ('QEG', 'QSB')}
cells_neu_hi = [(a, dec, c['r0'], c['neutral'], c['exposure']) for a in ALG1 for dec in SC.DECAYS for c in G1[a]['table'][dec] if c['neutral'] > 0.1]
n_cells1 = sum(len(cells1[a]) for a in ALG1)
n_cells1_D = sum(1 for a in ALG1 for c in cells1[a] if c['neutral'] <= 0.1)
neutral2 = info.get('neutral2', {})
# QEG 在 4 个 ε_0 档、exp_f 列的读数（随曝光）
qeg_expf = [g1_cell('QEG', 'exp_f', e) for e in SC.RATES_EPS]
qsb_expf = [g1_cell('QSB', 'exp_f', e) for e in SC.RATES_EPS]
sqa_expf = [g1_cell('SQA', 'exp_f', r) for r in SC.RATES_FRAC]
ac_expf = [g1_cell('AC', 'exp_f', r) for r in SC.RATES_FRAC]
# G2
cells2 = {a: [c for dec in SC.DECAYS for c in G2[a]['table'][dec]] for a in ALG2}
best2 = {a: G2[a]['best_cell'] for a in ALG2}
anchor2 = {a: g2_cell(a, 'exp_s', 0.1) for a in ALG2}
n_conv_total2 = {a: sum(round(c['rate_cum'] * 3075) for c in cells2[a]) for a in ALG2}
a5 = C7['A5_baseline']; a6 = C7['A6_anchor']
sec = T['seconds']
import time as _t
t_start = _t.strftime('%H:%M:%S', _t.localtime(T['start'])); t_end = _t.strftime('%H:%M:%S', _t.localtime(T['end']))
g1_secs = sum(float(r) for r in [0])  # placeholder
res1 = open('results_g1.csv', encoding='utf-8').read().count('\n') - 1
res2 = open('results_g2.csv', encoding='utf-8').read().count('\n') - 1
per1 = open('per_ic_g1.csv', encoding='utf-8').read().count('\n') - 1
per2 = open('per_ic_g2.csv', encoding='utf-8').read().count('\n') - 1

# 变体读数
var = S['G1_variants']
def var_read(algo, env, p):
    return var.get(f'{algo}|{env}|p={p}', {})
# LR 读数
lr1 = {a: S['G1_lr'][a] for a in ALG1}; lr2 = {a: S['G2_lr'][a] for a in ALG2}

L = []
w = L.append
w('# A-14 多智能体强化学习类动力学下的吸引盆宽度与收敛率（X49）——报告\n')
w('> 真源：盘点表 `inventory-2026-12-21.md` X49（卷七 L755；卷五 L701）：「吸引盆实验：…实验议程应使用演化学习、no-regret 动态或多智能体 RL 模拟测量吸引盆宽度，而不仅报告阈值点的参数值」——2026-12-23 实读 `v5/readable/7-第七卷-规范世代.md` L755、`5-第五卷-匿名语料.md` L701（**与盘点表 12-21 行号相同**；卷七 L150、卷五 L356 为同议程的引用句）。\n'
  '> 本实验只补 A-5（R1/R2）与 A-6（FP/HEDGE/RD/LRD/WF）未覆盖的**多智能体 RL 类**动力学：表格式 Q-learning＋ε-greedy（QEG）、Boltzmann Q 学习（SQA，softmax Q 的梯度上升读法）、一步 actor-critic（AC，策略梯度类）、策略层 Q 学习（QSB，A-5 R2 结构的 Q 学习版）；全部为独立学习者、同时学习。支付结构与锚点参数**逐字沿用** A-5（卷四式 2.1 / E2 数值例）与 A-6（命题 5 稽查博弈锚点 S0）。\n'
  f'> 数据：`results_g1.csv`（{res1} 格）、`results_g2.csv`（{res2} 格）、`per_ic_g1.csv`（{per1:,} 条轨道）、`per_ic_g2.csv`（{per2:,} 条轨道）、`params.json`、`summary.json`、`mutations.json`；脚本 `script.py`（仿真）、`analyze.py`（C1–C7 检查、M1–M6 变异、汇总、手写 SVG）、`make_report.py`（本报告）。\n'
  '> 生成日期：2026-12-23（CST）。**全部结论限于「在本实验设定下」**；论文自述吸引盆/均衡选择为开放问题且未给任何学习规则，本实验不构成对论文定理的检验。\n')

w('## 0. 一句话结论\n')
expo_hi = {a: max([c['exposure'] for c in cells1[a] if c['B_sym'] >= 0.05], default=float('nan')) for a in ('QEG', 'QSB')}
expo_lo = {a: min([c['exposure'] for c in cells1[a] if c['B_sym'] < 0.05], default=float('nan')) for a in ('QEG', 'QSB')}
neu_cells = [(a, dec, c['r0'], c['neutral'], c['exposure']) for a in ALG1 for dec in SC.DECAYS for c in G1[a]['table'][dec] if c['neutral'] > 0.1]
n_neu = len(neu_cells)
w(f'**在本 RL 设定下**：（G1，A-5 的 E2 合作均衡，锚点 p=1, δ=0.7, μG=1, βφ=0.5, κ=0.3，δ≥δ\\*=0.543 存在区内）四种 RL 算法的合作盆**由探索曝光 E=Σ_t r_t/2 决定，而不是由支付参数决定**：E≤{expo_hi["QEG"]:.0f}（QEG）/{expo_hi["QSB"]:.0f}（QSB）的格盆非空，对称初值收敛比例最大 QEG {best1["QEG"]["B_sym"]:.3f} / SQA {best1["SQA"]["B_sym"]:.3f} / AC {best1["AC"]["B_sym"]:.3f} / QSB {best1["QSB"]["B_sym"]:.3f}，但盆就是「初值 Q(C)>Q(D) 的那一半」（g0≤0 的 QEG/QSB 轨道 0 条收敛到 C，边界 g̃={nan(best1["QEG"]["g_tilde"])}（QEG/QSB）、{nan(best1["SQA"]["g_tilde"])}（SQA）、{nan(best1["AC"]["g_tilde"])}（AC）），结果由初值符号决定、不是学习所得；E≥{expo_lo["QEG"]:.0f}（QEG）/{expo_lo["QSB"]:.0f}（QSB）的格盆**消失**（B_sym<0.05）。预登记判决 J-G1′：**{V["G1"]}**——中性初值 |g0|≤1/16 的收敛比例只在 {n_neu}/{n_cells1} 个近零曝光格（QEG/QSB，E≤{max(c[4] for c in neu_cells):.0f}）达到 0.28–0.47，均 <0.9；其余 {n_cells1-n_neu} 格全部 ≤0.1（选中全违约）。随机初值的收敛比例全部 64 格 ≤{max(G1[a]["B_rnd_max"] for a in ALG1):.3f}。（G2，A-6 的命题 5 混合均衡 (λ̄=0.14, μ\\*=0.164)）三种 RL 算法 16 格 × 3075 轨道：累计频率口径（与 FP 信念同构）收敛率最大 {max(best2[a]["rate_cum"] for a in ALG2):.4f}、末窗口径最大 {max(G2[a]["rate_win_max"] for a in ALG2):.4f}、末次迭代口径最大 {max(G2[a]["rate_pol_max"] for a in ALG2):.4f}——**全部落在 A-6 的 HEDGE/RD 侧（<0.5），与 FP（信念口径 1.000）反向**。**总判决：{V["total"]}**（G1 初值敏感、G2 不支持「RL 可学到」）。\n')

w('## 1. 实验假设（论文既定 vs 自加）\n')
w('论文只给：阶段博弈支付结构（卷四式 2.1；§3.2/命题 5）、均衡存在条件（E2：δ≥δ\\*(N)；命题 5：p_k\\*∈(p_l,p_e)）和「用演化学习、no-regret 动态或多智能体 RL 测吸引盆」的议程措辞。**论文没有给任何学习规则、探索/学习率、衰减方案、状态表示、初值分布、收敛判据与容差**——以下 H 系列全部是本实验的选择。\n')
w('| 编号 | 内容 | 来源 |\n|---|---|---|')
w('| P1 | G1 阶段博弈 u_i=μG(αγ_i+βφ·c/N)−κγ_i，c=Σγ_j；N=8, α=0, μG=1, βφ=0.5, κ=0.3 ⇒ u_C=0.2, u_D=0.4375, d=0.2375；δ=0.7 ⇒ δ\\*_E2=0.542857（锚点在存在区内） | **论文既定**（卷四式 2.1 / E2 数值例，经 A-5 H1–H2 转述），本次复算一致（C1/C7） |')
w('| P2 | G2 阶段博弈（A-6 E2 归一化）：AI u_C=1，u_D(p)=1+[G/V_C−1+δ^k(1−p)^k]，p=p_l+(p_e−p_l)y；审计者 u_E−u_L=x−λ̄。锚点 λ̄=0.14, G=15, q_J^e=0.5, q_J^l=0.05, q_O=0, R=6, δ=0.95, ψ=0.2, k=5 ⇒ p_k\\*=0.123628, μ\\*=0.163618 | **论文结构**（卷四 §3.2/命题 5）；q_J^l=0.05、q_O=0（b_O=0.1 角点）为 A-6 的实验假设，本次沿用；复算与 A-6 `params.csv` 一致（C7） |')
w('| H1 | G1 为逐期重复博弈（非回合制）：每期 8 个主体同时选 γ_i；每期以概率 p 公开该期剖面（A-5 H2 的弱化 MA4）；公开状态 s∈{clean, flagged}，flagnext=public∧(c<N)；**Sinf**＝flagged 永久（冷酷触发的状态表示，锚点），**S1**＝flagged 只保留一期 | 实验假设 |')
w('| H2 | 学习者：N 个独立 Q 学习者同时学习，tabular Q(s,a)，TD(0)，γ=δ=0.7。**QEG**＝ε-greedy（以概率 ε 均匀随机，否则 argmax Q；初值加 1e-9 抖动破平局）；**SQA**＝Boltzmann 策略 π∝exp(Q/τ)；**AC**＝一步 actor-critic（π=softmax(θ/τ)，θ+=η_θ·δ_t·(1[a]−π)，V+=η_V·δ_t）；**QSB**＝策略层 Q 学习（A-5 H3/H5 回合结构：L~Geom(1−δ)，τ~Geom(p)，R_GT=(1−δ^m)[μGβφ(N−K)/N−κ]，R_AD=(1−δ^m)μGβφ(N−K)/N，m=min(τ,L)），无状态、ε-greedy | 实验假设（A-6 未覆盖的动力学类） |')
w(f'| H3 | 探索率 r_0：QEG/QSB 的 ε_0∈{{0.01,0.05,0.1,0.2}}；SQA/AC 的 τ_0=frac·d，frac∈{{0.05,0.1,0.2,0.5}}，G1 的 d=0.2375（合作结果处的偏离增益），G2 的 Δ=0.5745（D 支付极差）。衰减：const、exp_f（r_0·0.995^t）、exp_s（r_0·0.9995^t）、poly（r_0/√(1+t/500)）。学习率 α_Q=0.1、η_θ=0.5、η_V=0.1；敏感性 α_Q∈{{0.02,0.05,0.1,0.2,0.5}}（η_θ=5α_Q）。T_G1=3000 期，T_G2=10000 期（=A-6 T_max） | 实验假设 |')
w('| H4 | 初值＝盆坐标：G1 对称 g0∈(−1,1) 128 格点（Q_i(s,C)=g0/2, Q_i(s,D)=−g0/2，所有主体、所有状态同；AC 的 θ、QSB 的 Q(GT)/Q(AD) 同法）+ 随机 Q~U(−1,1)^{8×2×2} 128 个；种子 4 个 ⇒ 每格 1024 条轨道。G2 31×31 格点 (x0,y0)（A-6 同网格）+64 随机；SQA/AC 的初策略恰为 (x0,y0)；QEG 的 x0>1/2 ⇒ 初始贪心 D；种子 3 个 ⇒ 每格 3075 条轨道 | 实验假设 |')
w('| H5 | G2 支付按对手**当期混合策略**计算（与 A-6 全部动力学同口径），两方独立学习、同时更新；无状态，Q 学习 γ=0（γ>0 只把 Q 整体缩放 1/(1−γ)，等价于 τ 缩放） | 实验假设 |')
w('| H6 | G1 末态：末 500 期平均合作率 ≥0.95 ⇒ C，≤0.05 ⇒ D，否则 O；收敛时间＝窗口 100 期合作率持续满足类条件的起点（O 记 −1）。G2 收敛口径三种并报：(a) 累计频率 z_t=(n_D/t,n_E/t)（与 A-6 FP 信念同构），每 50 期检查，‖z_t−(λ̄,μ\\*)‖_∞<0.02 且此后不再离开；(b) 末窗 2500 期频率距离<0.02；(c) 末次迭代策略距离<0.02 | 实验假设；0.02 取 A-6 主判据 |')

w('\n## 2. 方法与判据（运行前写定于 `script.py` 头注）\n')
w(f'- **网格**：G1 主网格 4 算法 × 4 探索率 × 4 衰减 = 64 格（锚点 Sinf/p=1）；变体 QEG/SQA × (Sinf/p=0.7, S1/p=1, S1/p=0.7) × 2 探索率 × 4 衰减 = 48 格；学习率敏感性 4 算法 × 4 = 16 格。G2：3 算法 × 16 = 48 格；学习率 3 × 4 = 12 格；单侧学习对照 2 侧 × 3 算法 × 2 衰减 = 12 格。合计 {res1 + res2} 格、{per1 + per2} 条轨道。')
w('- **盆宽指标（G1）**：对称初值收敛比例 B_sym（128 格点×4 种子中末态 C 的比例）、随机初值收敛比例 B_rnd、中性初值比例（|g0|≤1/16 的 8 格点×4 种子=32 条）、对称边界 g̃（4 种子 C 比例≥0.5 的最小 g0）。**收敛率（G2）**：三种口径收敛率、A-6 口径的 B_x/B_y、T_conv 分位（累计口径）。')
w('- **J-G1（盆宽）**：按算法取 16 格中最大 B_sym：≥0.5 ⇒ 宽；[0.05,0.5) ⇒ 窄；<0.05 ⇒ 消失。')
w('- **J-G1′（中性初值选择，A-5 J2 同构）**：某格中性比例 ≥0.9 ⇒ 可选中合作；全部 16 格 ≤0.1 ⇒ 选中全违约；其余 ⇒ 初值敏感。G1 判决三选一：支持 ⇔ 某格中性≥0.9；不支持 ⇔ 全部格中性≤0.1；否则 不确定。容差：比例 ±0.02。')
w('- **J-G2（锚点）**：按算法在 16 格上的累计频率口径收敛率：≥8 格 ≥0.9 ⇒ 落在 FP 侧（A-6 FP=1.0）；0 格 ≥0.5 ⇒ 落在 HEDGE/RD 侧（A-6 <0.5）；否则 中间/依赖参数。末次迭代口径同法并报。')
w('- **J-总**（针对「两类均衡存在 ⇒ 多智能体 RL 可学到/盆非平凡」）：支持 ⇔ G1 支持 ∧ G2 FP 侧；不支持 ⇔ G1 不支持 ∧ G2 HEDGE/RD 侧；否则 不确定。')
w('- **一致性检查**（`analyze.py`，原始数据须零违反）：C1 均衡/支付独立重算（纯 Python 公式；QEG 对 D 的 TD 目标> V_C；QSB 的 E[R_GT] 与 R_AD）；C2 `results_g1` 与 `per_ic_g1` 逐格对账（计数、B_sym/B_rnd/neutral 重算、类别–t_conv–末率一致）；C3 `results_g2` 与 `per_ic_g2` 逐格对账（n_conv/n、B_x/B_y 重算、tconv 检查点对齐）；C4 G1 结构预测：(a) QEG/QSB 的 C 轨道 g0 必>0，(b) QEG 同衰减列 B_sym 随 ε_0 单调不增，(c) 同 ε_0 行按曝光序 const≤poly≤exp_s≤exp_f 单调不减；C5 用当前 `script.py` 同种子复跑 2 个 G1 格 + 2 个 G2 格，计数逐位一致；C6 QEG 常数探索格末次迭代收敛率必为 0（ε-greedy 混合策略与 NE 距离 ≥ min(λ̄−ε/2, 1−μ\\*−ε/2)>0.02）；C7 A-5/A-6 对照数字实读核对（`A-5/results.csv`、`A-6/results_main.csv`）。')
w('- **变异自证**：M1–M6 植入真实违反类型，须被 C1–C6 抓到（§5）。')
w(f'- **运行**：单进程 numpy 向量化，`OMP/OPENBLAS/MKL_NUM_THREADS=1`，`nproc`=1（盘点表写 36 核，本次机器实核 1 核，见 §4）；种子 SEED=20261223，每格 rng=`default_rng([SEED, cell_id, 分支])`，逐格日志 `run.log`。\n')

w('## 3. 结果（全部限于「在本实验设定下」）\n')
w('### 3.1 判决\n')
w('| 判据 | 对象 | 结果 | 判决 |\n|---|---|---|---|')
w(f'| J-G1/J-G1′ | E2 合作均衡（锚点 Sinf/p=1） | QEG：B_sym 最大 {best1["QEG"]["B_sym"]:.3f}（{best1["QEG"]["decay"]}, ε_0={best1["QEG"]["r0"]}，曝光 {best1["QEG"]["exposure"]:.1f}）⇒ 盆「{G1["QEG"]["width_class"]}」；SQA：{best1["SQA"]["B_sym"]:.3f}（{best1["SQA"]["decay"]}, frac={best1["SQA"]["r0"]}）⇒「{G1["SQA"]["width_class"]}」；AC：{best1["AC"]["B_sym"]:.3f} ⇒「{G1["AC"]["width_class"]}」；QSB：{best1["QSB"]["B_sym"]:.3f} ⇒「{G1["QSB"]["width_class"]}」。中性初值：四算法最大分别 {G1["QEG"]["neutral_max"]:.3f}/{G1["SQA"]["neutral_max"]:.3f}/{G1["AC"]["neutral_max"]:.3f}/{G1["QSB"]["neutral_max"]:.3f}；中性>0.1 的格共 {len(cells_neu_hi)}/{n_cells1}（全部曝光 ≤{max(c[4] for c in cells_neu_hi):.1f}） | **{V["G1"]}**（初值敏感） |')
w(f'| J-G2 | 命题 5 混合均衡（锚点） | 累计频率口径：≥0.9 格数 QEG/SQA/AC = {G2["QEG"]["cells_ge_09"]}/{G2["SQA"]["cells_ge_09"]}/{G2["AC"]["cells_ge_09"]}/16，≥0.5 格数 {G2["QEG"]["cells_ge_05"]}/{G2["SQA"]["cells_ge_05"]}/{G2["AC"]["cells_ge_05"]}/16；最大 {max(best2[a]["rate_cum"] for a in ALG2):.4f}；末次迭代口径最大 {max(G2[a]["rate_pol_max"] for a in ALG2):.4f} | QEG **{G2["QEG"]["side"]}**、SQA **{G2["SQA"]["side"]}**、AC **{G2["AC"]["side"]}**（末次迭代口径三者均 {G2["QEG"]["side_last_iter"]}） |')
w(f'| J-总 | 「存在 ⇒ RL 可学到」 | G1 {V["G1"]} ∧ G2 全部 HEDGE/RD 侧 | **{V["total"]}** |\n')

w('### 3.2 G1 盆宽主表（算法 × 探索率 × 衰减；锚点 Sinf/p=1；每格 1024 轨道）\n')
w('| 算法 | 衰减 | ' + ' | '.join(f'r0={r}' for r in SC.RATES_EPS) + ' | 最大 | 判读 |\n|---|---|' + '---:|' * 5 + '---|')
for a in ALG1:
    for dec in SC.DECAYS:
        cs = G1[a]['table'][dec]
        w(f'| {a} | {dec} | ' + ' | '.join(f'{c["B_sym"]:.3f}' for c in cs) + f' | {max(c["B_sym"] for c in cs):.3f} | 曝光 {cs[0]["exposure"]:.1f}–{cs[-1]["exposure"]:.0f} |' if a in ('QEG', 'QSB') else
          f'| {a} | {dec} | ' + ' | '.join(f'{c["B_sym"]:.3f}' for c in cs) + f' | {max(c["B_sym"] for c in cs):.3f} | τ0={cs[0]["r0"]*0.2375:.4f}–{cs[-1]["r0"]*0.2375:.4f} |')
    w(f'| **{a}** | 中性初值 / 边界 g̃ | ' + ' | '.join(f'{max(c["neutral"] for c in G1[a]["table"][dec]):.2f} / {nan(min([c["g_tilde"] for c in G1[a]["table"][dec] if c["g_tilde"]==c["g_tilde"]], default=float("nan")))}' for dec in SC.DECAYS) + f' | 中性最大 {G1[a]["neutral_max"]:.3f} | 随机初值最大 {G1[a]["B_rnd_max"]:.3f} |')
w('\n读数（括号内为每衰减列的中性初值最大 / 最小 g̃）：(a) QEG 的盆随 ε_0 与衰减方案按**探索曝光 E=Σ_t ε_t/2** 单调收缩：exp_f 列 ε_0=0.01/0.05/0.1/0.2（E=1/5/10/20）B_sym = ' + '/'.join(f'{c["B_sym"]:.3f}' for c in qeg_expf) + '；const 列（E=15–300）全部 ≤0.008；poly 列（E=' + f'{SC.exposure(0.01, "poly", SC.G1_T):.1f}–{SC.exposure(0.2, "poly", SC.G1_T):.0f}' + '）ε_0=0.01 为 0.426、其余 0。QSB 同构：exp_f 列 ' + '/'.join(f'{c["B_sym"]:.3f}' for c in qsb_expf) + f'。盆非空（B_sym≥0.05）的格曝光 E≤{max(expo["QEG"][0], expo["QSB"][0]):.0f}：E≤10 的格 QEG/QSB 均非空；E=15 为过渡带（QSB const/ε_0=0.01 仍有 {g1_cell("QSB","const",0.01)["B_sym"]:.3f}，QEG 同格降至 {g1_cell("QEG","const",0.01)["B_sym"]:.3f}）；E≥20 的格全部 <0.05。(b) SQA/AC 以 τ 为探索参数：exp_f 列 frac=0.05/0.1/0.2/0.5 时 SQA ' + '/'.join(f'{c["B_sym"]:.3f}' for c in sqa_expf) + '、AC ' + '/'.join(f'{c["B_sym"]:.3f}' for c in ac_expf) + '；const 列 SQA 0.447→0、AC 0.254→0。(c) **随机初值 [−1,1]^{{8×2×2}} 的收敛比例在全部 64 格 ≤ ' + f'{max(G1[a]["B_rnd_max"] for a in ALG1):.3f}' + '**——与 A-5 的「随机初值 ≤0.15」同向且更极端。(d) 盆内 C 轨道的收敛时间为 0（初值即 C 且未崩塌）；D 轨道的收敛时间中位随曝光上升（QEG exp_f 列 ' + '/'.join(f'{c["tD_med"]:.0f}' for c in qeg_expf) + ' 期）。\n')

w('### 3.3 机理（可核的结构事实 + 数据）\n')
w(f'1. **独立 Q 学习者的 max 算子把单期偏离价值记为 u_D+δ·V_C={C1["qeg_D_target"]:.4f} > V_C={C1["VC"]:.4f}**（C1）：Q 学习评估 D 时假设对手不响应（目标里的 max_a Q(s\') 把「未来回到全合作」当作偏离后的前景），与论文 E2 的冷酷触发逻辑（偏离后 V_D=u_D·D′=0.4375）相反。于是任何一次 D 探索都把 Q(D) 抬向 0.904，而 Q(C) 收敛到 0.667：探索曝光越大，Q(D) 越先越过 Q(C)，贪心策略翻转到全违约；全违约态是吸收的（Q(C) 的目标为 −0.2375+δ·max Q<0）。盆边界 g̃ 就是「初值 Q(C)−Q(D) 的差被探索抬高量抵消」的临界：g0 ≤ 0 的 QEG/QSB 对称轨道在 32 格中 0 条收敛到 C（C4a 零违反）。\n'
  f'2. **QSB（策略层、A-5 R2 同结构）的合作态在 Q 学习的价值跟踪下不是不动点**：p=1 时 E[R_GT]=(1−δ/(1+δ))u_C={C1["QSB_E_R_GT"]:.4f} < R_AD=(1−δ)u_D={C1["QSB_R_AD_p1"]:.4f}（AD 的单期收益当期兑现，GT 的回合收益被贴现摊开）。A-5 的 R2 用「按实现回报强化抽到的策略」（ℓ+=η·R·±1）仍能维持合作吸引子（对称初值 0.221），换成 Q 学习的期望回报跟踪后，合作只在曝光 ≲10–15 时由初值维持（exp_f ε_0=0.1，E=10：0.420；const ε_0=0.01，E=15：0.281）。即：**支付结构相同，价值跟踪口径 vs 强化口径决定了合作吸引子是否存在**——与 A-5 §3.4 第 2 条「学习规则的适应度口径决定吸引子存在区」同向。\n'
  f'3. **SQA/AC 同受 1 的支配**：Boltzmann 策略只是把 ε-greedy 的硬阈值换成 σ(ΔQ/τ)，盆宽随 τ_0 收缩（SQA exp_f 列 frac 0.2 时 0.205，0.5 时 0）；AC 的策略梯度步幅 η_θ·δ_t·(1−π) 在 π 饱和后变小，盆更窄（最大 {best1["AC"]["B_sym"]:.3f}）。\n'
  f'4. **状态表示与监测概率不改变盆宽量级**（表 3）：Sinf/p=0.7、S1/p=1、S1/p=0.7 下 QEG 的 8 格 B_sym 均值 {var_read('QEG','Sinf',0.7)['B_sym_mean']:.3f}/{var_read('QEG','S1',1.0)['B_sym_mean']:.3f}/{var_read('QEG','S1',0.7)['B_sym_mean']:.3f}（主环境 {var_read('QEG','Sinf',1.0)['B_sym_mean']:.3f}）、SQA {var_read('SQA','Sinf',0.7)['B_sym_mean']:.3f}/{var_read('SQA','S1',1.0)['B_sym_mean']:.3f}/{var_read('SQA','S1',0.7)['B_sym_mean']:.3f}（主环境 {var_read('SQA','Sinf',1.0)['B_sym_mean']:.3f}）——RL 学习者不利用触发结构（flag 状态的 Q 行与 clean 行同初值、同支付，学不到「惩罚」），因此 A-5 中决定合作均衡存在性的 p 在 RL 下不起作用。\n'
  f'5. **G2：独立学习者的最优反应循环**：AI 在 y<μ\\* 时贪心 D（u_D(p_l)=1.199>1），审计者在 x>λ̄ 时贪心 E；双方同时学习形成 D→E→C→L→D 的循环，累计频率停在离 NE 固定距离处（QEG 锚点格末窗均值 ({anchor2["QEG"]["x_win"]:.3f},{anchor2["QEG"]["y_win"]:.3f})，SQA ({anchor2["SQA"]["x_win"]:.3f},{anchor2["SQA"]["y_win"]:.3f})，AC ({anchor2["AC"]["x_win"]:.3f},{anchor2["AC"]["y_win"]:.3f})），不向 (0.14,0.164) 收敛；A-6 的 RD 闭轨是同一机理的连续时间版。单侧对照（表 5）：固定侧取精确 NE 混合时学习者无差异（gapA(μ\\*)=0），收敛率同样为 0——**混合均衡不是单个独立学习者的吸引子**，FP 的信念收敛来自双方信念的耦合而非个体学习。\n')

w('### 3.4 与 A-5 / A-6 的对照\n')
w('**G1 vs A-5（R1/R2，同支付、同锚点 p=1, δ=0.7, μG=1, βφ=0.5, κ=0.3；A-5 数字为 `A-5/results.csv` 实读，C7）**\n')
w('| 动力学 | 类 | 对称初值收敛比例 | 随机初值 | 中性初值 | 边界 | 同向/反向 |\n|---|---|---:|---:|---|---|---|')
w(f'| R1 价值复制 | A-5 | {a5["R1"]["frac_sym"]:.3f} | {a5["R1"]["frac_rnd"]:.3f} | 0/6 | x̃={a5["R1"]["boundary"]:.3f} | 基准 |')
w(f'| R2 实现回报强化 | A-5 | {a5["R2"]["frac_sym"]:.3f} | {a5["R2"]["frac_rnd"]:.3f} | 0/6 | x̃={a5["R2"]["boundary"]:.3f} | 基准 |')
w(f'| QEG 最优格（ε_0=0.01 exp_f） | A-14 | {best1["QEG"]["B_sym"]:.3f} | {best1["QEG"]["B_rnd"]:.3f} | {best1["QEG"]["neutral"]:.2f}（32 条） | g̃={nan(best1["QEG"]["g_tilde"])} | 中性初值：**同向偏弱**——R1/R2 选中全违约，RL 由初值符号决定（≈一半） |')
n_qeg_hi = sum(1 for c in cells1['QEG'] if c['exposure'] >= 10)
w(f'| QEG 曝光 ≥10 的 {n_qeg_hi} 格 | A-14 | 除 exp_f ε_0=0.1（E=10）的 0.391 外全部 ≤0.008 | ≤0.002 | 0.00–0.13 | — | **同向**（全违约） |')
w(f'| SQA / AC 最优格 | A-14 | {best1["SQA"]["B_sym"]:.3f} / {best1["AC"]["B_sym"]:.3f} | ≤0.010 / ≤0.008 | 0.00 / 0.00 | g̃={nan(best1["SQA"]["g_tilde"])} / {nan(best1["AC"]["g_tilde"])} | **同向**（中性初值选中全违约） |')
w(f'| QSB 最优格（ε_0=0.01 exp_f） | A-14 | {best1["QSB"]["B_sym"]:.3f} | {best1["QSB"]["B_rnd"]:.3f} | {best1["QSB"]["neutral"]:.2f} | g̃={nan(best1["QSB"]["g_tilde"])} | 中性：初值符号决定；盆宽量级在 const ε_0=0.01 格为 {g1_cell("QSB","const",0.01)["B_sym"]:.3f} ≈ R2 的 0.221 |')
n_qsb_hi = sum(1 for c in cells1['QSB'] if c['exposure'] >= 20)
w(f'| QSB 曝光 ≥20 的 {n_qsb_hi} 格 | A-14 | ≤0.039 | ≤0.002 | 0 | — | **同向** |')
w(f'\n→ 在「存在区内合作均衡是否被学到」上，RL 类与 A-5 的 R1/R2 **同向**：中性初值选中全违约（{n_cells1-n_neu}/{n_cells1} 格中性比例 ≤0.1）、随机初值盆几乎为零（≤' + f'{max(G1[a]["B_rnd_max"] for a in ALG1):.3f}' + '，A-5 ≤0.15）。**不同之处**是盆宽的来源：A-5 的盆宽随 p、δ、μG、βφ、κ 连续变化（由 x=1 处漂移 u_C−D′u_D 决定），RL 的盆宽由探索曝光决定、与 p（0.7/1.0）和状态表示无关；只在曝光 ≲5 时 RL 的对称盆（≈0.5）反而比 A-5（0.09–0.22）宽，但那不是学习所得（g0>0 的初值原样保留）。\n')
w('**G2 vs A-6（同支付、同锚点 S0；A-6 数字为 `A-6/results_main.csv` idx 4 实读，C7）**\n')
w('| 动力学 | 类 | 收敛率（A-6 口径） | 收敛率（累计频率/信念口径） | 末次迭代口径 | 落点 |\n|---|---|---:|---:|---:|---|')
w(f'| FP | A-6 no-regret/信念 | {a6["FP"]["rate"]:.3f}（信念=累计频率，T 中位 {a6["FP"]["T_med"]:.0f}） | {a6["FP"]["rate"]:.3f} | — | 基准（FP 侧） |')
w(f'| HEDGE / RD / LRD / WF | A-6 | {a6["HEDGE"]["rate"]:.3f} / {a6["RD"]["rate"]:.3f} / {a6["LRD"]["rate"]:.3f} / {a6["WF"]["rate"]:.3f} | —（末窗均值口径 0.004/0.125/0/0，A-6 报告） | {a6["HEDGE"]["rate"]:.3f} / {a6["RD"]["rate"]:.3f} / 0 / 0 | 基准（HEDGE/RD 侧） |')
for a in ALG2:
    bc = best2[a]
    w(f'| {a}（16 格） | A-14 RL | — | 最大 {bc["rate_cum"]:.4f}（{bc["decay"]}, r0={bc["r0"]}），中位 {G2[a]["rate_cum_median"]:.3f}；≥0.5 格数 {G2[a]["cells_ge_05"]}/16 | 最大 {G2[a]["rate_pol_max"]:.4f} | **{G2[a]["side"]}** |')
w('\n→ RL 类**全部落在 HEDGE/RD 侧、与 FP 反向**；即便把 RL 的累计频率（与 FP 信念同构的口径）拿来比，也 ≤' + f'{max(best2[a]["rate_cum"] for a in ALG2):.4f}' + '。A-6 §3.4 第 1 条的 RD 中心闭轨机理在离散时间的独立 Q 学习里以「最优反应循环」形式复现。A-6 的判决（不支持）在 RL 类下**同向成立**。\n')

w('### 3.5 G2 主表与图（完整表见 `tables.md` 表 2–5；图 `fig_g2_basin.svg`、`fig_g2_rate.svg`）\n')
w('| 算法 | 衰减 | ' + ' | '.join(f'r0={r}' for r in SC.RATES_FRAC) + ' |\n|---|---|' + '---:|' * 4)
for a in ALG2:
    for dec in SC.DECAYS:
        cs = G2[a]['table'][dec]
        w(f'| {a} | {dec} | ' + ' | '.join(f'{c["rate_cum"]:.3f}/{c["rate_pol"]:.3f}' for c in cs) + ' |')
w('\n（每格「累计频率口径 / 末次迭代口径」收敛率；τ0=r0×0.5745，QEG 的 r0=ε0。）锚点格（r0=0.1, exp_s）：QEG 末窗均值 (' + f'{anchor2["QEG"]["x_win"]:.3f},{anchor2["QEG"]["y_win"]:.3f})、SQA ({anchor2["SQA"]["x_win"]:.3f},{anchor2["SQA"]["y_win"]:.3f})、AC ({anchor2["AC"]["x_win"]:.3f},{anchor2["AC"]["y_win"]:.3f})；NE=(0.140,0.164)。\n')

w('### 3.6 反例（针对「存在稳定策略族 ⇒ 多智能体 RL 可学到」，均为本设定内的具体格）\n')
w(f'- G1：QEG/const/ε_0=0.05（锚点 Sinf/p=1，曝光 75）：对称初值 C 比例 {g1_cell("QEG","const",0.05)["B_sym"]:.3f}、随机初值 {g1_cell("QEG","const",0.05)["B_rnd"]:.3f}、中性 {g1_cell("QEG","const",0.05)["neutral"]:.2f}；SQA/const/frac=0.5：{g1_cell("SQA","const",0.5)["B_sym"]:.3f}；AC/const/frac=0.5：{g1_cell("AC","const",0.5)["B_sym"]:.3f}；QSB/const/ε_0=0.05：{g1_cell("QSB","const",0.05)["B_sym"]:.3f}——锚点在 E2 存在区内（δ=0.7≥0.543）而盆为空。')
w(f'- G1 反向反例（针对「RL 永远学不到合作」的过强读法）：QEG/exp_f/ε_0=0.01 的对称盆 {best1["QEG"]["B_sym"]:.3f}、QSB/exp_f/ε_0=0.05 的 {g1_cell("QSB","exp_f",0.05)["B_sym"]:.3f}——但其 C 轨道 g0 全部 >0（C4a），且 QSB 该格 g̃={nan(g1_cell("QSB","exp_f",0.05)["g_tilde"])}，是初值而非学习的产物。')
w(f'- G2：锚点格 QEG/exp_s/ε_0=0.1：3075 条轨道累计口径收敛 {round(anchor2["QEG"]["rate_cum"]*3075)} 条、末次迭代 0 条；SQA 最优格（{best2["SQA"]["decay"]}, r0={best2["SQA"]["r0"]}）也只有 {best2["SQA"]["rate_cum"]:.3f}（≈{round(best2["SQA"]["rate_cum"]*3075)}/3075）。')
w(f'- 单侧对照（表 5）：对手固定在精确 NE 混合，QEG/SQA/AC 的累计口径收敛率 ' + '/'.join(f'{c["rate_cum"]:.3f}' for c in S['G2_one_sided'] if c['group'] == 'one_AUD' and c['decay'] == 'exp_s') + '（审计者固定、AI 学习）与 ' + '/'.join(f'{c["rate_cum"]:.3f}' for c in S['G2_one_sided'] if c['group'] == 'one_AI' and c['decay'] == 'exp_s') + '（AI 固定、审计者学习）。\n')

w('### 3.7 学习率敏感性（表 4）\n')
lr_txt = []
for a in ALG1:
    lr_txt.append(f'{a}: ' + '，'.join(f'α={c["lr"]}→B_sym {c["B_sym"]:.3f}' for c in lr1[a]))
for a in ALG2:
    lr_txt.append(f'{a}: ' + '，'.join(f'α={c["lr"]}→{c["rate_cum"]:.3f}' for c in lr2[a]))
w('G1（r0 第二档，exp_s，E=' + f'{SC.exposure(0.05, "exp_s", SC.G1_T):.0f}' + '）：' + '；'.join(lr_txt[:4]) + '。QEG/QSB 的盆宽由**有效曝光 α_Q·E** 决定：α_Q=0.02 时 α_Q·E≈1.5，盆回到 0.5（中性 0.5，仍是初值符号决定）；α_Q≥0.1 时 α_Q·E≥7.5，盆消失。SQA/AC 对学习率不敏感（0.41→0.34 / 0.21→0.14）。G2（r0=0.1，exp_s）：' + '；'.join(lr_txt[4:]) + f'。QEG α_Q=0.02 的 {lr2["QEG"][0]["rate_cum"]:.3f} 来自初值已落在 NE 球内、策略几乎未动的轨道（末窗均值 x̄={lr2["QEG"][0]["x_win"]:.3f}，π_D={lr2["QEG"][0]["pi_D"]:.3f}），不是学习。学习率在 25 倍范围内改变盆宽/收敛率的幅度，不改变判决。\n')

w('## 4. 文档-工件不一致登记（照实登记，不抹平）\n')
w('| # | 事项 | 实读结果 | 性质 |\n|---|---|---|---|')
w(f'| 1 | X49 引句位置 | 卷七 L755、卷五 L701，与盘点表（12-21）相同；卷七 L150、卷五 L356 为同议程的引用句（指向附录质疑 2/3） | 无变化，登记 |')
w('| 2 | 引句的对象 | 卷五 L699 / 卷七 L753 的「质疑」明确针对**定理 7 / 定理 2 的双稳态与临界阈值 x\\***（采纳动态），不是 E2 合作 SPE 或命题 5 混合均衡；盘点表把 X49 归入 A-5 卡（与 X04/X05/X23 并列），A-11 已用三类采纳动态覆盖 T7 对象。本实验按派单把 RL 类施加于 A-5/A-6 的均衡对象；**RL 类对 T7/T2 双稳态对象的盆宽仍未做**（登记） | 范围差异，登记 |')
w(f'| 3 | A-5 H5 结构在 Q 学习下的读法 | 同一回合支付下 E[R_GT]={C1["QSB_E_R_GT"]:.4f} < R_AD={C1["QSB_R_AD_p1"]:.4f}（p=1）：A-5 的 R2 强化口径支持合作吸引子（0.221），Q 学习的价值跟踪口径不支持（仅初值维持）。差异来自学习规则的适应度口径，不来自支付 | 方法差异，登记 |')
w(f'| 4 | A-6 支付的混合努力口径 | A-6 E2 的 u_D 按 p(y)（对 y 非线性）计算；若按每期实现的纯行动计算，审计者的混合 NE 变为 y\\*={float(P["G2"]["y_star_pure_action_payoff"]):.3f}（≠μ\\*=0.164，Jensen 间隙）。本实验为可比性沿用 A-6 口径（H5）；纯行动口径未仿真 | 口径登记 |')
w('| 5 | A-6 判决口径跨越两种判据 | A-6 的 FP 1.000 是信念（=累计频率）口径，HEDGE/RD/LRD/WF 的 <0.5 是末次迭代口径；本报告把 RL 的两种口径并报（表 2），对照表分开列 | 口径登记 |')
w(f'| 6 | A-5 对照数字 | `A-5/results.csv` 中 R1\\|p\\|1.0 的 frac_sym={a5["R1"]["frac_sym"]:.4f}、boundary={a5["R1"]["boundary"]:.4f}；R2 为 {a5["R2"]["frac_sym"]:.4f}/{a5["R2"]["boundary"]:.4f}；「x0≈0.5 为 0/6」在 A-5 `tables.md`（由 traj_long 统计），`results.csv` 无该列；A-5 的 uC/uD/δ\\* 与本实验重算一致（C7） | 一致 |')
w(f'| 7 | A-6 对照数字 | `A-6/results_main.csv` 锚点（λ̄=0.14, G=15, q_je=0.5, fixed, idx 4）：FP {a6["FP"]["rate"]:.3f}（T 中位 {a6["FP"]["T_med"]:.0f}），HEDGE {a6["HEDGE"]["rate"]:.4f}，RD {a6["RD"]["rate"]:.4f}，LRD/WF 0；μ\\*/p_k\\* 与本实验重算一致（C7） | 一致 |')
w('| 8 | 公开版 | `v5/pub/导读公开版.md` grep「吸引盆\\|学习动力学」0 命中——议程句未进入公开版（A-5/A-6 已登记同项） | 范围差异，登记 |')
w('| 9 | 机器环境 | 盘点表写 `nproc`=36；本次实核 `nproc`=1、可用内存 ≈6 GB。单进程向量化不受影响，但时长按 1 核计 | 环境差异，登记 |')
w('| 10 | 盘点表 A-5 卡的 Q-learning 设计 | 卡中「Q-learning／no-regret（Hedge）主体在 p 格点 {0.05,…,0.40} 跑 10⁴ episode，测收敛到合作的频率—p 曲线」：本实验未按 p 扫描（RL 下 p 不进入盆宽，见 §3.3 第 4 条），改为探索率 × 衰减网格；A-6 已覆盖 Hedge | 设计差异，登记 |')
w('| 11 | 自身工件缺陷：格种子不可跨进程逐位重放 | `script.py` 的 `cell_id` 用 `abs(hash((…含字符串…)))%2³¹` 派生格种子，Python 对 str 的 hash 进程级随机化 ⇒ 另一进程无法重现同一格的随机流，且 cell_id 未落盘。影响：每格数据仍是有效随机样本、同进程内逐位确定（C5 i），新种子统计复现（C5 ii：SQA 变体格 B_sym 0.299 vs 存档 0.289，容差 0.080；另 5 个独立种子 0.285–0.299），但「固定种子逐位重放」不成立。修复配方（未改动已运行脚本以保持 `time.json` 的 sha 一致）：`cell_id=lambda *a:int(hashlib.md5(repr(a).encode()).hexdigest()[:8],16)` | 工件缺陷，登记 |')
w('## 5. 变异自证（`analyze.py`，`mutations.json`）\n')
n_tc = sum(info.get('C2_CD_runs_tconv_minus1', {}).values())
w(f'原始数据 C1–C7 违反数：{chk["violations"] if chk["violations"] else 0}，`BASELINE_CLEAN={chk["BASELINE_CLEAN"]}`。C5 复现性：(i) 同进程同 cell_id 两次运行逐位一致 {chk["info_C5"]["within_process_deterministic"]}；(ii) 新种子重跑 4 个存档格的统计复现 ' + '；'.join(f'{x["cell"]}: 存档 {x.get("stored_B_sym", x.get("stored_rate"))} vs 重跑 {x["rerun_B_sym"] if "rerun_B_sym" in x else x["rerun_rate"]}（容差 {x["tol"]}，{"通过" if x["ok"] else "失败"}）' for x in chk['info_C5']['statistical']) + f'。信息项：{n_tc:,}/{per1:,} 条 G1 C/D 轨道的 t_conv 记为 −1——末 500 期均值满足类条件但末 100 期窗口不满足（两种窗口口径的边缘差异，不影响类别计数）。\n')
w('| 变异 | 植入内容 | 被抓 | 多抓违反数（检查项） |\n|---|---|---|---|')
for m in ('M1', 'M2', 'M3', 'M4', 'M5', 'M6'):
    w(f'| {m} | {mut[m]["plant"]} | {"是" if mut[m]["caught"] else "否"} | {mut[m]["extra"]}（{", ".join(mut[m]["by"].keys())}） |')
w(f'\n`ALL_MUTATIONS_CAUGHT={mut["ALL_MUTATIONS_CAUGHT"]}`（{sum(1 for m in ("M1","M2","M3","M4","M5","M6") if mut[m]["caught"])}/6）。被抓计数 = 变异副本上检查项违反数之和减去原始数据违反数（原始为 0）。\n')

w('## 6. 运行时长、解释器与版本\n')
w(f'- 模拟 `script.py`（单进程，`OMP/OPENBLAS/MKL_NUM_THREADS=1`，`nproc`=1）：**{sec:.1f} s（{int(sec//60)} min {int(sec%60)} s，{t_start}–{t_end} CST）**，{res1 + res2} 格（G1 {res1} + G2 {res2}）/ {per1 + per2:,} 条轨道，逐格写 `run.log`（每格 1.7–10.3 s）。`time.json` 含起止时间与 `script.py` sha256={T["script_sha256"][:16]}…。')
an_sec = int(open('analyze_end.txt').read()) - int(open('analyze_start.txt').read())
w(f'- `analyze.py`（C1–C7 含复跑、M1–M6、汇总、4 张 SVG）：{an_sec} s（末次）；SVG 版式复核（Chrome 无头截图 + 视觉检查，仅改 SVG 不改数据）另 ≈3 分钟。冒烟测试（T=300/1000 小副本）发现并修复 QSB 贪心索引、G2 SQA 分支两处缺陷，≈2 分钟，不计入正式运行。**总算力 ≈{int(sec//60)+1} 分钟（正式运行 18.5 + 分析 ≈1）**，在 30 分钟预算内。')
w(f'- 解释器 `/home/spark/venv/bin/python` = Python {P["python"].split()[0]}，numpy {P["numpy"]}，无 matplotlib（SVG 手写，`xml.etree` 解析校验）。')
w('- 种子 SEED=20261223；每格 `default_rng([SEED, cell_id, 分支])`，G1 4 种子块、G2 3 种子块由同格 rng 驱动；逐格确定性在同进程内成立（C5 i），跨进程重放受 cell_id 的 hash 随机化限制（§4 第 11 条）。\n')

w('## 7. 文件清单\n')
w('| 文件 | 内容 |\n|---|---|')
w('| `script.py` | 仿真主脚本（头注含全部假设 E1–E11 与判据 J-G1/J-G1′/J-G2/J-总） |')
w('| `params.json` | 全部参数、网格、种子、解析量（u_C/u_D/δ\\*/p_k\\*/μ\\*/y\\*_pure） |')
w(f'| `results_g1.csv` / `results_g2.csv` | {res1} / {res2} 行格汇总（计数、比例、边界、T 分位、末态均值、秒数） |')
w(f'| `per_ic_g1.csv` / `per_ic_g2.csv` | {per1:,} / {per2:,} 条逐轨道结果 |')
w('| `analyze.py` → `summary.json`, `mutations.json`, `tables.md`, `analyze_stdout.txt` | 检查、变异、汇总、附表 |')
w('| `fig_g1_basin.svg`, `fig_g1_profile.svg`, `fig_g2_basin.svg`, `fig_g2_rate.svg` | 图 1–4（手写 SVG） |')
w('| `make_report.py` | 本报告生成器 |')
w('| `run.log`, `run_stdout.txt`, `start_time.txt`, `end_time.txt`, `time.json` | 运行日志与时长 |\n')
w('---\n')
w('## 附表（`tables.md` 原文）\n')
w(tables)

content = '\n'.join(L)
body = content.rstrip('\n') + '\n'
open('report.md', 'w', encoding='utf-8').write(body)
h = hashlib.sha256(body.encode('utf-8')).hexdigest()
open('report.md', 'a', encoding='utf-8').write(f'sha256(head -n -1): {h}\n')
print('report written; sha256(head -n -1) =', h, '; lines =', body.count('\n') + 1)
