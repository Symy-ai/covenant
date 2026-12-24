# covenant-artifacts

论文《跨代际互惠与类型工程》v1.4（第 5 节「可检验预测」）的开源工件包。

## 三件套与论文的映射

```
论文第 5 节：三个可检验预测
   │
   ├─ covenant-sft/     预测一的干预物（契约+推理链 SFT 数据集）──第二层的语料入口
   ├─ covenant-bench/   三个预测的测量装置（守约测量套件）──────评估的标准化
   ├─ estimation_chain.py 第 4 章估计链的复算脚本（v1.3 起随论文归档）
   └─ paper-experiments/  论文《数值实验补遗》的 CPU 实验件 A-1…A-15（固定种子、单机可复跑）
```

核心主张：论文的全部数值主张（阈值、基线、两档效应、杠杆、棘轮）可复算；
核心预测（克制率上移、等待倾向上移、承诺坚持度可测）可被任何第三方独立复测。
论文 v5 九卷的数值/仿真类断言另由 `paper-experiments/` 的作者侧独立重建件复算（结论一律「在本实验设定/假设下」，见各 report.md）。

## 状态

v0（2026-10-13）：骨架可用——12 条 SFT 样本、3 套件 ×6 条判据化测试题、runner 三模式、估计链脚本自验证通过。首轮测量与英文扩容为 v1 计划。

2026-12-23：新增 `paper-experiments/`（A-1…A-15，471 件，`SHA256SUMS` 校验；未收录的原始逐样本数据只登记 `EXCLUDED.sha256`，由主脚本同种子再生）。

## 位置

- 本目录即官方位置：`Symy-ai/covenant` 仓库 `covenant-artifacts/`（https://github.com/Symy-ai/covenant/tree/main/covenant-artifacts）。
- 论文正式归档（Zenodo，概念 DOI 10.5281/zenodo.23308013）：v1.3 记录起，本目录全部内容（含 estimation_chain.py 与 Lean 构建日志）随论文归档；归档为冻结快照，本目录可能领先。
- 许可：bench/代码 Apache 2.0；sft 数据 CC BY 4.0。
