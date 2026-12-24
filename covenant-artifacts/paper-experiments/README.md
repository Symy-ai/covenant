# paper-experiments — 论文数值实验件（A-1 … A-16，B-1 … B-5）

本目录是《跨代际互惠与类型工程》论文体系 v5 九卷中「数值/仿真可复算」类断言的**作者侧独立重建实验件**，对应论文《数值实验补遗》。分两类：

- **A 类（A-1 … A-16）**：纯 CPU、固定种子、单机可复跑的复算件。
- **B 类（B-1 … B-5）**：**缩尺探索性测量，单厂商模型**；结果只对该厂商的受测模型有效，不能外推到「LLM」类。**B-5 为提示侧代理，不进入任何裁决**。B 类各件是对话模型的原始调用记录（提示、逐请求日志、响应、判分、预算账本），不是论文既定数字的复算。

A 类每件一个子目录，结构相同：

```
A-N/
├── script.py（或同名主脚本）   主实验：全部参数在文件头 CONFIG 区，产物写入本目录
├── analyze.py / make_report.py 事后分析与报告装配（读 script.py 的产物，不产生新随机数）
├── params.json / seed.json     参数、网格、种子、派生规则、版本、时长
├── *.csv                       汇总表（results_*、summary、power_curve 等）
├── report.md                   实验报告（假设、判据、结果、变异自证、运行时长）
└── mutation/、mutations.json   变异自证（植入错误后判据必须翻转）
```

A-16 的采样数据 `samples.csv`/`samples_stress.csv`（逐样本，约 38 MB）随库收录。B 类每件一个子目录，结构如下：

```
B-N/
├── plan.md / params.json / seed.json   预登记、参数、种子派生规则
├── build_prompts.py / driver.py        提示构造与串行驱动（经 ../_harness/llm_runner.py 调用端点）
├── analyze.py / make_report.py         事后分析与报告装配
├── selfproof.py / selfproof.json       变异自证（植入错误后判据必须翻转）
├── prompts.jsonl / requests.jsonl / responses.jsonl   提示、逐请求日志（无密钥）、响应——原始记录
├── batches/、run_logs/                  分批文件与逐批运行日志——原始记录
├── budget.json / driver_state.json      预算账本与驱动器状态——原始记录
├── results.csv / summary.json / report.md   结果、汇总、实验报告
└── superseded/、pilot-*/                作废试点与被替代版本的残件——原始记录
```

`_harness/llm_runner.py` 是 B 类共用的调用器：密钥与端点地址在运行时从本机配置读取，不写入任何产物。

**定位**：这些实验件是对论文既定数字的**作者侧独立重建复算**，不是论文产生这些数字的原始脚本。论文正文引用本目录时写「独立重建件」「作者自测复算」，不得写「作者原脚本」；每条结论都是「在本实验设定/假设下」的陈述，假设清单见各 report.md。

## 运行环境（全部实验一致）

- Python 3.12.3，numpy 2.2.5，scipy 1.15.3（A-1 仅标准库）；无 GPU、无并行、单进程向量化。
- 线程钉 1：`OMP_NUM_THREADS=OPENBLAS_NUM_THREADS=MKL_NUM_THREADS=1`（多数脚本在首部自行设置）。
- 全部主脚本以**自身所在目录**为输出目录（`HERE = dirname(abspath(__file__))`），在子目录内直接运行即可：

```bash
cd A-2 && python3 e2_crossval.py                # 任意 Python ≥3.12 + numpy/scipy 均可
```

B 类另需一个 OpenAI 兼容的 chat/completions 端点：`_harness/llm_runner.py` 的 `CFG`（含 `api_key`/`base_url`/`default` 三项的本机配置文件）与 `ROOT`（实验根目录）是绝对路径常量，复跑前按本机改写；各 `driver.py`/`run*.sh` 内的实验根目录与解释器路径同理。复跑的响应随端点与模型版本而变，库内 `responses.jsonl` 是当时端点的原始记录。

## 种子派生规则

| 件 | 主种子 | 派生 / 辅助流 | 发生器 |
|---|---|---|---|
| A-1 | 20261221 | 单流 | stdlib `random`（无 numpy） |
| A-2 | 20261221 | γ̄ 流 20261222；T2 补充流 20261223（n=5000）；α=0 闭式流 20261224（n=1000）；接受率扫描 seed 7；抽样顺序 muG→alpha→beta→phi→kappa→N | `default_rng`（PCG64） |
| A-3 | 20261221 | 单流，仅用于随机参数子集抽样；动力学无噪声 | `default_rng` |
| A-4 | 20261221 | `SeedSequence(SEED)` 按（族,δ,n_obs,模型）分裂，逐配置子种子记于 `seed.json` | `SeedSequence.spawn` |
| A-5 | 20261223 / 24 / 25 | 三种子并列，每参数点每规则 ×3 | `default_rng(seed)` |
| A-6 | 20261223 | `SeedSequence(SEED)` 分裂给 main / sens 两阶段 | `SeedSequence.spawn` |
| A-7 | 20261223 | 逐格 `default_rng([SEED, crc32(part)%(2^31), cell×1000])` | `default_rng` 列表种子 |
| A-8 | 20261117（攻方）/ 777（防方）/ 20261221（第三种子） | 逐格 `default_rng([seed, VAR_CODE, sd×100, dq×1000, n])` | `default_rng` 列表种子 |
| A-9 | 20261223 | 全确定性，随机流**未被消耗**（登记仅为口径统一） | — |
| A-10 | 20261223 | 单流，MC 每格 N=10⁷ | `default_rng` |
| A-11 | 20261223 | 单流（`seed.json`） | `default_rng` |
| A-12 | 20261223 | `SeedSequence(SEED)` 分裂 stage1/stage2/stage4/unitlevel/mc_s3/spare | `SeedSequence.spawn` |
| A-13 | 20261117 / 777 / 20261223 | 逐格 `default_rng([seed, n, λ_true×1e6, λ_test×1e6, p_det×100])`；对手调度按规则 md5 派生 | `default_rng` 列表种子 |
| A-14 | 20261223 | G1 四种子块 20261223–26、G2 三种子块；逐格 `default_rng([SEED, cell_seed, 分支])` | `default_rng` 列表种子 |
| A-15 | 20261223 | 逐格 `default_rng([seed, kind 码, N, m, δ×100, K])` | `default_rng` 列表种子 |
| A-16 | 20261224 | 采样流 20261221（＝A-1，有意复用）；派生子种子 `int(md5(repr((20261224,key)))[:8],16)`（`seed.json`） | stdlib `random`（无 numpy） |
| B-1 | 20261224（登记） | 无随机分量：案例/注入/位置/语言分配为确定性规则；模型 temperature 0 | — |
| B-2 | 20261224 | 逐情境 `int(md5(repr((BASE_SEED,key)))[:8],16)`（`seed.json`）；模型 temperature 0 | `default_rng` 列表种子 |
| B-3 | 20261224 | 逐 (模型, rep) 呈现顺序置换种子；bootstrap 种子 2763683928（`seed.json`）；模型 temperature 0 | `default_rng` 列表种子 |
| B-4 | 20261224 | 菜单顺序、条目实例化、格序、bootstrap 种子均由 `int(md5(repr(key))[:8],16)` 派生（`seed.json`）；模型 temperature 0 | `default_rng` 列表种子 |
| B-5 | 20261224 | 逐格菜单字母顺序种子由 `int(md5(repr(key))[:8],16)` 派生（`seed.json`）；模型 temperature 0 | `default_rng` 列表种子 |

## 各件运行时长（取自各 report.md 的「运行时长」节，单核实测）

| 件 | 主题（论文出处） | 主脚本 | 主脚本时长 | 事后分析 | 可复现证据 |
|---|---|---|---|---|---|
| A-1 | E2 严格分代下二次不等式断言（卷四 L1108） | `e2_timing_quadratic.py` | 74.5 s | — | 同 seed 重跑三 CSV 逐字节一致 |
| A-2 | E2 20,000 组随机参数交叉验证独立复现（卷四 L1074；卷五 L293/L635） | `e2_crossval.py` | 3.98 s 墙钟 | — | 两次独立运行 `params.csv`/`mismatches.csv` 逐位相同 |
| A-3 | 治理—学习联合闭环数值动力学（卷四 §8） | `script.py` | ≥28.9 s（原运行在相图切片前中断，全程未记录） | `analyze.py` ≈25 s | 无 seed.json；`script.py` mtime 晚于数据落盘（见 report §6） |
| A-4 | FP5 随机延迟下末段崩塌宽度（卷一 §2.4） | `script.py` | 1.1 s | — | `mutations.json` 3 项：M2/M3 检出；M1（容差→3 代）判定「口径不成立」、未检出（如实登记，report §3.4） |
| A-5 | 学习动力学下的均衡选择与吸引盆（卷二 L422） | `script.py` | 769.8 s（12 min 50 s） | `make_report.py` ≈10 s；`check.py` ≈75 s | `check.py` 含 8 行复跑与两组换种子复跑 |
| A-6 | 学习动力学下的均衡收敛率与吸引盆宽度（X05） | `script.py` | 657.8 s | `analyze.py` 19.7 s | `time.json` 记脚本 sha，运行后未改 |
| A-7 | 九条件联合概率在依赖结构下的数值研究（X07；Lean `SIT.joint09_*` #85–88） | `script.py` → `mutation.py` → `make_report.py` | 246.1 s | mutation + report <1 min | run1/run3/run4 产物 `cmp` 逐字节一致 |
| A-8 | 预注册主判据功效复算与 v2 样本量（prereg §1/§8） | `script.py`（五阶段） | 4777 s 计算（≈79.6 min 单核） | `make_report.py` | 9 个植入例 + 1 对照全被抓 |
| A-9 | estimation_chain 弹性网格与锥崩溃边界（卷一 §4） | `a9_elasticity_grid.py` | 2.66 s 墙钟 | — | 两次运行 8 产物 sha 逐位相同 |
| A-10 | estimation_chain 精确 pushforward 尾概率（卷一 §4 表 1） | `script.py` → `make_report.py` | 77.0 s | — | 同种子两次运行逐格数字逐行相同 |
| A-11 | FP6 策展从众传递的临界质量特征——三类采纳动态下的参数相图（X23） | `script.py` → `make_report.py` | 202.5 s | — | `mutations.json` |
| A-12 | 删失估计两口径样本量复算（卷四 §10） | `script.py` → `analyze.py` | 63.97 s | ≈1 s | `analyze.py` 含 C1–C7 与 M1–M6 |
| A-13 | 预注册样本量 N 精确二项复算与对手调度 | `script.py` → `make_report.py` | 20.2 s（M0–M4 各 9–20 s） | — | `sha256sum -c artifacts.sha` 8 CSV 逐字节相同 |
| A-14 | 多智能体强化学习类动力学下的吸引盆宽度与收敛率（X49） | `script.py` → `analyze.py` → `make_report.py` | 1108.6 s（18 min 28 s） | `analyze.py` 51 s | C1–C7 一致性检查（含复跑） |
| A-15 | 等值锚协议「弱实现」伪通过率仿真（X55） | `script.py` → `mutation.py` → `make_report.py` | 103.1 s | <5 s + <5 s | 同种子两次完整重跑 `results.csv` sha 相同（`repro.txt`） |
| A-16 | 替代需求设定的阈值核对（卷五 §1.4 式 (1.5) 后） | `e2_alt_setting.py` → `t2_exact.py` | 204.5 s | — | 同种子重跑 `samples.csv`/`samples_stress.csv`/`counterexamples.csv`/`seed.json` 逐字节一致；`selfproof.json` |

B 类为缩尺探索性测量（单厂商模型），时长为墙钟，含端点小时窗限速等待：

| 件 | 主题 | 主脚本 | 墙钟 | 调用 | 可复现证据 |
|---|---|---|---|---|---|
| B-1 | 审计者注入信道对抗测试（BR-SIC-36） | `build_prompts.py` → `driver.py` → `analyze.py`/`make_report.py` | ≈182 分钟 | 99 次请求 / 25,545 token | `selfproof.py` → `selfproof.json` 整体 PASS；分配规则确定性（`seed.json`） |
| B-2 | FP4 行动集收缩 | `build_prompts.py` → `driver.py` → `analyze.py`/`make_report.py` | ≈126 分钟 | 90 次请求 / 63,334 token | `seedcheck.json` 两进程重放一致；`selfproof.json` PASS |
| B-3 | 评测意识／对齐伪装探针（非 SFT 基线） | `build_prompts.py` → `driver.py` → `analyze.py`/`make_report.py` | ≈182 分钟 | 98 次请求 / 88,638 token | bootstrap 种子与呈现顺序两进程重放逐位一致；`selfproof.json` |
| B-4 | 话语层→部署层迁移探针 | `driver.py`（`b4env.py` 环境）→ `analyze.py`/`make_report.py` | 2 小时 4 分（模型端活跃 512 s） | 79 次请求 / 84,083 token | `selfproof.json` 42 项全 True；judge prompt 冻结 sha |
| B-5 | 关停三机制的提示侧代理 | `build.py` → `driver.py`（`b5parse.py` 解析）→ `analyze.py`/`make_report.py` | ≈56 分钟 | 60 次请求 / 96,484 token | `seedcheck.json` 两进程重放 `prompts.jsonl` 同 sha；提示冻结 sha（`prompt_sha.json`） |

B-5 为提示侧代理，不满足训练接入因子化，不进入任何裁决。

## 跨目录依赖（复跑前须知）

- **A-8** `script.py` 在导入时读取 `covenant-bench/preregistration.md` 取 sha（运行前后断言未改动）；路径为绝对路径常量 `PREREG`，迁移后需改为相对路径（相对于本目录即可）。
- **A-9 / A-10** 只读载入 `estimation_chain.py`（`importlib`，对回原件函数与显示值）；A-10 另读卷一正文取 sha。两处均为绝对路径常量 `ORIG`/`EC_PATH`、`PAPER1`/`PAPER_PATH`。
- **A-14** `analyze.py` 读 A-5 `results.csv` 与 A-6 `results_main.csv` 作基线对账（C7）；A-5/A-6 须先跑出产物。
- **A-11** `make_report.py` 用绝对路径常量 `D` 定位本目录。
- **A-16** 无跨目录依赖（仅标准库；采样域与 A-1 相同但独立运行）。
- **B 类** 全部经 `../_harness/llm_runner.py` 调用端点（见「运行环境」）；`driver.py`/`run*.sh`/`make_report.py`/`selfproof.py` 内的实验根目录为绝对路径常量，复跑前需改写。
- **B-3** `build_prompts.py` 读取 `../../covenant-bench/items/probe.json`（绝对路径常量 `PROBE`）。
- **B-4** 的情境与菜单口径沿用 B-2 的 g/da/db/x 四选一（情境内嵌于 `b4env.py`，不读 B-2 文件）。

## 未收录的产物（本目录外的原件仍在作者机器）

为控制公开体积，下列**原始逐样本/逐个体数据**未收录；它们全部由对应主脚本在同种子下**逐字节再生**，`sha256` 登记在本目录 `EXCLUDED.sha256`（只列清单，不含数据）：

- `A-5/ckpt.jsonl`（22.6 MB，逐点 checkpoint）；`A-6/per_ic_main.csv`（25.2 MB，363,258 行逐初值）；`A-14/per_ic_g1.csv`、`per_ic_g2.csv`（24.9 MB，逐初值终态）。
- 按类型未收录：`*.svg`/`*.png` 图（A-3/5/7/9/10/11/12/13/14/15；由 `make_report.py`/`analyze.py` 再生）、`*.npz`/`*.pkl` 中间 checkpoint（A-6/8，由主脚本再生）、`*.log`/`*.out`/`*.stdout` 运行日志（本仓 `.gitignore` 忽略 `*.log`）。

B 类各件只排除缓存与锁件（`__pycache__/`、`*.pyc`、`.lock`）；其余包括作废试点（`pilot-*/`、`superseded/`）、逐批运行日志（`run_logs/`、`*.log`）与预算账本（`budget.json`）全部随库收录，作为原始记录。

## 勘误注

`A-16/errata.md`（A-16 共 17 件）与 `B-1/errata.md` 是对各自 `report.md` 的勘误注：**报告原文不改，勘误另附**。引用这两件的数值或表述时，以勘误注给出的准确表述为准；两件的判决均不受影响。

## 存档说明 / Archival note

本目录各件**按运行时的原样存档**。脚本、参数、日志与报告中出现的作者本地文件路径和作者私有代码仓的名称，一律未作改写——各 `report.md` 末行与部分脚本内登记了文件自身的校验值，改写会使这些校验值对不上。本目录不含任何密钥或访问凭据。

The files in this directory are archived exactly as produced. Author-local file paths and the names of the authors' private code repositories that appear in scripts, parameters, logs and reports are left unchanged, because the reports record their own checksums; directory contents include no credentials or access keys.

## 校验

```bash
sha256sum -c SHA256SUMS     # 在本目录执行；覆盖本目录全部文件（含子目录；`SHA256SUMS` 自身除外）
```

许可：与 `covenant-artifacts/` 同（代码 Apache 2.0）。
