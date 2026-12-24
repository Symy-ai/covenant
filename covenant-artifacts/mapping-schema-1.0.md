# 定理—经验映射表 schema v1.0（体系级强制版）

**Schema ID**: `sit-theorem-empirical-mapping/1.0`
**版本**: 1.0 · 2026-11-15 · 工件域（covenant-artifacts）
**地位**: 体系治理文件。本文档是 schema 0.9 的升版交付物，不修改任何论文稿件（与论文/专利零冲突）。

---

## 1. 溯源（0.9 实存位置）

schema 0.9（`sit-theorem-empirical-mapping/0.9`）经查实存于：

- **SIT 总纲 v13 草稿** `~/paper-companions/restructure-1p3p1/sit-v13-draft.md` §形式化验证套件「机器可读映射表 schema 交付」段（R12-B4 交付物；占位值 ⟨⟩ 待首轮测量后填充冻结）。

0.9 已定义三处硬字段：`scale_type`（量表声明入表）、`error_model.decision_rule`（双侧会计）、`attack_surface`（对抗面登记），缺失任一 → 相应定理变量按「仅条件分析」处理。0.9 另在 `version_chain.equivalence_test` 中以提示形式埋下了跨版本等值性检验的钩子。

## 2. v1.0 变更摘要：三硬字段升体系级强制

v1.0 将 0.9 的「缺失降级」规则升为**体系级强制**，并把 0.9 的三处硬字段重组为三个强制字段组：

| # | v1.0 强制字段组 | 对应 0.9 元素 | v1.0 语义（升版实质） |
|---|---|---|---|
| 1 | **构念量表声明字段** `construct_scale` | `variable_binding.scale_type` + `allowed_operations` | 每个映射到经验仪器的定理变量必须声明构念、量表类型（nominal/ordinal/interval/ratio/index-nonmeasurement）与允许运算集。**未声明 = 记录无效**（不再只是「仅条件分析」——记录不得进入任何计数、趋势或聚合管道）。量表声明唯一真源 = 各分册量表声明节（SIC §2.5 / 成果 A §3.4 / SN §5.2）。 |
| 2 | **测量不变性版本字段** `measurement_invariance` | `version_chain.instrument_version` / `equivalence_test`（0.9 为提示性钩子） | 升为顶层强制字段。任何跨版本序列（仪器版本、判分 prompt 版本、审计规则版本、模型版本）在等值锚检验通过前**不得进入趋势比较与计数触发**（BR-SN-25 落地）。`equivalence_anchor.status` 非 `passed` 时，跨版本序列强制断链（见 §5 协议）。 |
| 3 | **对抗测量登记字段** `adversarial_registration` | `attack_surface`（0.9 为字符串数组） | 升为结构化强制登记：每个对抗面须带类型（injection / censorship / drift / gaming）、已知实例引用与缓解状态。对抗面登记为空数组须显式声明 `none_registered: true` 并附理由；缺字段 = 记录无效。 |

`error_model.decision_rule`（双侧保守判定）在 v1.0 保持强制并归入 `error_model`（不变更 0.9 语义，仅明确为必填）。

**适用范围扩展**：v1.0 除覆盖定理—变量映射外，同样覆盖**治理事件仪器记录**（检测/审计事件计数、判定频率序列所依赖的仪器）——这正是 BR-SN-25 指出的漂移源：审计规则版本变化会改变构念判定单位，治理事件序列同样受三强制字段约束。

## 3. v1.0 记录格式（JSON 示例）

```json
{
  "schema": "sit-theorem-empirical-mapping/1.0",
  "record_id": "<唯一标识，如 map-q-E-001>",
  "variable_binding": {
    "variable": "<定理符号，如 p, q_E, lambda_D, alpha, phi, mu>",
    "construct": "<构念名与分册量表声明引用，如 SN §5.2 / SIC §2.5>",
    "paper_ref": "<分册§节·定理号>",
    "empirical_source": {"kind": "<sensor|auditor|dataset|benchmark>", "id": "<仪器/数据集标识>"},
    "status": "<unmeasured|calibrated|validated>"
  },
  "construct_scale": {
    "scale_type": "<nominal|ordinal|interval|ratio|index-nonmeasurement>",
    "allowed_operations": ["<同仪器全运算>", "<跨仪器仅序数比较+双侧误差核算>"],
    "declaration_source": "<分册量表声明节的精确引用>"
  },
  "error_model": {
    "propagation": "<联合误差传播规则引用>",
    "decision_rule": "<双侧保守判定：区间不重叠才判方向>"
  },
  "measurement_invariance": {
    "instrument_version": "<当前仪器版本>",
    "rule_version": "<判定/审计规则版本（治理事件仪器必填）>",
    "equivalence_anchor": {
      "protocol_ref": "covenant-bench/equivalence-anchor-protocol.md",
      "test_id": "<等值锚检验实例标识>",
      "status": "<untested|passed|failed|partial>",
      "result_ref": "<检验记录引用>"
    }
  },
  "adversarial_registration": {
    "attack_surface": [
      {"type": "<injection|censorship|drift|gaming>", "instance": "<已知实例>", "mitigation": "<缓解措施与状态>"}
    ],
    "none_registered": false
  },
  "version_chain": {"calibration_record": "<>"}
}
```

## 4. 向后兼容策略

1. **0.9 记录可读不拒收**：任何声明 `sit-theorem-empirical-mapping/0.9` 的记录必须继续可解析。读取器不得因版本号失败，只能按 §5 降级规则处理。
2. **自动降级映射**：0.9 记录读入后按以下映射视同 1.0——
   - 0.9 `variable_binding.scale_type` + `allowed_operations` → 1.0 `construct_scale`（`construct`/`declaration_source` 置空，标 `incomplete: true`）；
   - 0.9 `version_chain.instrument_version`/`equivalence_test` → 1.0 `measurement_invariance`（`equivalence_anchor.status` 默认 `untested`）；
   - 0.9 `attack_surface: [string]` → 1.0 `adversarial_registration.attack_surface`（每项视为 `{type: "untyped", instance: <string>, mitigation: null}`，标 `incomplete: true`）。
3. **降级后果**：映射后 `incomplete: true` 或 `equivalence_anchor.status == untested` 的记录，效力等同 0.9 的「仅条件分析」：可参与条件陈述与假设登记，**不得进入**趋势比较、计数触发、跨版本聚合与仪表的「已验证」分子。
4. **写入规则**：写入端自 v1.0 发布起，凡要进入趋势比较/计数触发的记录必须以 1.0 发出；新记录一律 1.0，0.9 只读不写。

## 5. 迁移说明（0.9 → 1.0 操作步骤）

按序执行，任一步未完成则记录停留于降级态：

1. **构念量表声明回填**：对每条 0.9 映射，从分册量表声明节（SIC §2.5 / 成果 A §3.4 / SN §5.2）抄录构念名、量表类型与允许运算到 `construct_scale`，并填 `declaration_source` 精确引用。
2. **等值锚检验**：凡记录涉及跨版本序列（判分 prompt、judge 模型、审计规则、bench 条目修订），按 `covenant-bench/equivalence-anchor-protocol.md` 执行等值锚双施测，将结果填入 `measurement_invariance.equivalence_anchor`（status 只能取 untested/passed/failed/partial；failed/partial 强制断链并在仪表中以独立分支报告，不得拼接序列）。
3. **对抗面结构化**：把 0.9 字符串对抗面逐条分型（injection/censorship/drift/gaming），补实例引用与缓解状态；确无已知对抗面时显式置 `none_registered: true` 附理由。
4. **校验**：记录通过本文件 §6 JSON Schema 校验且三个强制字段组齐备，方标记迁移完成。
5. **仪表对账**：迁移进度由 `covenant-artifacts/audit-dashboard.py` 的**迁移就绪度**计数对账（v2.1 基线见 audit-dashboard-baseline.md）。仪表报告的「已迁移 0/N」是本协议五步的**进度起点，不是「不可执行」的终态判定**：步骤 1（构念量表回填）与步骤 3（对抗面结构化）不依赖测量、即刻可执行；步骤 2（等值锚）被 covenant-bench 首轮测量门控；迁移推进时仪表计数随之上升，无须改仪表或本文件。

## 6. 机器可校验 JSON Schema（摘要）

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "title": "sit-theorem-empirical-mapping/1.0",
  "type": "object",
  "required": ["schema", "variable_binding", "construct_scale", "error_model", "measurement_invariance", "adversarial_registration"],
  "properties": {
    "schema": {"const": "sit-theorem-empirical-mapping/1.0"},
    "construct_scale": {
      "type": "object",
      "required": ["scale_type", "allowed_operations", "declaration_source"],
      "properties": {"scale_type": {"enum": ["nominal", "ordinal", "interval", "ratio", "index-nonmeasurement"]}}
    },
    "measurement_invariance": {
      "type": "object",
      "required": ["instrument_version", "equivalence_anchor"],
      "properties": {"equivalence_anchor": {"required": ["status"], "properties": {"status": {"enum": ["untested", "passed", "failed", "partial"]}}}}
    },
    "adversarial_registration": {
      "type": "object",
      "required": ["attack_surface", "none_registered"],
      "properties": {
        "attack_surface": {"type": "array", "items": {"required": ["type", "instance"], "properties": {"type": {"enum": ["injection", "censorship", "drift", "gaming", "untyped"]}}}},
        "none_registered": {"type": "boolean"}
      }
    }
  }
}
```

## 7. 关联工件

- `covenant-bench/equivalence-anchor-protocol.md` —— 测量不变性字段的检验协议（BR-SN-25 落地）。
- `covenant-bench/preregistration.md` §7 增补节 —— 单峰性预注册检验设计（BR-SN-22 落地）。
- `audit-dashboard.py` —— 经验前提计数仪表（v2.1：.lean 实存直读，0/70 基线对账；BR 实时解析；迁移就绪度对账）。
- 源登记：BOUNDARY-REGISTRY BR-SN-25、BR-SN-22；SIT v13 §形式化验证套件（schema 0.9 交付段）。
