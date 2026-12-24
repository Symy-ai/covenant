# defense-v2-artifacts-r2.md — 复审修复轮（r2）·工件域报告

**日期**: 2026-11-15 19:37 · **触发**: 审计署复审报告（/tmp/reaudit-v2-fixes.md）§三仪表代码审 + §四未挂账残留 · **纪律**: 只动工件三件（audit-dashboard.py / audit-dashboard-baseline.md / 本报告）+ PENDING-DECISIONS.md 挂账；四稿、BOUNDARY-REGISTRY、五个 .lean 套件零改动。

## 1. 五项修复（audit-dashboard v2.0 → v2.1）

| # | 复审指控 | 修复 | 验证 |
|---|---|---|---|
| ① | Bug-1：def 正则不匹配 `noncomputable def`（报 13 实 16） | `_MOD` 修饰符组（`private/protected/noncomputable/partial` + `@[…]`）入全部四类声明正则；连带修复 Bug-2（`private lemma` 1 条入另计） | def 合计 **13 → 16**（covenant-mathlib 2→5，即 3 条 noncomputable def 补计）；theorem 合计 **70 不变**；另计 lemma 0→**1**（anonymity-core private lemma，不计入定理数） |
| ② | Bug-3（潜伏）：sorry 计数无注释剥离，套件头注「纪律：零 sorry」将致 exit 1 误报 | 新增 `strip_lean_comments()`：`--` 行注释 + `/- … -/` 嵌套块注释（含 `/--` 文档注释）；**全部声明计数与 sorry 计数改在剥注释后文本上进行** | 合成样例测试：行注释/嵌套块注释内 sorry 与 theorem 全剥离、真声明全保留 ✓；五套件 sorry 仍 0 ✓；剥注释后 theorem 复数仍 70（与复审独立复数一致，无块注释虚增）✓ |
| ③ | 敞口-1：LEAN_SUITES 硬编码无 scope 声明，proofs/ 另有 121 条 theorem 不在 70 内、未来新套件静默漏计 | 代码内 SCOPE 注释 + 输出页新增「**计数范围声明**」节：计数范围=五套件，另有攻防批次 **N 条 theorem 不在内**；N 及逐文件清单**动态枚举**（排除 .lake 依赖包），范围外文件显式排除而非静默漏计 | N 实测 **121**（overnight-2026-11-15：NightSweep 23 + R5Defense 55 + R8Defense 22 + SICv6Window 16 = 116；patent-credit-math：PatentCreditMath 5、AxiomCheck 0 = 5），与复审复数一致 |
| ④ | 敞口-2：DRAFTS 钉旧稿 v13/v8/v11/v11，分子扫描/交叉校验/FP 检出不覆盖正典四稿 | DRAFTS 改 **SIT v14 / ANON v9 / SIC v12 / SN v12**（现行正典）；LEAN_SUITES 归属串、散文对账 pattern（SIC 并计句已死 → 拆 theorem/def 分计两行）、FP/声明句/schema 检出全部跟随 | 正典四稿复扫：正向标记 **0 行**、声明=0 与标记=0 交叉校验**一致**、FP1–FP7「全部未执行」检出**是**——与复审替扫 0 分歧保持 0 ✓ |
| ⑤ | 敞口-3：`calibrated\|validated` 裸词正则语义无鉴别力 | 拆分 POSITIVE_ZH（原中文标记）与 POSITIVE_EN：英文二词仅当命中点 **±60 字符窗口**内含测量/实证语境词（测量/实测/校准/标定/经验/实验/数据/量表/instrument/measurement/empirical/experiment）才计正向标记；否定语境行先排除 | 四稿唯一命中 SIT v14 L688 schema 占位枚举 `"<unmeasured\|calibrated\|validated>"`，被 `<unmeasured`+`schema` 否定语境排除 ✓；收紧后标记行仍 0 ✓ |

## 2. 四项未挂账残留逐项处置（复审 §四中档）

| 残留 | 处置 |
|---|---|
| 仪表 DRAFTS 钉旧稿 | **已修**（=修复④），无挂账 |
| calibrated/validated 裸词正则＋自因循环 | 正则**已修**（=修复⑤）；自因循环（计数者=被审计者，叙事缓解非机制缓解）为原理性 → **PD-RA2-01 挂账** |
| 支柱一 vs checklist 运动差额论证（Bean 交付物即 checklist；真差额=第三/四栏下游算术硬约束） | 论证类、论文/纲要域，工件轮不可修 → **PD-RA2-02 挂账** |
| δ 去重凭符号同形（SIC 跨期折现 vs ANON 代际折现，纲要 L114 四栏纪律自违） | 论文/纲要域（零冲突纪律不动） → **PD-RA2-03 挂账** |

挂账落点：`~/briefs/gods-overnight-1115/PENDING-DECISIONS.md` 新节「复审 v2.0 修复轮挂账」，编号续现有 PD 序列（PD-RA2-01/02/03），各注复审来源条目。

## 3. 新基线（v2.1，如实重跑，2026-11-15 19:37，EXIT=0）

- **0 / 70** 体系定理总数不变（theorem 70：38/3/17/10/2）；分子 0、交叉校验一致（声明=0，标记行=0）
- **def 13 → 16**（+3 noncomputable，全在 covenant-mathlib）；instance 1 不变；另计 lemma 1（新显示）
- sorry 0（剥注释后口径）；scope 外 121 条 theorem 显式声明（overnight 116 + patent 5）
- 散文对账（正典四稿）：SIT v14 体系总数 68 ≠ 70 **旗标保留**（论文域 P1-a 未落，替换句仍在 defense-v2-artifacts §3）；基石 38 / ANON 17 / SIC 10+1 / SN 2 全部「=」——SIC 分计口径已随 v12 落地，原「11 项并计」对账行删除
- BR 实时解析 127 不变；schema 0.9 记录 1 / 1.0 记录 0 不变；未验证标记行数改按正典四稿统计（SIT v14 / ANON v9 / SIC v12 / SN v12）
- exit 码：EXIT=0；无误报路径（Bug-3 潜伏场景已由②消除）

## 4. 变更文件清单

| 文件 | 动作 |
|---|---|
| `covenant-artifacts/audit-dashboard.py` | v2.0 → **v2.1**（五修） |
| `covenant-artifacts/audit-dashboard-baseline.md` | 重跑覆盖（新基线：0/70 · def 16 · scope外 121 · lemma 另计 1） |
| `covenant-artifacts/defense-v2-artifacts-r2.md` | 本报告（新增） |
| `~/briefs/gods-overnight-1115/PENDING-DECISIONS.md` | 追加 PD-RA2-01/02/03 挂账节 |

四稿、BOUNDARY-REGISTRY、AXIOM-REGISTRY、五个 .lean 套件、mapping-schema-1.0.md：**零改动**（零冲突纪律）。

## 5. 复审敞口对照终态

- Bug-1/Bug-2/Bug-3：**修复**（①②，Bug-2 随修饰符正则连带修复）
- 敞口-1（scope 声明）：**修复**（③）——硬编码分域保留（复审认定分域合理），静默漏计路径关闭
- 敞口-2（旧稿钉扎）：**修复**（④）
- 敞口-3（marker 正则）：机械面**修复**（⑤）；自因循环原理性残留挂账 PD-RA2-01
- exit 码硬化方向：维持（fail-closed；无误报路径）
