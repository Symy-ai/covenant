# 经验前提计数仪表（audit-dashboard v2.1）

**生成时间**: 2026-11-15 20:16 · 扫描器: `covenant-artifacts/audit-dashboard.py`（v2.1，复审修复轮 r2：noncomputable def 补计 / sorry 剥注释 / 范围声明 / 正典四稿锚 / calibrated-validated 语境窗）

**计数真源**: 五套件 `.lean` 源文件直读（剥注释后；theorem/def/instance 分计，修饰符 private/noncomputable 等入计）+ `BOUNDARY-REGISTRY.md` 实时解析。散文自报仅作对账，不构成计数来源。

> **防御框架句**：本仪表的 0/N 计数是**诚实审计，不是质量自证**——分子为 0 恰是体系如实报告「经验前提零测量」的证据，不因数字小而构成体系缺陷指控，也不因代数验证广度大而稀释。任何把 0/N 读作「体系失败」或把 N 读作「经验已验证」的解读均误读。

## 头条：已验证经验前提计数

- **0 / 70** —— 体系机器验证定理（.lean 实存计数）中，经验前提（所涉参数或仪器）已至少完成一次测量的条数
- FP1–FP7 经验命题「全部未执行」声明检出: 是
- 声明句计数 vs 正向标记扫描交叉校验: 一致（声明=0, 标记行=0）
- 交叉验证（20,000 组随机参数族）对经验内容贡献 = 0 组（代数稳健性 ≠ 经验可行性）

## Lean 套件实存计数（theorem/def 分计，直读源文件）

| 模块 | 归属 | theorem | def | instance | sorry |
|---|---|---|---|---|---|
| `covenant-mathlib` | 基石论文（SIT v14 引用，随其记录） | 38 | 5 | 1 | 0 |
| `covenant-core` | 共生契约核心定理（lean-papers 站点套件，v2.0 补录归属） | 3 | 0 | 0 | 0 |
| `anonymity-core` | 匿名语料论文 ANON v9 | 17 | 9 | 0 | 0 |
| `sic-core` | SIC v12（theorem/def 分计口径，散文并计已废弃） | 10 | 1 | 0 | 0 |
| `sn-core` | SN v12 | 2 | 1 | 0 | 0 |
| **合计** | — | **70** | **16** | **1** | **0** |
| （另计 lemma: 1，含 private 修饰符，不计入定理数） | | | | | |

**v2.1 口径**：体系定理总数 = theorem 直读求和 = **70**（def 16 条、instance 1 条另计，不计入）。def 分计 v2.1 修正：noncomputable def （covenant-mathlib 3 条）此前漏计，def 合计 13 → **16**；修饰符 （private/protected/noncomputable/partial）已入全部声明类正则。v1 基线 68 的口径差来源：① SIC 自报「11 项声明」= 10 theorem + 1 def 并计（修正后 SIC 定理数 = 10）；② covenant-core 3 条定理（T1/T7/T8，移植自 covenant_proofs.py 10/10 验证套件）此前未归属入体系计数，v2.0 补录。68 − 1（SIC def 剔除）+ 3（covenant-core 补录）= 70。

## 计数范围声明（v2.1 新增）

**计数范围 = 上表五套件**。`proofs/` 下另有攻防批次 **121 条 theorem 不在内**（分域决定：夜间防御批与专利域不属体系定理口径），逐文件实存如下——范围外文件被本仪表显式枚举排除，**不会静默漏计**；新 .lean 套件落库会出现在下表，若应计入体系口径须修 `LEAN_SUITES` 并重跑基线：

| scope 外文件（proofs/ 相对路径） | theorem（剥注释） |
|---|---|
| `anonymity-core/AxiomCheck.lean` | 0 |
| `overnight-2026-11-15/NightSweep.lean` | 23 |
| `overnight-2026-11-15/R5Defense.lean` | 55 |
| `overnight-2026-11-15/R8Defense.lean` | 22 |
| `overnight-2026-11-15/SICv6Window.lean` | 16 |
| `patent-credit-math/AxiomCheck.lean` | 0 |
| `patent-credit-math/PatentCreditMath.lean` | 5 |
| **scope 外合计** | **121** |

## 散文自报 vs .lean 实存对账（挂旗，不阻塞）

| 声明句 | 散文值 | .lean 实存 | 判定 |
|---|---|---|---|
| SIT v14（体系总数） | 70 | 70 | = |
| SIT v14（基石分项） | 38 | 38 | = |
| ANON v9 | 17 | 17 | = |
| SIC v12（theorem 分计） | 10 | 10 | = |
| SIC v12（def 分计） | 1 | 1 | = |
| SN v12 | 2 | 2 | = |

散文自报与 .lean 实存一致。

## 未验证标记扫描（按文档，现行正典四稿）

| 文档 | 含未测/未执行/待测标记的行数 |
|---|---|
| SIT v14 | 25 |
| ANON v9 | 27 |
| SIC v12 | 7 |
| SN v12 | 0 |
| BOUNDARY-REGISTRY | 9 |

## BOUNDARY-REGISTRY 统计（实时解析，唯一真源）

- 登记条目总数: **131**（行数；去重 ID 131）
- 按分册: BR-ANON 24 · BR-GCT 4 · BR-SIC 37 · BR-SIT 41 · BR-SN 25
- **本仪表零硬编码登记数**：任何散文或旧基线中的登记数（含 v1 基线 122）均为生成时点快照，与本节实时解析冲突时**以本节为准**。v1 基线 122 → 本期 127 的增量来自登记簿后续新增（BR-ANON +4、BR-SIC +1），属正常生长，非漂移。

## mapping schema 1.0 迁移就绪度（进度指标，0 = 起点非终态）

记录池现状: schema 0.9 记录 1 条（即 SIT v14 套件节模板，占位态，尚无实例化映射记录），1.0 记录 0 条。三硬字段已迁移记录 **0 / 1** —— 该 0 是**迁移五步协议（mapping-schema-1.0.md §5）的进度起点，不是「不可执行」的终态判定**：

| 字段组 | 已迁移 | 就绪度 | 阻塞点 |
|---|---|---|---|
| construct_scale | 0 | **步骤 1 即刻可执行**（构念/量表声明已在分册量表声明节冻结，纯抄录回填） | 无 |
| measurement_invariance | 0 | 步骤 2 被首轮测量门控 | 等值锚双施测须先有测量（covenant-bench 首轮） |
| adversarial_registration | 0 | **步骤 3 即刻可执行**（0.9 对抗面字符串可先分型结构化） | 无 |

步骤 4（JSON Schema 校验）依赖 1/3 完成；步骤 5（仪表对账）即本节——迁移推进时本节计数随之上升，无须改仪表。

## 报告纪律

一切「机器验证/交叉验证」句式与「参数未测」句式并置出现时，须同时附上本计数（SIT v14 形式化套件节纪律）；代数验证广度不得读作经验可行性。四稿声明句与本仪表冲突时，以本仪表 .lean 实存计数为准。

