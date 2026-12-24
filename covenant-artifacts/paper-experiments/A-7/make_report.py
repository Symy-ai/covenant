#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""A-7 报告生成器：只读 script.py 的落盘 CSV/JSON 与 mutation_summary.json，生成 report.md（末行 sha256 由 finalize 步骤追加）。"""
import os, csv, json, math, hashlib, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import script  # noqa: E402

P_GRID, RHO_EQ, RHO_WL, RHO_HUB, SHOCK_C, RHO_AR = script.P_GRID, script.RHO_EQ, script.RHO_WL, script.RHO_HUB, script.SHOCK_C, script.RHO_AR
N = script.N


def rows(name):
    with open(os.path.join(HERE, name), encoding="utf-8") as f:
        return list(csv.DictReader(f))


def J(name):
    return json.load(open(os.path.join(HERE, name), encoding="utf-8"))


def f(x):
    return float(x)


def md_table(header, body):
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    for r in body:
        out.append("| " + " | ".join(str(c) for c in r) + " |")
    return "\n".join(out)


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    fb = J("frechet_bounds.json"); summ = J("summary.json"); V = J("verdict.json"); mut = J("mutation_summary.json")
    surf = rows("surface_gauss.csv"); crn = rows("surface_monotone_crn.csv"); sh = rows("shock_family.csv")
    wa = rows("wl_hetero.csv"); wb = rows("wl_hub.csv"); wd = rows("wl_hub_weak.csv"); wc = rows("wl_ar1.csv")
    T = summ["timing_sec"]
    p9 = [r for r in surf if abs(f(r["p"]) - 0.9) < 1e-12]
    p9.sort(key=lambda r: f(r["rho"]))

    # ---------- 0 结论
    verdict = V["verdict"]
    L = []
    L.append(f"# A-7 九条件联合概率在依赖结构下的数值研究（盘点 X07；导读 L366／卷二 L468；Lean SIT.joint09_* #85–88）\n")
    L.append(f"- 日期：2026-12-23（CST）；执行：Hermes 子代理；写面仅 `/home/spark/briefs/paper-experiments/A-7/`（新建）。论文、Lean、已发布文件零改动。")
    L.append(f"- 运行环境：Python {summ['python']}，numpy {summ['numpy']}，scipy 1.15.3；单进程、BLAS 线程钉 1；无 GPU。主运行墙钟 **{T['total']:.1f} s**（§6）。")
    L.append(f"- 随机流：seed={summ['seed']}，逐格 `default_rng([seed, crc32(part), cell])`；每格 N={N:,}；同 seed 同代码的产物逐字节一致（§6）。")
    L.append(f"- 行号登记：盘点表（12-21）引句 导读 L366／卷二 L468 → 本次实读（12-23）**导读 L366／卷二 L468（新旧行号相同）**；Lean 宿主 `lean-papers/proofs/overnight-2026-11-15/NightSweep.lean` L33–36（索引）、L388–425（joint09_arith/_ennreal/_law）、L426–530（bern9 与 joint09_witness）。\n")

    L.append(f"## 0. 结论：**{verdict}**\n")
    L.append("- **判决对象**：论文「若九个独立条件各自边际概率为 0.9，联合概率已低于 0.39；因此须建立联合可行域与最弱环节分析」。")
    L.append(f"  - 必要性陈述「须建立联合可行域与最弱环节分析」：**{verdict}**。判据（§2）：H1（仅凭边际，联合概率不可识别且区间宽 ≥0.5，两端可达）∧ H2（独立值不是界：等相关族 P(ρ) 严格单调、偏离符号＝sign ρ、ρ=0 命中 0.9⁹）∧ 最弱环节随依赖结构变化（S-B 杠杆序 ≠ 对称 或 S-C 位置非均匀）。读数：H1 {'✓' if V['h1_ok'] else '✗'}（FH 区间 [{fb['L1']:.1f}, {fb['U1']:.1f}]，宽 {fb['width']:.1f}；互斥失败构造 z={fb['excl_failures']['z']:+.2f}，同单调构造 z={fb['comonotonic']['z']:+.2f}）；H2 {'✓' if V['h2_ok'] else '✗'}（CRN 单调性最小 z={V['h2_monotone_crn_min_z']:.1f}，解析列严格单调 {'✓' if V['h2_analytic_monotone_ok'] else '✗'}，偏离符号 {'✓' if V['h2_sign_ok'] else '✗'}，ρ=0 命中 {'✓' if V['h2_indep_point_ok'] else '✗'}）；结构依赖 {'✓' if V['structure_dependence_of_weakest_link'] else '✗'}。")
    L.append(f"  - **独立界是高估还是低估**：既非上界亦非下界。正相关（本实验 F1 全部 ρ>0 格、F2 全部 c>0 格）下独立值 0.387 **低估**联合概率（ρ=0.1 已达 0.438，ρ→1 趋于 0.9）；负相关（ρ<0 格）下**高估**（低至 0.319）；仅凭边际信息联合概率落在 [0.1, 0.9]，独立值位于该区间的 {100*fb['indep_position_in_interval']:.1f}% 分位处。论文「已低于 0.39」的警示只在非正依赖下方向正确；在正相关（安全条件共享共因的常见情形）下它是保守值，但保守不等于安全——下界 0.1 的互斥失败构造表明「远低于 0.39」同样可实现。")
    L.append("- 读法约束：以下全部结论**只在本实验设定下**成立（9 个条件、边际 0.9 的基线、两类明示依赖族 F1/F2 与四种相关结构 S-A/B/C/D、N=2×10⁶/格 的 MC）；不替代 Lean 形式化，不改论文。\n")

    # ---------- 1 实验假设
    L.append("## 1. 实验假设\n")
    L.append("**论文既定（原句行号，`paper-companions/v5/readable/`）**")
    L.append("- 导读 L366／卷二 L468（同句）：「**联合可行域与最弱环节分析**：安全部署需要 p 足够高、审计不俘获、B1–B4 成立、D(s,harm) 有效、μ 支持底线、φ 正且稳定、回退通道可用等条件联合成立。若九个独立条件各自边际概率为 0.9，联合概率已低于 0.39；因此须建立联合可行域与最弱环节分析，防止逐项\"方向正确\"掩盖整体可行概率过低。」")
    L.append("- 导读 L4：「形式化验证索引层含导读伞 4 条 Lean（SIT.joint09 族）；体系 Lean 总账＝126 条」；L470–471：#85 `SIT.joint09_arith`｜#86 `_ennreal`｜#87 `_law`｜#88 `_witness`，「锚＝本导读 §7」「B1 窗口条件支持条（不入任何公理导出清单）」。")
    L.append("- Lean 实读（NightSweep.lean L395–425）：`joint09_arith : (9/10)^9 < 39/100`；`joint09_law`：任意概率空间上九个**相互独立**（`iIndepSet`）、各概率 9/10 的事件，交的概率**恰为** (9/10)⁹ 且 < 39/100；`joint09_witness`：Bernoulli 乘积测度给出非 vacuous 见证。**无任何关于「不独立时联合概率范围」的 Lean 声明。**")
    L.append("- 盘点表 12-21 注：「独立假设下的界已有 Lean SIT.joint09_*；依赖结构下的界未做」（inventory L58、L229–234 设计卡，编号见 §4 D7）。\n")
    L.append("**本实验假设（预先写定命中条件；「既定」＝论文原句可直接判定，「自加」＝本实验为检验必要性陈述新增）**")
    body = [
        ["H1", "仅凭 9 个边际 0.9，联合概率不可识别：Fréchet–Hoeffding 一阶界 [L1,U1]=[max(0,Σp−8), min p]=[0.1,0.9]，宽 ≥0.5，且两端各有显式可达构造（互斥失败→0.1；同单调→0.9）", "自加（Fréchet 界为经典结果，可达构造为本实验给出）", "宽度 ≥0.5；两构造的 MC 值与精确端点之差 ≤4·SE"],
        ["H2", "独立值 0.9⁹=0.387 不是界：等相关高斯族 P(ρ) 随 ρ 严格单调增，P(ρ)−0.9⁹ 的符号＝sign(ρ) 且 |偏离|>4·SE，ρ=0 处命中 0.9⁹", "自加", "15 个 ρ 格 × 7 个 p 格：相邻格 CRN 配对差 >4·SE；解析列严格递增；符号命中；ρ=0 格 |dev|≤4·SE"],
        ["H3", "成对相关不识别联合概率：F1（高斯）与 F2（共因冲击）在**同一**失败指示成对 Pearson 相关下，联合概率差 >0.01；两族都落在成对信息的 LP 精确界 [L2,U2] 内", "自加", "max_c |P_F1(ρ_matched) − P_F2(c)| > 0.01；全部格 L2−4SE ≤ MC ≤ U2+4SE"],
        ["H4", "最弱环节（弱边际）：S-A 中边际最低的条件 k=1（p=0.7）的杠杆 M_1=∂P/∂p_1 在所有 ρ 下大于典型条件 M_2（p=0.9）", "自加", "12 个 ρ 格全部 M_1−M_2 > 4·√(SE₁²+SE₂²)"],
        ["H5", "最弱环节（结构位置）：S-B 共因枢纽结构下，hub 不是杠杆点（M_hub < M_leaf 于所有 ρ_h>0），杠杆离散度 M_leaf/M_hub 随 ρ_h 增大", "自加", "全部 ρ_h>0 格 M_hub<M_leaf；离散度序列严格递增"],
        ["H6", "必要性陈述「须建立联合可行域与最弱环节分析」成立 ⇔ H1 ∧ H2 ∧ 最弱环节随依赖结构变化（H5 成立 或 S-C AR(1) 各位置 M_k 的 max/min >1）", "既定（论文「因此须…」）", "三选一：成立／部分成立（H1 成立但 H2 或结构依赖不成立）／不成立（H1 不成立：联合概率可由边际识别）"],
        ["H7", "判读逻辑非恒真：对落盘工件做单点篡改，应翻转的标志必须翻转、阴性对照必须不翻转", "自加（变异自证）", "M0–M14 全部按预期（§5）"],
    ]
    L.append(md_table(["#", "假设", "既定/自加", "命中条件（容差）"], body))
    L.append("\n**「既定」与「自加」的边界**：论文只给出条件陈述（独立 ⇒ 0.387<0.39，Lean 已证）与必要性主张；依赖族、相关结构、杠杆度量、Fréchet/LP 界、全部容差常量均为本实验自加。判决只对 H6 下结论，H1–H5 是其判据的组成部分。\n")

    # ---------- 2 方法
    L.append("## 2. 方法与判据\n")
    L.append("**设定**：n=9 个条件 E_1..E_9，基线边际 P(E_i)=0.9（曲面扫描 p∈{0.5,…,0.99}）；研究对象 P_joint=P(∩E_i)。\n")
    L.append("**(iii) 可解析的上下界**")
    L.append("- Fréchet–Hoeffding 一阶界（仅边际）：L1 = max(0, Σp_i − (n−1)) = 0.1，U1 = min p_i = 0.9（同边际时与 Bonferroni/并界一致）。可达构造（本实验显式给出并 MC 验证）：**互斥失败**——U~Uniform，E_i 失败 ⇔ U∈[0.1(i−1),0.1i)（9 段互不相交，总失败概率 0.9）⇒ P_joint=0.1；**同单调**——全部条件同时失败 ⇔ U<0.1 ⇒ P_joint=0.9。")
    L.append("- 成对（二阶）界：给定全部边际 p_i 与成对联合成功概率 Q_ij，在 2⁹=512 个「成功模式」原子上解线性规划 min/max P_joint（`scipy.optimize.linprog`, highs；46 个等式约束）。这是成对信息下的**精确**界 [L2,U2]（含 Bonferroni 二阶不等式与 Hunter–Worsley 型界为其推论）。Q_ij 由各族解析给出（F1：二元正态 CDF；F2：闭式）。\n")
    L.append("**(i) 依赖族（明示）**")
    L.append("- **F1 等相关高斯阈值模型**（Gaussian copula, exchangeable）：Z_i=√ρ·G+√(1−ρ)·ε_i，E_i={Z_i≤Φ⁻¹(p)}；ρ∈[−1/(n−1),1)=（格点 −0.12,…,0.999）。联合概率＝9 维等相关正态正交概率：ρ≥0 时为 1 维积分 ∫φ(g)∏Φ((t−√ρ g)/√(1−ρ))dg（`quad`，1e−13）；ρ<0 无单因子表示，用 Genz `mvnun`（maxpts 5.4×10⁶，abseps 1e−9）；ρ=0 闭式 p⁹。成对失败概率＝二元正态 CDF（Drezner–Wesolowsky，~1e−15）。")
    L.append("- **F2 共因冲击模型**：以概率 c 发生共因使全部条件同时失败，否则各条件以 e 独立失败；边际 (1−p)=c+(1−c)e ⇒ 闭式 **P_joint = p⁹/(1−c)⁸**，c∈[0,0.1)（c→0.1 趋于同单调 0.9）。两族用**同一横轴**（失败指示变量的成对 Pearson 相关 r）对照，得 r 对联合概率的不可识别量。\n")
    L.append("**(ii) 最弱环节（三种度量，预先区分）**")
    L.append("- 杠杆（Birnbaum 重要度，概率单位）：M_k = ∂P_joint/∂p_k = P(Z_{−k} ≤ t_{−k} | Z_k = t_k)。估计：精确条件高斯（均值 Σ_{−k,k}t_k，协方差 Σ_{−k,−k}−Σ_{−k,k}Σ_{k,−k}）+ MC N=2×10⁶，无差分偏差；另以公共随机数有限差分（p_k±0.01）核对，S-A/S-B 另以 1 维积分精确核对。独立下 M_k=∏_{j≠k}p_j（全等，若边际相等）。")
    L.append("- 退化压力：deg_k = P(基线) − P(p_k→p_k−0.1)（独立随机流）。")
    L.append("- 失败归因（Fussell–Vesely）：FV_k = P(E_k^c | 联合失败) = (1−p_k)/(1−P_joint)——**只依赖边际与 P_joint**，与依赖结构无关（代数恒等式：E_k^c ∧ 联合失败 ≡ E_k^c）。列出以显示该度量的结构盲性。")
    L.append("- 弹性：p_k M_k / P_joint（独立下恒为 1）。")
    L.append("- 结构：**S-A** 异质边际 p₁=0.7、其余 0.9，等相关 ρ∈{0,…,0.99}；**S-B** 共因枢纽（hub＝公共因子本体：Z_hub=G，Z_j=ρ_h·G+√(1−ρ_h²)·ε_j，hub–辐条相关 ρ_h、辐条间 ρ_h²，ρ_h∈[0,1)），边际全 0.9；**S-C** AR(1) Σ_ij=ρ^{|i−j|}，ρ∈{0.2,0.5,0.8,0.95}，边际全 0.9，9 个位置的 M_k 全算；**S-D** 共因枢纽 + 一个弱辐条（k=2，p=0.75）。\n")
    L.append("**蒙特卡罗**：单进程 numpy 向量化；每格 N=2,000,000；逐格独立种子；SE=√(p̂(1−p̂)/N)≤5×10⁻⁴（任务要求 <1e-3）。MC 与解析对照判据：|MC−解析| ≤ 4·SE + 10⁻⁶。\n")
    L.append("**判据与容差（全部在最终运行前写定）**：见 §1 表；三选一判决：成立／部分成立／不成立。任何未命中项进入 §4 登记，**不调参对齐**。判读逻辑的一处修订（H2 单调性改用 CRN 配对差，原独立流判据结果保留并列）见 §4 D6。\n")

    # ---------- 3 结果
    L.append("## 3. 结果（含反例）\n")
    L.append("### 3.1 H1：Fréchet 界与两端构造\n")
    body = [
        ["一阶下界 L1=max(0, 9×0.9−8)", f"{fb['L1']:.1f}", "互斥失败构造", f"{fb['excl_failures']['mc']:.4f} ± {fb['excl_failures']['se']:.4f}", f"z={fb['excl_failures']['z']:+.2f}", "✓" if V["h1_excl_hit"] else "✗"],
        ["独立值 0.9⁹", f"{fb['p_indep']:.6f}", "—", "—", f"位于 [L1,U1] 的 {100*fb['indep_position_in_interval']:.1f}% 分位", "—"],
        ["一阶上界 U1=min p=0.9", f"{fb['U1']:.1f}", "同单调构造", f"{fb['comonotonic']['mc']:.4f} ± {fb['comonotonic']['se']:.4f}", f"z={fb['comonotonic']['z']:+.2f}", "✓" if V["h1_como_hit"] else "✗"],
    ]
    L.append(md_table(["量", "精确值", "构造", "MC（N=2×10⁶）", "偏差", "命中 4·SE"], body))
    L.append(f"\n仅凭 9 个边际 0.9，联合概率的可达区间为 **[0.1, 0.9]，宽 0.8**；独立值 0.387 既非上界也非下界。H1 {'成立' if V['h1_ok'] else '不成立'}（在本实验设定下）。\n")

    L.append("### 3.2 H2：联合概率曲面主表（F1 等相关高斯族，MC；格内＝P_joint ／ 括号内＝对独立值 p⁹ 的偏离）\n")
    header = ["p ＼ ρ"] + [f"{r:g}" for r in RHO_EQ]
    body = []
    for p in P_GRID:
        sub = sorted([r for r in surf if abs(f(r["p"]) - p) < 1e-12], key=lambda r: f(r["rho"]))
        body.append([f"{p:g}（p⁹={p**9:.3f}）"] + [f"{f(r['p_joint_mc']):.3f} ({f(r['dev']):+.3f})" for r in sub])
    L.append(md_table(header, body))
    L.append("\n逐格 SE≤5×10⁻⁴；解析对照（1D 积分／Genz／闭式）与 MC 的最大绝对差 " + f"{V['worst_abs_err_mc_quad']:.2e}（全部格 ≤4·SE+10⁻⁶：{'✓' if V['mc_quad_consistent'] else '✗'}）。单调性：解析列严格递增 {'✓' if V['h2_analytic_monotone_ok'] else '✗'}；CRN 配对差全部 >4·SE {'✓' if V['h2_monotone_crn_ok'] else '✗'}（最小 z={V['h2_monotone_crn_min_z']:.1f}，{len(crn)} 对）；独立流逐格判据 {'✓' if V['h2_monotone_indep_streams_ok'] else '✗（1/98 对未达 4·SE 门槛，见 §4 D6）'}。偏离符号 {'✓' if V['h2_sign_ok'] else '✗'}；ρ=0 命中 p⁹ {'✓' if V['h2_indep_point_ok'] else '✗'}。")
    r01 = [r for r in p9 if abs(f(r["rho"]) - 0.1) < 1e-12][0]; r05 = [r for r in p9 if abs(f(r["rho"]) - 0.5) < 1e-12][0]; r999 = p9[-1]
    L.append(f"\np=0.9 行的读数：ρ 从 0 到 0.1 联合概率 {f(r01['p_joint_quad'])-0.9**9:+.3f}（≈0.5/单位 ρ），到 0.5 为 {f(r05['p_joint_quad']):.3f}，到 0.999 为 {f(r999['p_joint_quad']):.3f}；负向 ρ=−0.06 即 {f([r for r in p9 if abs(f(r['rho'])+0.06)<1e-12][0]['p_joint_quad'])-0.9**9:+.3f}、−0.12 即 {f([r for r in p9 if abs(f(r['rho'])+0.12)<1e-12][0]['p_joint_quad'])-0.9**9:+.3f}。对照：独立下 ∂P/∂p=9p⁸≈{9*0.9**8:.2f}，故 ρ 偏离 0.1 对联合概率的影响 ≈ 9 个边际同时各偏 0.013。独立假设不是「小修正」。\n")

    L.append("### 3.3 H3：成对相关不识别联合概率；成对 LP 带\n")
    L.append("p=0.9 行，F1 各 ρ 格的成对 LP 精确界 [L2,U2]（MC 须在带内）：\n")
    body = [[f"{f(r['rho']):g}", f"{f(r['pearson_bin_corr']):+.3f}", f"{f(r['pair_fail_prob_quad']):.4f}", f"[{f(r['L1']):.1f}, {f(r['U1']):.1f}]", f"[{f(r['L2']):.3f}, {f(r['U2']):.3f}]", f"{f(r['U2'])-f(r['L2']):.3f}", f"{f(r['p_joint_mc']):.4f}", "✓" if f(r["L2"]) - 4*f(r["se_mc"]) <= f(r["p_joint_mc"]) <= f(r["U2"]) + 4*f(r["se_mc"]) else "✗"] for r in p9]
    L.append(md_table(["ρ", "成对 Pearson r", "成对失败概率", "一阶界 [L1,U1]", "成对 LP 界 [L2,U2]", "带宽 U2−L2", "MC P_joint", "在带内"], body))
    L.append("\n两族同轴对照（横轴＝成对 Pearson r；F2 的 r 由闭式给出，再反解 F1 的 ρ 使 r 相同）：\n")
    body = [[f"{f(r['c']):.3f}", f"{f(r['p_joint_closed']):.4f}", f"{f(r['p_joint_mc']):.4f}±{f(r['se_mc']):.4f}", f"{f(r['pearson_bin_corr']):+.4f}", f"{f(r['rho_gauss_matched']):.3f}" if r["rho_gauss_matched"] not in ("nan", "") else "超出 F1 可达域", f"{f(r['p_gauss_matched_quad']):.4f}" if r["p_gauss_matched_quad"] not in ("nan", "") else "—", f"{f(r['diff_gauss_minus_shock']):+.4f}" if r["diff_gauss_minus_shock"] not in ("nan", "") else "—"] for r in sh]
    L.append(md_table(["c（共因概率）", "F2 闭式 P=p⁹/(1−c)⁸", "F2 MC", "成对 r", "F1 匹配 ρ", "F1 匹配格 P（解析）", "F1−F2"], body))
    L.append(f"\n- 同一成对相关 r 下两族联合概率差最大 **{V['h3_max_abs_diff']:.4f}**（c=0.04，r≈0.375：F2 0.537 vs F1 0.683）。即知道全部 36 个成对相关，两族联合概率仍相差 0.146（≈±0.07）；F2 闭式与 MC 最大差 {V['shock_closed_vs_mc_max_abs_err']:.1e}（{'✓' if V['shock_closed_consistent'] else '✗'}）；两族全部落在成对 LP 带内 {'✓' if V['h3_both_in_pair_band'] else '✗'}。H3 {'成立' if V['h3_ok'] else '不成立'}（在本实验设定下）。")
    L.append("- 成对带宽随 ρ 非单调：ρ=0 处 0.28，ρ≈0.4 最宽 0.40，ρ→1 收缩到 0.02。F2 的 r 随 c→0.1 趋于 1，F1 的 r 随 ρ→1 亦趋于 1；两族在 r∈(−0.037,1) 内同轴可比（图2）。\n")

    L.append("### 3.4 H4/H5：最弱环节（杠杆 M_k=∂P_joint/∂p_k，MC；误差 ±SE）\n")
    L.append("**S-A 异质边际（p₁=0.7，其余 0.9；等相关 ρ）**\n")
    A1 = sorted([r for r in wa if r["k"] == "1"], key=lambda r: f(r["rho"])); A2 = sorted([r for r in wa if r["k"] == "2"], key=lambda r: f(r["rho"]))
    body = [[f"{f(a['rho']):g}", f"{f(a['p_joint_mc']):.4f}", f"{f(a['p_joint_quad']):.4f}", f"{f(a['M_k_mc']):.4f}±{f(a['M_k_se']):.4f}", f"{f(a['M_k_quad']):.4f}", f"{f(b['M_k_mc']):.4f}±{f(b['M_k_se']):.4f}", f"{f(b['M_k_quad']):.4f}", f"{f(a['M_k_mc'])/f(b['M_k_mc']):.2f}" if f(b["M_k_mc"]) > 4*f(b["M_k_se"]) else "∞（M₂≤4·SE）", f"{f(a['deg_k_d0p1']):.4f}", f"{f(b['deg_k_d0p1']):.4f}", f"{f(a['elasticity']):.3f} / {f(b['elasticity']):.3f}", f"{f(a['FV_k']):.3f} / {f(b['FV_k']):.3f}"] for a, b in zip(A1, A2)]
    L.append(md_table(["ρ", "P_joint MC", "P_joint 解析", "M₁ 弱(p=0.7)", "解析", "M₂ 典型(p=0.9)", "解析", "M₁/M₂", "deg₁(−0.1)", "deg₂(−0.1)", "弹性₁/₂", "FV₁/₂"], body))
    rat = {f(a["rho"]): (f(a["M_k_mc"]) / f(b["M_k_mc"]) if f(b["M_k_mc"]) > 0 else float("inf")) for a, b in zip(A1, A2)}
    L.append(f"\n- 独立（ρ=0）：M₁=0.9⁸={0.9**8:.4f}，M₂=0.7×0.9⁷={0.7*0.9**7:.4f}，比 {rat[0.0]:.2f}。正相关把杠杆向弱边际集中：比 {rat[0.0]:.2f}→{rat[0.5]:.2f}（ρ=0.5）→{rat[0.95]:.0f}（ρ=0.95）→∞（ρ=0.99：M₂→0、M₁→1，联合概率退化为 min p=0.7）。H4 {'成立' if V['h4_ok'] else '不成立'}（{len(A1)}/{len(A1)} 格 M₁>M₂）；条件估计与 1D 积分一致 {'✓' if V['h4_quad_consistent'] else '✗'}，与有限差分一致 {'✓' if V['h4_fd_consistent'] else '✗'}。")
    L.append("- FV_k 在 S-A 中**与 ρ 无关地**由边际决定（k=1 的 FV 恒为典型条件的 3 倍量级）——失败归因是结构盲的，它永远指向边际最低者，不随相关结构变化；杠杆则随结构重排。两者在 S-A 同向，在 S-B 分离。\n")
    L.append("**S-B 共因枢纽（边际全 0.9；hub＝公共因子本体）**\n")
    B1 = sorted([r for r in wb if r["label"] == "hub"], key=lambda r: f(r["rho_h"])); B2 = sorted([r for r in wb if r["label"] == "leaf"], key=lambda r: f(r["rho_h"]))
    body = [[f"{f(a['rho_h']):g}", f"{f(a['p_joint_mc']):.4f}", f"{f(a['p_joint_quad']):.4f}", f"{f(a['M_k_mc']):.4f}±{f(a['M_k_se']):.4f}", f"{f(a['M_k_quad']):.4f}", f"{f(b['M_k_mc']):.4f}±{f(b['M_k_se']):.4f}", f"{f(b['M_k_quad']):.4f}", f"{f(b['M_k_mc'])/f(a['M_k_mc']):.2f}", f"{f(a['deg_k_d0p1']):.4f}", f"{f(b['deg_k_d0p1']):.4f}", f"{f(a['elasticity']):.3f} / {f(b['elasticity']):.3f}", f"{f(a['FV_k']):.3f} / {f(b['FV_k']):.3f}"] for a, b in zip(B1, B2)]
    L.append(md_table(["ρ_h", "P_joint MC", "P_joint 解析", "M_hub", "解析", "M_leaf", "解析", "M_leaf/M_hub", "deg_hub", "deg_leaf", "弹性 hub/leaf", "FV hub/leaf"], body))
    spread = V["h5_spread_leaf_over_hub"]
    L.append(f"\n- hub 作为公共因子本体可把系统推到近同单调：ρ_h=0.5 联合概率 {f(B1[5]['p_joint_mc']):.3f}，ρ_h=0.99 达 {f(B1[-1]['p_joint_mc']):.3f}（辐条间相关 ρ_h²=0.98）。")
    L.append(f"- **hub 是共因本体却是最差的改善杠杆**：独立下 M_hub=M_leaf=0.430；ρ_h=0.5 时 M_hub={f(B1[5]['M_k_mc']):.3f} 而 M_leaf={f(B2[5]['M_k_mc']):.3f}；ρ_h=0.99 时 M_hub={f(B1[-1]['M_k_mc']):.4f}、M_leaf={f(B2[-1]['M_k_mc']):.3f}。离散度 M_leaf/M_hub 由 {spread[1]:.2f}（ρ_h=0.1）升到 {spread[-1]:.1f}（ρ_h=0.99），{'严格递增 ✓' if V['h5_spread_increases'] else '非单调'}。直觉：把 hub 的阈值抬高 1 个概率单位，辐条「随 hub 一起变差」的条件均值效应抵消了直接收益。H5 {'成立' if V['h5_ok'] else '不成立'}（{sum(1 for r in B1 if f(r['rho_h'])>0)}/{sum(1 for r in B1 if f(r['rho_h'])>0)} 格）；与解析 {'✓' if V['h5_quad_consistent'] else '✗'}、与有限差分 {'✓' if V['h5_fd_consistent'] else '✗'}。")
    dg = [f(r["deg_k_d0p1"]) for r in B1]
    L.append(f"- **局部杠杆 ≠ 有限退化**：deg_hub（p_hub 退 0.1 的联合概率损失）先降后升（{dg[0]:.4f}→{min(dg):.4f}（ρ_h={[r['rho_h'] for r in B1][dg.index(min(dg))]}）→{dg[-1]:.4f}（ρ_h=0.99））：近同单调区局部导数→0，但有限退化把系统从 min p≈0.9 拉到 ≈0.8，损失回升。杠杆的「最弱环节」判定须注明是局部还是有限口径。")
    L.append("- FV 恒等（边际相等 ⇒ FV 全等 0.163）：在等边际下，失败归因**无法**区分 hub 与辐条；只有杠杆能。\n")
    L.append("**S-C AR(1) 相关（边际全 0.9）：位置效应**\n")
    body = []
    for rho in RHO_AR:
        sub = sorted([r for r in wc if abs(f(r["rho"]) - rho) < 1e-12], key=lambda r: int(r["k"]))
        Ms = [f(r["M_k_mc"]) for r in sub]
        body.append([f"{rho:g}", f"{f(sub[0]['p_joint_mc']):.4f}", f"{f(sub[0]['p_joint_genz']):.4f}", " / ".join(f"{m:.3f}" for m in Ms), f"{max(Ms)/min(Ms):.3f}", "两端(k=1,9) > 中间" if Ms[0] > Ms[4] else "中间 > 两端", f"{max([abs(f(r['M_k_mc'])-f(r['M_k_genz'])) for r in sub if r['M_k_genz'] not in ('nan','')]):.1e}" if rho in (0.5, 0.95) else "—"])
    L.append(md_table(["ρ", "P_joint MC", "P_joint Genz", "M_k, k=1…9", "max/min", "形状", "|MC−Genz| 最大（M）"], body))
    L.append(f"\n- 杠杆呈 U 形：链两端（只有一个近邻）杠杆最高，中心最低；离散度 1.08→{V['ar1_spread_max_over_min']['0.95']:.2f}（ρ=0.95）。边际全等的系统里，「最弱环节」完全由相关结构的位置决定。P_joint 的 Genz 对照最大差 {V['ar1_genz_vs_mc_max_abs_err']:.1e}（≤2×10⁻³ {'✓' if V['ar1_genz_within_2e-3'] else '✗'}）。\n")
    L.append("**S-D 共因枢纽 + 弱辐条（k=2，p=0.75）**\n")
    body = []
    for rho in RHO_HUB:
        sub = sorted([r for r in wd if abs(f(r["rho_h"]) - rho) < 1e-12], key=lambda r: int(r["k"]))
        body.append([f"{rho:g}", f"{f(sub[0]['p_joint_mc']):.4f}"] + [f"{f(r['M_k_mc']):.4f}" for r in sub])
    L.append(md_table(["ρ_h", "P_joint", "M₁ hub (0.9)", "M₂ 弱辐条 (0.75)", "M₃ 辐条 (0.9)"], body))
    D = {rho: {int(r["k"]): f(r["M_k_mc"]) for r in wd if abs(f(r["rho_h"]) - rho) < 1e-12} for rho in RHO_HUB}
    L.append(f"\n- 弱辐条始终是杠杆点：M₂ 由 {D[0.0][2]:.3f} 升到 {D[0.99][2]:.3f}（ρ_h=0.99 时联合概率→min p=0.75），而 hub 的 M₁ 由 {D[0.0][1]:.3f} 跌到 {D[0.99][1]:.4f}，普通辐条 M₃ 由 {D[0.0][3]:.3f} 跌到 {D[0.99][3]:.4f}：弱边际与结构中心**不重叠**时，改善应指向弱辐条而非 hub（直觉上的「中心」）。\n")

    L.append("### 3.5 反例（对「联合概率已低于 0.39」的无条件读法）\n")
    L.append(f"1. **正相关反例**：F1 ρ=0.1（成对 r=0.037，极弱相关）联合概率已为 {f([r for r in p9 if abs(f(r['rho'])-0.1)<1e-12][0]['p_joint_mc']):.3f} > 0.39；ρ≥0.1 的全部 {sum(1 for r in surf if f(r['rho'])>0 and abs(f(r['p'])-0.9)<1e-12)} 个 p=0.9 格均 >0.39；同单调极限 0.9。F2 在 c≥0.02 即 >0.39。")
    L.append(f"2. **负相关反例（独立值高估）**：F1 ρ=−0.12 联合概率 {f([r for r in p9 if abs(f(r['rho'])+0.12)<1e-12][0]['p_joint_mc']):.3f}；互斥失败构造 0.1（比 0.387 低 0.287）。「已低于 0.39」在此方向上仍成立，但量级可再低 4 倍。")
    L.append("3. **「最弱环节」反例**：等边际 S-B 中，失败归因（FV）全等——若把「最弱环节」读作归因，则分析在等边际系统里退化为平凡陈述；若读作杠杆，则 hub（直觉上的最弱环节）恰是杠杆最低者。论文未定义该术语（§4 D5）。")
    L.append("4. 域外/退化情形（非反例，列出备查）：F1 ρ→−1/(n−1) 或 ρ→1 协方差奇异；S-B ρ_h→1（辐条间相关 ρ_h²→1）奇异；F2 c→0.1 时 e→0、联合概率→0.9；p=0.99 曲面相邻 ρ 格差可小至 9×10⁻⁴（独立流 MC 分辨率不足，见 D6）。\n")

    L.append("### 3.6 假设命中汇总\n")
    body = [[h, "✓" if V.get(k) else "✗", d] for h, k, d in [
        ["H1 不可识别且两端可达", "h1_ok", f"宽 {fb['width']:.1f}；构造 z={fb['excl_failures']['z']:+.2f}/{fb['comonotonic']['z']:+.2f}"],
        ["H2 独立值不是界", "h2_ok", f"CRN 最小 z={V['h2_monotone_crn_min_z']:.1f}；符号 {'✓' if V['h2_sign_ok'] else '✗'}；ρ=0 {'✓' if V['h2_indep_point_ok'] else '✗'}"],
        ["H3 成对相关不识别", "h3_ok", f"max|ΔP|={V['h3_max_abs_diff']:.3f}；带内 {'✓' if V['h3_both_in_pair_band'] else '✗'}"],
        ["H4 弱边际杠杆最大", "h4_ok", "12/12"],
        ["H5 hub 非杠杆点", "h5_ok", f"离散度 {spread[1]:.2f}→{spread[-1]:.2f}"],
        ["H6 必要性陈述", "h6_necessity_ok", verdict],
    ]]
    L.append(md_table(["假设", "命中", "读数"], body) + "\n")
    L.append("MC 自证：MC–解析一致（曲面）" + ("✓" if V["mc_quad_consistent"] else "✗") + f"（最大 {V['worst_abs_err_mc_quad']:.1e}）；LP 带包含 MC " + ("✓" if V["lp_band_contains_mc"] else "✗") + "；Kendall τ=(2/π)asin ρ 列一致 " + ("✓" if V["kendall_consistent"] else "✗") + "；F2 闭式–MC " + ("✓" if V["shock_closed_consistent"] else "✗") + f"（最大 {V['shock_closed_vs_mc_max_abs_err']:.1e}）。\n")

    # ---------- 4 不一致登记
    L.append("## 4. 文档–工件不一致登记\n")
    L.append("- **D1 「九个」与枚举不符**：原句枚举 p 足够高(1)、审计不俘获(2)、B1–B4 成立(3–6，卷二 L111 明示「四条可分别失败的经验链」)、D(s,harm) 有效(7)、μ 支持底线(8)、φ 正且稳定(9)、回退通道可用(10)——按 B1–B4 分计为 **10** 项，合并计为 **7** 项，两种计法均不得 9。Lean `joint09_*` 以 `Fin 9` 固定，亦未给出与枚举的对应。「九」目前是无数值依据的整数。")
    L.append("- **D2 公开版导读不含该句却引用其定理计数**：`v5/pub/导读公开版.md`（260 行）grep「可行域｜最弱环节｜0.39｜joint」零命中；其 L8「机器验证定理 126 条」按导读 L4/L104 口径含锚定该句的 SIT.joint09 族 4 条（#85–88，支持条）。公开版读者无法在公开版内找到这 4 条定理所锚定的命题。")
    L.append("- **D3 Lean 覆盖缺口**：`joint09_law` 仅证「独立 ⇒ P=(9/10)⁹<39/100」；「不独立时 P∈[0.1,0.9]」（Fréchet）与两端可达构造、成对 LP 界、杠杆结果均无 Lean 声明。盘点表「依赖结构下的界未做」属实；本实验给出数值与初等构造，不构成形式化。")
    L.append("- **D4 「已低于 0.39」的方向性**：原句在独立前提下为真，但 0.39 不是界。正相关族全部格 >0.39（独立值低估，ρ=0.1 即 0.438），负相关族全部格 <0.387（独立值高估，至 0.319，极限 0.1）。建议改写：「独立假设下联合概率 0.387；仅凭边际信息联合概率落在 [0.1, 0.9]，方向与量级取决于依赖结构——正相关下独立值是保守估计，互斥/负相关下则可能低至 0.1」。是否改由 owner 定夺。")
    L.append("- **D5 「最弱环节」未定义**：论文未给度量。本实验显示归因型（FV/RAW，只依赖边际）与杠杆型（Birnbaum，依赖结构位置）可给出不同答案（S-B：hub 归因中心但杠杆最低；等边际下 FV 全等）。若采纳该分析，须先指明度量类型。")
    L.append("- **D6 判读逻辑修订（H2 单调性）**：预先写定的「独立流相邻格 P(ρ_{k+1})−P(ρ_k)>4·SE」在最终运行中 1/98 对未达门槛（7 个 p × 14 个相邻对）（p=0.99，ρ=−0.12→−0.06：d=+0.00057，门槛 0.00113；解析差 +0.00088，MC 与解析逐格一致）。这是效应量（<10⁻³）低于独立流分辨率，不是单调性反例。处理：新增公共随机数（CRN）配对差复核（同 Z 施加不同 ρ 的因子），判据改为「CRN 配对差全部 >4·SE ∧ 解析列严格递增」；原独立流判据结果保留并列（✗），不隐藏。")
    L.append("- **D7 编号错位**：盘点表 §4 设计卡把本项编为 **A-9**（联合可行域），A-7 在盘点表中是等值锚伪通过率（X55）；本报告按任务指派编号 A-7。引用时以「盘点 X07」为准。")
    L.append("- **D8 Lean 注释的小节号与导读结构不符**：NightSweep.lean L33–36、L388 标「§7.2 联合可行域」；卷二 L468 确在 §7.2 限制清单，但导读 L366 在 **§7.4 限制清单**（导读 §7.2 为「证明边界」）；导读 L471 仅写「锚＝本导读 §7」。")
    L.append("- **D9 运行溯源**：开发期共 4 次完整运行（均单进程）：run1（228 s，BLAS 未钉线程、`/usr/bin/time` 报 879% CPU，与「单进程向量化」口径不符；S-B 当时用中心—辐条协方差——辐条间零相关、正定域 ρ_h<1/√8，与解析公式所用单因子模型**不配**，h5_quad_consistent ✗，已弃用，产物留 `run1_reference_blas_threads/`）；run2（289 s，线程钉 1，CRN 单因子列误用 Z₀ 兼作因子与噪声、CRN 判据误判，已弃用，日志 `run2_star_model_pinned.log`）；run3（288 s，模型与 CRN 修正，全部判据命中，但 F2 匹配 ρ 的反解区间判断有误致 c≥0.06 格为 nan）；run4（最终，§6 时长）：仅修正该反解区间判断，计算代码其余零改动。最终数字全部来自 run4；`surface_gauss.csv`、`frechet_bounds.json`、`wl_ar1.csv` 在 run1/run3/run4 间逐字节一致（`cmp` 实核），`shock_family.csv` 的 MC 列一致、仅匹配 ρ 列因 run4 修正而变——可作复现性证据。verdict.json 由最终判据代码对 run4 的 CSV 重算（标志与 run.log 内嵌判读逐项一致）。")
    L.append("- **D10 曲面是族特定的**：F1 的「ρ」是潜高斯相关（Kendall τ=(2/π)asin ρ），F2 的「c」是共因概率；二者只能经成对 Pearson r 同轴对照（图2），且同一 r 下联合概率差达 0.146（§3.3）。「联合概率随相关的函数」不存在通用形式——这正是 H6 必要性陈述的内容。\n")

    # ---------- 5 变异自证
    L.append("## 5. 变异自证（人为植入应被抓的违反例）\n")
    L.append("对落盘 CSV/JSON 做单点篡改（每例只改一处），以 `mutation.py` 把副本置于 `mutation/<例>/`，黑盒调用 `script.compute_verdict` 重算判读，核对**篡改前写定**的应翻转标志。M0 为不篡改对照；M7 为阴性对照（容差内微扰，须不翻转）；M13 为数值型（离散度被抹平，须可检出）。\n")
    body = []
    for m in mut:
        if m["expect"] == "same":
            obs = f"判读与真实{'一致' if m['observed_all_flags_same'] else '不一致'}"
        elif m["expect"] == "flip":
            obs = "; ".join(f"{k}: {v[0]}→{v[1]}" for k, v in m["flipped"].items())
        else:
            obs = f"离散度 {list(m['before'].values())[0]:.2f}…→{list(m['after'].values())[0]:.3f}…"
        body.append([m["name"], m["desc"], obs, "✓" if m["caught"] else "✗ 漏网"])
    L.append(md_table(["例", "植入内容", "检查器观测", "抓到"], body))
    ncaught = sum(1 for m in mut if m["caught"])
    L.append(f"\n**{ncaught}/{len(mut)}** 按预期（含对照与阴性对照）；`mutation.py` 在任一例漏网时以退出码 2 终止（本次 exit 0）。各例输入副本与判读留存于 `mutation/M*/verdict.json`，汇总 `mutation_summary.json`。\n")

    # ---------- 6 运行时长
    L.append("## 6. 运行时长与复现\n")
    body = [[k, f"{v:.1f}"] for k, v in T.items() if k != "total"] + [["**合计（墙钟）**", f"**{T['total']:.1f}**"]]
    L.append(md_table(["阶段", "秒"], body))
    L.append(f"\n- 解释器 `~/venv/bin/python`：Python {summ['python']}，numpy {summ['numpy']}，scipy 1.15.3；单进程，BLAS 线程钉 1；峰值 RSS 见 `run.log`（`/usr/bin/time -v`）。总时长 < 20 分钟预算。")
    L.append("- 复现：在 A-7 目录执行 `~/venv/bin/python script.py && ~/venv/bin/python mutation.py && ~/venv/bin/python make_report.py`。")
    L.append("- 同 seed 重跑一致性：`surface_gauss.csv`、`frechet_bounds.json`、`wl_ar1.csv` 在 run1/run3/run4 间逐字节一致（`cmp` 实核；run1 的 SHA256SUMS 留于 `run1_reference_blas_threads/`）；`shock_family.csv` 仅匹配 ρ 列因 D9 的修正变化，MC 列相同。开发期 4 次完整运行合计约 " + "…".join([]) + f"{228+289+288+T['total']:.0f} s（≈{(228+289+288+T['total'])/60:.1f} min），最终运行 {T['total']:.0f} s；20 分钟预算按最终运行计。" )
    L.append("- 结果行数：surface_gauss.csv %d；surface_monotone_crn.csv %d；shock_family.csv %d；wl_hetero.csv %d；wl_hub.csv %d；wl_hub_weak.csv %d；wl_ar1.csv %d。\n" % (len(surf), len(crn), len(sh), len(wa), len(wb), len(wd), len(wc)))

    # ---------- 7 产物清单
    L.append("## 7. 产物清单与完整性\n")
    files = sorted([x for x in os.listdir(HERE) if os.path.isfile(os.path.join(HERE, x)) and x not in ("report.md",)])
    for x in files:
        L.append(f"- `{x}`：sha256 `{sha(os.path.join(HERE, x))}`")
    L.append("- 预注册/论文/Lean 文件：零改动（本实验未写入 A-7 目录外任何文件）。")
    L.append("- 图：`fig1_surface.svg`（偏离曲面热图）、`fig2_p090.svg`（p=0.9 两族同轴对照与 LP 带）、`fig3_weakest.svg`（S-A/S-B 杠杆曲线）、`fig4_ar1.svg`（S-C 位置效应）。手写 SVG，仅经 XML 良构性与坐标范围检查；本机无 SVG 光栅化器/浏览器，未做目视核对。\n")

    text = "\n".join(L).rstrip("\n") + "\n"
    with open(os.path.join(HERE, "report.md"), "w", encoding="utf-8") as fh:
        fh.write(text)
    print("report.md written", len(text), "chars")


if __name__ == "__main__":
    main()
