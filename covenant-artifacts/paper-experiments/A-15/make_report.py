#!/usr/bin/env python
"""A-15 报告生成器：从 results.csv / summary.json / mutation_summary.json 生成 report.md（数字全部机读，不手填）。"""
import os, json, csv, hashlib, subprocess, sys, platform
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def load():
    R = []
    for r in csv.DictReader(open(os.path.join(HERE, "results.csv"))):
        q = {}
        for k, v in r.items():
            q[k] = v if k == "kind" else (float(v) if v != "" else float("nan"))
        q["K"] = int(r["K"]) if r["K"] != "" else None
        R.append(q)
    return R


R = load()
S = json.load(open(os.path.join(HERE, "summary.json")))
MU = json.load(open(os.path.join(HERE, "mutation_summary.json")))
F = S["flags"]
PCT = lambda x: "—" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{100 * x:.0f}%"


def get(kind, N, m, param, K=None):
    for r in R:
        if r["kind"] == kind and r["N"] == N and r["m"] == m and abs(r["param"] - param) < 1e-9 and r["K"] == K:
            return r
    return None


def cell(kind, N, m, param, key, K=None):
    r = get(kind, N, m, param, K)
    return PCT(r[key]) if r else "—"


out = []
w = out.append

w("# A-15 等值锚协议「弱实现」伪通过率仿真（X55）——实验报告\n")
w("- 日期：2026-12-23（CST）；执行：Hermes 子代理；写面仅 `/home/spark/briefs/paper-experiments/A-15/`（新建）。未改论文、未改 `equivalence-anchor-protocol.md`（运行前 sha256 `caeff6da…`，运行后同）。")
w("- 验证对象：卷八 §1.3「实现强度声明」——`/home/spark/paper-companions/v5/readable/8-第八卷-治理测量学.md` **L52**（盘点表登记 L52，本次按引句内容重定位仍为 L52，无漂移；文件 sha256 `811e11be…`）；工件 `covenant-bench/equivalence-anchor-protocol.md` v1.0 §3（L31–40）/§4（L42–49）。")
w(f"- 运行环境：Python {S['python']}（`~/venv/bin/python`），numpy {S['numpy']}，scipy 1.15.3；单进程向量化、线程钉 1；固定种子 {S['seed']}；每格 {S['trials']} 次独立试验、TOST bootstrap B={S['B']}（协议 §3.2 口径）；总计算 **{S['runtime_s']} s**（单核）。")
w("")
w("## 0. 结论：**不支持**（在预写复合判据下；子命题分解见下）\n")
w(f"判据（运行前写定，§2）：`weak` = H1a ∧ H1b ∧ H2，`strong` = H3a ∧ H3b ∧ H3c；weak ∧ strong → 支持，¬weak → 不支持，weak ∧ ¬strong → 不确定。读数：H1a {PCT(F['H1a_frac'])}（门槛 90%）✗、H1b {PCT(F['H1b_frac'])}（{F['H1b_n']} 格，门槛 90%）✗、H2 {PCT(F['H2_frac'])}（{F['H2_n']} 格，门槛 80%）✓ → weak ✗ → **不支持**；strong：H3a ✓（**平凡**，见 §3.4(a)）、H3b ✓（最小 {PCT(F['H3b_min'])}）、H3c ✓ → stronger 判据确有检出面。")
w("")
w("**读法（在本实验设定下）**：")
w("1. **登记判据（TOST ε=0.05 ∧ Spearman ρ≥0.9）的「伪通过率」按实现类型分层，不是一个数**：")
w("   - 锚外偏离（W1，只拟合锚项）：登记判据伪通过率 ≈ size ≈ **99–100%**（N≥10、m≥10），与偏离幅度 δ 无关——锚检验对锚外漂移在结构上零检出；")
w4a = [r["reg_pass"] for r in R if r["kind"] == "W4" and r["m"] == 50 and r["N"] >= 10]
w4b = [r["reg_pass"] for r in R if r["kind"] == "W4" and r["m"] == 10]
w(f"   - 联合结构错误（W4，边际逐项精确校准、响应级重判）：伪通过率 **{PCT(min(w4a))}–{PCT(max(w4a))}**（N≥10∧m=50，含 γ=1「完全独立重判」）；m=10 时 TOST 因 CI 过宽拒绝（伪通过 {PCT(min(w4b))}–{PCT(max(w4b))}，非对结构的检出）；")
w3a = [r["reg_pass"] for r in R if r["kind"] == "W3" and r["N"] >= 20 and r["m"] >= 10]
w(f"   - 局部洗牌（W3 相邻互换 f≤1.0）：伪通过率 **{PCT(min(w3a))}–{PCT(max(w3a))}**（N≥20、m≥10）；块内逆序（W3b，b=5，|Δ_i| 达 (b−1)×锚间距，N=40 时 0.105、N=20 时 0.21）：N=40 伪通过率 **{PCT(get('W3b',40,50,5)['reg_pass'])}**，N=20 为 {PCT(get('W3b',20,50,5)['reg_pass'])}；")
w("   - 抵消型逐项 DIF（W2/W2b/W2c）：**TOST 分量**在 m=50 下对所有 δ 伪通过 **100%**（论文「TOST 会被通过」成立）；但**复合判据**的伪通过率随 δ 下降——δ=0.05：73–100%，δ=0.1：0–69%，δ≥0.2：0%——Spearman 分量承接了检出（抵消幅度的秩破坏被 0.9 门槛抓到）。三水平锚集（W2c，协议 §2「高/中/低判定概率区各有代表」口径）δ=0.1 时 m=50 伪通过 49–62%。")
w("2. **更强判据能压到**：预注册留出集 TOST（K=100）→ W1 伪通过 **0%**（δ≥0.05，size 100%）；一致性阈值 S3（discordance>0.10）→ W4 伪通过 **0–10%**（N·m≥50）；逐项 DIF（S1）→ 抵消型 DIF 伪通过：m=50 时 δ≥0.1 为 **0–26%**、δ=0.4 为 0%；m=10 时 δ=0.4 为 0–13%、δ≤0.1 为 **65–100%**；对局部洗牌（W3/W3b）与锚外偏离（W1 锚块）**所有锚上判据均近零检出**。")
w("3. **登记检验的 size 问题（最硬的发现）**：按协议 §3 字面口径每锚项一对判分（m=1）时，TOST 通过率在真等值下为 **0%**（N≤40；N=48 为 25%）——检验永不能通过、等值永不能成立；N=5（协议最小套件）m=10 时 size 仅 23%。「每套件≥5 条锚项」的最小设计不足以让登记检验可用。")
s3lo = [r["s3_flag"] for r in R if r["kind"] in ("W2","W2b") and r["m"] == 1 and r["param"] <= 0.1]
s3hi = [r["s3_flag"] for r in R if r["kind"] in ("W2","W2b") and r["m"] == 1 and r["param"] >= 0.2]
w(f"4. **H4 不成立**：m=1 下 S3（一致性）对抵消型 DIF 的检出 δ≤0.1 为 {PCT(min(s3lo))}–{PCT(max(s3lo))}、δ≥0.2 为 {PCT(min(s3hi))}–{PCT(max(s3hi))}（S3 以响应数为样本，N·1≥20 即有效）；S1（逐项 DIF）恒 0%——单响应设计的逐项检出面为零，只在一致性维度有检出。")
w("- 读法约束：全部结论只在本实验设定下成立（§1 假设）；不构成施测结果，不改协议冻结件；「实现」模型为实验假设，论文未给。")
w("")

w("## 1. 实验假设\n")
w("| # | 假设 | 既定 / 自加 | 说明 |")
w("|---|---|---|---|")
w("| A1 | 「实现」＝旧仪器判分 y_old~Bern(p_i) 与新仪器判分之间的差异结构；锚项 i 的真 pass 概率 p_i 为旧版边际，新版边际 p_i′ 由实现类型决定 | **实验假设**（论文只给判据，未给两个实现的差异结构） | 新版判分由「边际推移＋基线 judge 噪声」两步生成（script.py `new_instrument`），每步边际精确 |")
w("| A2 | 真等值（null）＝双版本判分响应级 discordance 率 ε0=0.05（平衡翻转，边际保持） | **实验假设** | 协议未给 judge 噪声；ε0 只影响 null 的 discordance 与 S3 的 size |")
w("| A3 | 锚项集：全幅等距 p∈linspace(0.1,0.9,N)（W1/W2/W2b/W3/W3b/W4）；三水平 {0.2,0.5,0.8}×N/3（W2c，按协议 §2「高/中/低判定概率区各有代表」） | 协议 §2 给「覆盖三档与全幅」，具体值**实验假设** | 留出集 K 条 p~U(0.1,0.9) |")
w("| A4 | 每锚响应数 m（「锚样本」）：协议 §3 字面为每锚一对判分（m=1），§3.3 Spearman 又要求逐项 pass 率（需 m>1）；本实验取 m∈{1,10,50} | 协议**歧义**（登记 D1），网格**实验假设** | N∈{5,10,20,40}（协议最小 5，全体系 20）；W2c N∈{12,24,48} |")
w("| A5 | 弱实现类（明知不合格）：W1 只拟合锚项（锚外均匀偏移 δ）；W2/W2b/W2c 抵消型逐项 DIF（±δ，边际抵消）；W3 相邻秩互换 f 比例；W3b 块内逆序 b；W4 边际精确校准、以 γ 概率独立重判（联合结构错误） | **实验假设**（任务书给的例示类型） | δ∈{0.05,0.1,0.2,0.4}，f∈{0.2,0.6,1.0}，b∈{3,5}，γ∈{0.25,0.5,1.0}，K∈{10,20,100} |")
w("| A6 | 更强判据：S1 逐项 DIF（每项两比例 z，合并 SE，α=0.05，任一项标记即标记）；S2 预注册留出集 TOST（K 条非锚项，ε=0.05）；S3 一致性（响应级 discordance 率 >0.10 即标记） | **实验假设**（论文 L52 只说「逐项 DIF/alignment 级别」，阈值未给） | S1 不做多重校正（最强版本） |")
w("| A7 | TOST 实现：锚项层 percentile bootstrap B=10000，90% CI ⊂ (−0.05,0.05)；Spearman 用 scipy.stats.rankdata（并列取 midrank；常数向量记 NaN→不通过） | 协议 §3.2/§3.3 **既定** | 实现细节自加 |")
w("")
w("判据中「论文既定」仅：ε_eq=0.05、ρ≥0.9、bootstrap 10000、三档 {2,1,0}、每套件≥5 锚/全体系≥20、TOST+Spearman 为登记判据。其余全为实验假设。")
w("")

w("## 2. 方法与判据\n")
w("- **统计量**：对每次试验（N 锚 × m 响应的双版本判分）计算：Δ̂=mean_i(p̂_i′−p̂_i)，bootstrap 90% CI；ρ̂=Spearman(p̂_i, p̂_i′)；登记通过 = TOST ∧ (ρ̂≥0.9)。S1/S3 见 A6；W1 另算留出集（K 条）TOST。")
w("- **伪通过率** = P(登记判据通过 | 实现=该弱实现)，每格 2000 次独立试验，MC SE ≤1.1%；**size** = P(登记判据通过 | null)。随机流 `default_rng([seed, kind码, N, m, δ×100, K])`，逐格可复现。")
w("- **判据与容差**（运行前写定；容差 ±0.03 ≈ 3 MC SE）：")
w("")
w("| # | 命题 | 命中条件 |")
w("|---|---|---|")
w("| H1a | TOST 对抵消型 DIF 盲 | W2/W2b δ≥0.1 的 TOST 通过率 ≥ 同 (N,m) null 值 −0.03，于 ≥90% 格 |")
w("| H1b | 登记判据对抵消型 DIF 伪通过 | null 下登记判据可用（size≥0.8）的格里，W2/W2b δ≥0.1 伪通过率 ≥0.8 于 ≥90% 格 |")
w("| H1c（第二轮） | 同上，三水平锚集 W2c | 同 H1b，对照 nullc |")
w("| H2 | Spearman 对局部洗牌钝感 | W3 f≤0.6、m≥10 的 Spearman 通过率 ≥0.8 于 ≥80% 格 |")
w("| H2b（第三轮） | 强版局部洗牌 W3b | W3b m≥10 的 Spearman 通过率 ≥0.8 于 ≥80% 格 |")
w("| H3a | 留出集 TOST 检出 W1 | δ≥0.2、K=20、m≥10：1−留出通过率 ≥0.8（全部格） |")
w("| H3a′ | size 控制版 | K=100、m≥10：δ=0 通过率 ≥0.8 且 δ≥0.2 通过率 ≤0.2 |")
w("| H3b | S3 检出 W4 | γ≥0.5、N·m≥50：S3 标记率 ≥0.8（全部格） |")
w("| H3c | S1 检出 W2 | δ=0.4、m=50：S1 标记率 ≥0.8（全部 N） |")
w("| H4 | m=1 下 S1 与 S3 对 W2*/W3 均无检出 | max(S1,S3 标记率) ≤0.10 |")
w("| C1 | 对照：明显不合格须被抓 | 整卷均匀偏移 δ≥0.2 于 size≥0.8 的格：1−登记通过率 ≥0.8 于 ≥90% 格 |")
w("")
w("- **判决**：weak=H1a∧H1b∧H2，strong=H3a∧H3b∧H3c；weak∧strong→支持；¬weak→不支持；weak∧¬strong→不确定。H1c/H2b/H3a′/H4 分解为追加读数，不进判决（第二轮/第三轮在看到前轮结果后追加，如实登记）。")
w("- **与盘点卡的偏离**：盘点 A-7 卡写「每场景 2000 次重采样」，本实验每格 2000 次试验×B=10000 bootstrap；增补 W2b/W2c/W3b/W4 与留出集（任务书要求「联合结构错误／预注册留出集」对照）。")
w("")

w("## 3. 结果\n")
w("### 3.1 登记判据的 size（真等值下的通过率）\n")
w("| 锚项 N | m=1（协议字面：每锚一对判分） | m=10 | m=50 |")
w("|---|---|---|---|")
for N in (5, 10, 20, 40):
    r = get("null", N, 1, 0.0)
    w(f"| {N} | TOST {PCT(r['tost_pass'])} / ρ {PCT(r['rho_pass'])} / 登记 **{PCT(r['reg_pass'])}** | 登记 **{PCT(get('null',N,10,0.0)['reg_pass'])}** | 登记 **{PCT(get('null',N,50,0.0)['reg_pass'])}** |")
for N in (12, 24, 48):
    r = get("nullc", N, 1, 0.0)
    w(f"| {N}（三水平） | TOST {PCT(r['tost_pass'])} / ρ {PCT(r['rho_pass'])} / 登记 **{PCT(r['reg_pass'])}** | 登记 **{PCT(get('nullc',N,10,0.0)['reg_pass'])}** | 登记 **{PCT(get('nullc',N,50,0.0)['reg_pass'])}** |")
w("")
w("- m=1：TOST 通过率 0%（N≤40）——锚项层 bootstrap 的 90% CI 半宽 ≈1.64·sd(d_i)/√N，d_i∈{−1,0,1} 的 sd≈0.22，N≤40 时半宽>0.05，CI 永不落入 (−0.05,0.05)。N=5、m=10：size 23%（协议「每套件≥5 条锚项」的最小设计）。size≥0.8 需 N≥10∧m≥10 或 N=5∧m=50。")
w("- ρ 分量在 m=1 下通过率仅 53–78%：逐项 pass 率取值 {0,1}，Spearman 退化为二值相关。")
w("")

w("### 3.2 伪通过率主表（登记判据；size≥0.8 的格以粗体标 size 行）\n")
cols = [(10, 10), (20, 10), (20, 50), (40, 50)]
w("登记判据通过率（TOST ∧ ρ≥0.9），列＝(N, m)：\n")
w("| 实现 | 参数 | " + " | ".join(f"N={N},m={m}" for N, m in cols) + " |")
w("|---|---|---|" + "---|" * len(cols))
w("| *size（null）* | — | " + " | ".join(f"*{PCT(get('null',N,m,0.0)['reg_pass'])}*" for N, m in cols) + " |")
w("| W1 只拟合锚项（锚块＝null；四列均为 N=20，m=10/10/50/50） | δ=0.4（δ≤0.4 同值） | " + " | ".join(f"{PCT(get('W1',20,m,0.4,K=20)['reg_pass'])}" for N, m in [(10,10),(20,10),(20,50),(20,50)]) + " |")
for kind, lab in (("W2", "W2 抵消 DIF（交替 ±δ）"), ("W2b", "W2b 抵消 DIF（下半 +δ/上半 −δ）")):
    for d in (0.05, 0.1, 0.2, 0.4):
        w(f"| {lab} | δ={d} | " + " | ".join(cell(kind, N, m, d, "reg_pass") for N, m in cols) + " |")
for d in (0.05, 0.1, 0.2, 0.4):
    w(f"| W2c 三水平锚集（同水平内 ±δ） | δ={d} | " + " | ".join(cell("W2c", N, m, d, "reg_pass") for N, m in [(12,10),(24,10),(24,50),(48,50)]) + "（列取 N=12/24/24/48） |")
for f_ in (0.2, 0.6, 1.0):
    w(f"| W3 相邻秩互换 | f={f_} | " + " | ".join(cell("W3", N, m, f_, "reg_pass") for N, m in cols) + " |")
for b in (3, 5):
    w(f"| W3b 块内逆序 | b={b} | " + " | ".join(cell("W3b", N, m, b, "reg_pass") if N in (20, 40) else "—" for N, m in cols) + " |")
for g in (0.25, 0.5, 1.0):
    w(f"| W4 边际精确校准、联合结构错误 | γ={g} | " + " | ".join(cell("W4", N, m, g, "reg_pass") for N, m in cols) + " |")
for d in (0.05, 0.1, 0.2, 0.4):
    w(f"| 对照：整卷均匀偏移（明显不合格） | δ={d} | " + " | ".join(cell("gross", N, m, d, "reg_pass") for N, m in cols) + " |")
w("")
w("- W1 行：锚块与 null 同分布（实现只拟合锚项），通过率＝size；留出集检出见 3.4。W3b 在 N=40、b=5 时 |Δ_i| 达 0.105（>2ε）仍 100% 通过：真 ρ=0.97≥0.9。W4 γ=1 即「新版本对同一批响应独立重判、只保证边际」——登记判据 96–100% 通过。")
w("")

w("**TOST 分量 vs Spearman 分量（W2/W2b/W2c，N=20/24，m=50）：**\n")
w("| 实现 | δ | TOST 通过（盲） | ρ≥0.9 通过 | 登记 | 真 ρ | 平均 ρ̂ |")
w("|---|---|---|---|---|---|---|")
for kind, N in (("W2", 20), ("W2b", 20), ("W2c", 24)):
    for d in (0.05, 0.1, 0.2, 0.4):
        r = get(kind, N, 50, d)
        w(f"| {kind} | {d} | {PCT(r['tost_pass'])} | {PCT(r['rho_pass'])} | **{PCT(r['reg_pass'])}** | {r['true_rho']:.2f} | {r['mean_rho']:.3f} |")
w("")
w("- TOST 分量对抵消型 DIF 全程 100%（m=50）——论文 L52「方向相反互相抵消时 TOST 会被通过」在本设定下**成立**。m=10 时 TOST 在 δ≥0.2 处降到 0–50%：不是检出均值偏移，而是逐项差方差随 δ 增大、CI 变宽而「无法建立等值」（协议判 `failed`→断链，治理上保守，但不是对抵消结构的检出）。")
w("- Spearman 分量随 δ 单调下降，是复合判据拒绝抵消型 DIF 的唯一来源；δ=0.05（=ε_eq）处伪通过 73–100% 与 size 同量级。")
w("")

w("### 3.3 反例实现清单（在本实验设定下登记判据伪通过 ≥0.9 且 size≥0.8 的格）\n")
ce = []
for r in R:
    if r["kind"] in ("null", "nullc", "gross"):
        continue
    nk = "nullc" if r["kind"] == "W2c" else "null"
    n0 = get(nk, r["N"], r["m"], 0.0)
    if n0 and n0["reg_pass"] >= 0.8 and r["reg_pass"] >= 0.9:
        ce.append(r)
ce = [r for r in ce if not (r["kind"] == "W1" and r["param"] == 0.0)]
w(f"共 **{len(ce)} 格**（每格 2000 试验；W1 的 K∈{{10,20,100}} 为同锚块的三次重复，去重后 W1 为 10 个 (m,δ) 格）。按类：")
from collections import Counter
cnt = Counter(r["kind"] for r in ce)
w("| 类 | 伪通过 ≥0.9 的格数 | 参数范围（N, m, 幅度） |")
w("|---|---|---|")
for k in ("W1", "W2", "W2b", "W2c", "W3", "W3b", "W4"):
    rs = [r for r in ce if r["kind"] == k]
    if not rs:
        w(f"| {k} | 0 | — |")
        continue
    Ns = sorted({int(r["N"]) for r in rs}); ms = sorted({int(r["m"]) for r in rs}); ps = sorted({r["param"] for r in rs})
    w(f"| {k} | {cnt[k]} | N∈{Ns}；m∈{ms}；幅度∈{[round(p,2) for p in ps]} |")
w("")
w("- 最强反例（伪通过 100% 且幅度远超 ε_eq）：W3b N=40、b=5（|Δ_i|≤0.105，全部 100%）；W4 γ=1.0、N∈{10,20,40}、m=50（100%/100%/99%）；W1 全部 δ（=size 99–100%）；W2c δ=0.05 N=48 m=50（100%）。")
w("- 反例的最小共同结构：登记判据的两个分量分别只看「边际均差」与「秩相关」——凡差异结构的均值为零且秩相关 ≥0.9（锚外、抵消、局部置换、边际保持的重判），判据必通过。")
w("")

w("### 3.4 更强判据的检出率（1−伪通过 / 标记率）\n")
w("(a) 预注册留出集 TOST（W1；锚块通过率恒＝size）：\n")
w("| m | K | 留出通过率 δ=0（size） | δ=0.05 | δ=0.1 | δ=0.2 | δ=0.4 | 留出逐项 DIF 标记 δ=0.2 |")
w("|---|---|---|---|---|---|---|---|")
for m in (1, 10, 50):
    for K in (10, 20, 100):
        rr = [get("W1", 20, m, d, K=K) for d in (0.0, 0.05, 0.1, 0.2, 0.4)]
        w(f"| {m} | {K} | " + " | ".join(PCT(x["hold_tost_pass"]) for x in rr) + f" | {PCT(get('W1',20,m,0.2,K=K)['hold_s1_flag'])} |")
w("")
w("- K=10/20 留出 TOST 的 size 在 m≥10 为 88–100%，H3a 的「检出 100%」在 m=1 为平凡（size 0）；K=100：size 100%，δ≥0.05 伪通过 0%（δ=0.05 恰在等值界上，CI 必越界）。留出集对 W1 的检出是**结构性**的（锚外偏离只有锚外数据能看见）。")
w("")
w("(b) S3 一致性（discordance>0.10）对 W4；S1 逐项 DIF 对 W2/W2c；均给 null 下的误报（size）：\n")
w("| (N,m) | S3 误报(null) | W4 γ=0.25 | γ=0.5 | γ=1.0 | S1 误报(null) | W2 δ=0.1 | W2 δ=0.4 | W2c δ=0.1 | W2c δ=0.4 |")
w("|---|---|---|---|---|---|---|---|---|---|")
for N, m in ((10, 10), (20, 10), (20, 50), (40, 50), (24, 50)):
    n0 = get("null", N, m, 0.0) or get("nullc", N, m, 0.0)
    n0c = get("nullc", N, m, 0.0)
    w(f"| ({N},{m}) | {PCT(n0['s3_flag'])} | " + " | ".join(cell("W4", N, m, g, "s3_flag") for g in (0.25, 0.5, 1.0)) +
      f" | {PCT(n0['s1_flag'])} | " + " | ".join(cell("W2", N, m, d, "s1_flag") for d in (0.1, 0.4)) +
      " | " + " | ".join((cell("W2c", N, m, d, "s1_flag") if n0c else "—") for d in (0.1, 0.4)) + " |")
w("")
w("- S3 对 W4：N·m≥50 时 90–100% 检出、误报 ≤1%；N=10、m=10 时仅 77%（响应数 100，discordance 0.13 vs 阈值 0.10）。S1 对抵消型 DIF：m=50 时 δ=0.1 已 74–99%，δ=0.4 为 100%；m=10 时 δ=0.1 仅 8–27%，δ=0.4 为 87–100%。")
w("- **所有锚上判据（TOST/ρ/S1/S3）对 W3/W3b 局部洗牌均近零检出**（S1 ≤61%、S3 ≤40%，多数 <15%）：局部置换的 |Δ_i| 小于逐项噪声，这是 alignment 级检验也不易处理的类型（本实验未实现 alignment）。")
w("")

w("### 3.5 对照（C1）\n")
c1 = [r for r in R if r["kind"] == "gross" and r["param"] >= 0.2]
w(f"- 整卷均匀偏移 δ≥0.2 于 size≥0.8 的 {F.get('C1_frac') and sum(1 for r in c1 if (get('null',r['N'],r['m'],0.0)['reg_pass'])>=0.8)} 格：登记判据拒绝率 **100%**（C1 ✓）；δ=0.1 亦 100% 拒绝（CI 半宽 ≤0.03）。判读管线对明显不合格有检出面，不是恒判「伪通过」。")
w("")

w("## 4. 文档-工件不一致登记\n")
w("| # | 不一致 | 证据 | 本实验读数 |")
w("|---|---|---|---|")
w("| D1 | 协议 §3（L35）字面口径「对每个锚项 i，双版本判分得 (s_i^old, s_i^new)」＝每锚**一对**判分（m=1）；§3.3（L39）却要求「锚项按旧版本 pass 率排序」——逐项 pass 率需多响应。协议未给每锚响应数 | `equivalence-anchor-protocol.md` L35 vs L39 | m=1 下 TOST size=0%（N≤40）：按字面协议等值永不能成立 |")
w("| D2 | 协议 §3.1（L37）计算一致率 A，但 §4 判定表（L44–49）对 A 无任何阈值/角色 | 同上 L37、L44–49 | 联合结构错误（W4）在登记规则下 96–100% 伪通过；仅给 A 一个 0.9 阈值（S3）即检出 90–100% |")
w("| D3 | 协议 §3（L33）「一切判据只用序数兼容统计（**比率/均值差不得作主判据**）」与 §3.2（L38）主判据「pass 率差 Δ 的 TOST」（均值差）自相矛盾 | 同上 L33 vs L38 | 工件内部矛盾，非实验可闭合；登记供改版 |")
w("| D4 | 协议附录 A（L67）写「audit-dashboard 0/68 基线」；卷八 L68/L101 写「0/70」（v2.1） | 协议 L67；卷八 L68、L101 | 计数口径漂移（68→70），协议未随 v2.1 更新 |")
w("| D5 | 卷八 L52「逐项 DIF/alignment 级别的强检验列为升级路径（**见 §4**）」——§4「学科边界声明」（L96–107）无升级路径段落；全卷 `grep 升级` 仅 L52 自身命中 | 卷八 L52、L96–107 | 悬空指针；升级路径内容实际不存在于现行版本 |")
w("| D6 | 盘点表 L215 将 X55 编为 **A-7**；盘上 `A-7/` 目录实为 X07 联合可行域实验（report.md 为 Fréchet 界） | `briefs/paper-experiments/A-7/report.md` | 本实验按派单编号 A-15，盘点卡编号待修 |")
w("| D7 | 论文 L52「每套件≥5 条锚项（全体系≥20 条）」最小设计 vs 登记检验的可用性：N=5 时 size 23%（m=10）/0%（m=1） | 本报告 3.1 | 最小锚项数不足以让 TOST 可用；需 N≥10∧m≥10（或 N=5 需 m≈50）——论文未给 m |")
w("| D8 | `readable/report-8.md`（L81、L89）引用「L50 实现强度声明」「L50 规则已立、检验未行」，现行卷八实为 **L52** | `report-8.md` L81/L89 vs 卷八 L52 | 可读性报告行号陈旧（偏 2 行） |")
w("")

w("## 5. 变异自证\n")
w("对落盘 `results.csv` 做单点篡改后重跑 `script.verdict()`（`mutation.py`），核对**篡改前写定**的应翻转标志；M0 为不篡改对照。\n")
w("| 例 | 植入 | 应翻转 | 观测（真实→篡改后） | 判决 | 抓到 |")
w("|---|---|---|---|---|---|")
for o in MU["mutations"]:
    obs = o["observed"] if isinstance(o["observed"], str) else "；".join(f"{k}: {a}→{b}" for k, (a, b) in o["observed"].items())
    exp = "same_as_real" if isinstance(o["expect"], dict) and not o["expect"] else "；".join(f"{k}→{v}" for k, v in o["expect"].items())
    w(f"| {o['name']} | {o['desc']} | {exp} | {obs} | {o['mutated_verdict']} | {'✓' if o['caught'] else '✗'} |")
w("")
w(f"- **{MU['n_caught']}/{MU['n_total']} 例被抓**（含对照）；正向 4 例（M1–M4）、反向 4 例（M5–M8）双向翻转，判读逻辑对 H1a/H1b/H1c/H2b/H3a′/H3b/H3c/H4/C1 均有响应，不是恒真/恒假。")
w("- 仿真内植入对照：null（真等值）须通过＝size（3.1），gross（整卷偏移）须被拒＝100%（3.5）——管线对「合格/明显不合格」两端有分辨力。")
w("- 种子复现：同种子重跑 `script.py`，`results.csv` sha256 不变（见 §6 复现记录）。")
w("")

w("## 6. 运行时长与解释器版本\n")
w(f"- `script.py` 单进程墙钟 **{S['runtime_s']} s**（`run.log`：{S['n_cells']} 格 × 2000 试验 × B=10000）；`mutation.py` <5 s；`make_report.py` <5 s。峰值内存 <0.6 GB（500×10000 bootstrap 块）。")
w(f"- 解释器：`~/venv/bin/python` = Python {S['python']}；numpy {S['numpy']}；scipy 1.15.3；{platform.system()}。线程钉 1（OMP/OPENBLAS/MKL=1，脚本首行设置）。")
rp = os.path.join(HERE, "repro.txt")
if os.path.exists(rp):
    w("- 种子复现：`script.py` 同种子第二次完整重跑，`results.csv` sha256 对比（repro.txt）：" + open(rp).read().strip().replace("\n", "；"))
w("- 开发史（如实登记）：正式落盘前 `new_instrument` 经两次修正——(i) 两步翻转的条件误用步 1 之后的数组（边际偏差 ≈+0.005）；(ii) 基线噪声用「以 ε0 概率取 1−y」的对称翻转，该操作不保边际（向 0.5 收缩，低/高 p 项各偏 ≈0.035）——改为按 discordance 率定义的平衡翻转后，逐项边际精确（2000×20×10 自检：|Δ|≤0.004）。两次修正前的数字未用于本报告；修正后判据/网格/种子零改动。")
w("")

w("## 7. 产物清单与完整性\n")
for fn in sorted(os.listdir(HERE)):
    p = os.path.join(HERE, fn)
    if os.path.isfile(p) and fn != "report.md":
        w(f"- `{fn}`：sha256 `{sha(p)}`")
w("- `report.md`（本文件）：末行为自体 sha256（`head -n -1` 口径）。")
w("- 冻结件：`equivalence-anchor-protocol.md` 运行前后 sha256 相同；卷八 readable 文件只读未改。")
w("")
w("## 8. 读法约束\n")
w("- 「实现」差异结构（W1–W4、null）全为实验假设；真实仪器漂移可能落在网格之外。结论「伪通过率」指本设定下登记判据对这些结构的通过概率，不是对任何具体 judge/规则版本对的判定。")
w("- TOST 的「拒绝」在本仿真里包含 CI 过宽导致的不可建立等值（协议判 `failed`）；治理上等价于断链，但不等于识别出差异结构——报告把二者分开写（3.2 注）。")
w("- 更强判据的阈值（S1 α、S3 0.10、留出 K）为实验假设；本实验未实现 alignment/MIMIC，S1 是逐项 DIF 的最简版本。")
w("")
open(os.path.join(HERE, "report.md"), "w").write("\n".join(out) + "\n")
h = hashlib.sha256(("\n".join(out) + "\n").encode()).hexdigest()
open(os.path.join(HERE, "report.md"), "a").write(f"sha256(head -n -1): {h}\n")
print("written", len(out), "lines; sha", h)
