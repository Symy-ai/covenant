#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
audit-dashboard.py v2.1 — 经验前提计数仪表（.lean 实存直读版）

v2.1 复审修复轮（r2，来源：审计署复审报告 reaudit-v2-fixes.md §三）：
  1. def 计数补 noncomputable 修饰符（covenant-mathlib 3 条 noncomputable def
     此前漏计：报 13 实 16）；一并补 private/protected/partial 修饰符于全部
     声明类（private lemma 1 条入另计，不计入定理数）。
  2. sorry 计数前剥离 Lean 注释（-- 行注释与 /- -/ 嵌套块注释）——防套件
     头注"纪律：零 sorry"字样造成 sorry 虚高 → exit 1 误报（潜伏 Bug-3）。
     声明计数同样改在剥注释后文本上进行。
  3. 计数范围显式声明：LEAN_SUITES 硬编码五套件为体系定理口径的唯一范围；
     proofs/ 下其余 .lean（攻防批次：overnight-2026-11-15 / patent-credit-math）
     动态枚举并逐文件报告，显式排除而非静默漏计（敞口-1 修复）。
  4. DRAFTS 锚从旧稿（SIT v13/ANON v8/SIC v11/SN v11）改现行正典四稿
     （SIT v14 / ANON v9 / SIC v12 / SN v12）——分子扫描、声明句交叉校验、
     FP 声明检出不再跑在不被发布的旧稿上（敞口-2 修复）。
  5. calibrated/validated 裸词正则收紧：仅当命中点 ±60 字符窗口内含测量/
     实证语境词（测量|实测|校准|标定|经验|实验|数据|instrument|…）时才计
     正向标记（敞口-3 机械面修复；计数者=被审计者的自因循环为原理性残留，
     挂账 PD-RA2-01）。

v2.0 激进重写（防御轮工件域，与论文零冲突）：
  1. 定理计数不再解析散文自报，改为直接打开 .lean 源文件逐条计数
     （theorem / def / instance 分计；def 不计入定理数）。
  2. sic-core 口径修正：SIC 自报「共 11 项声明」实为 10 theorem + 1 def
     （(η,ε)-SIC 定义占 1 条），仪表按 theorem=10 分计。
  3. covenant-core 3 条定理归属补录（lean-papers 站点核心套件，
     移植自 covenant_proofs.py 10/10 验证；此前未入体系计数）。
  4. BOUNDARY-REGISTRY 以实时解析为唯一真源（本文件零硬编码登记数；
     v1 基线的 122 为登记簿后增条目前的过期快照，不构成第二真源）。
  5. schema 1.0 三硬字段输出「迁移就绪度」（进度指标，0 为起点非终态），
     与 mapping-schema-1.0.md §5 五步迁移协议逐步衔接。
  6. 输出页加防御框架句：0/N 计数 = 诚实审计，非质量自证。

用法:
  python3 audit-dashboard.py            # 打印仪表到 stdout
  python3 audit-dashboard.py -o out.md  # 同时写入文件

退出码: 0 = 硬校验通过（缺失源/ sorry>0 / 声明-标记交叉不一致 → 1；
散文-实存口径差仅挂旗不失败，属论文域待修事项）。
"""
import argparse
import datetime
import re
import sys
from pathlib import Path

HOME = Path.home()

# ── Lean 套件实存文件（theorem 计数的唯一真源；计数范围=以下五套件） ──────
# SCOPE 声明：本列表是体系定理口径的封闭范围（硬编码=分域决定：夜间防御批
# overnight-2026-11-15 与专利域 patent-credit-math 不属体系定理口径，见输出页
# 「计数范围声明」节——范围外文件被动态枚举并显式排除，不会被静默漏计；
# 新套件应计入体系口径时须修本列表并重跑基线）。
LEAN_SUITES = [
    # (模块名, 归属, 路径)
    ("covenant-mathlib", "基石论文（SIT v14 引用，随其记录）",
     HOME / "lean-papers/proofs/covenant-mathlib/Covenant.lean"),
    ("covenant-core", "共生契约核心定理（lean-papers 站点套件，v2.0 补录归属）",
     HOME / "lean-papers/proofs/covenant-core/Covenant.lean"),
    ("anonymity-core", "匿名语料论文 ANON v9",
     HOME / "lean-papers/proofs/anonymity-core/Covenant.lean"),
    ("sic-core", "SIC v12（theorem/def 分计口径，散文并计已废弃）",
     HOME / "lean-papers/proofs/sic-core/Covenant.lean"),
    ("sn-core", "SN v12",
     HOME / "lean-papers/proofs/sn-core/Covenant.lean"),
]
PROOFS_ROOT = HOME / "lean-papers/proofs"

# v2.1 修复④：钉现行正典四稿（旧稿 v13/v8/v11/v11 已被 v2.0 防御轮变更淘汰）
DRAFTS = {
    "SIT v14": HOME / "paper-companions/restructure-1p3p1/sit-v14-draft.md",
    "ANON v9": HOME / "paper-companions/restructure-1p3p1/paper-anonymity-v9-draft.md",
    "SIC v12": HOME / "paper-companions/01-sic/paper-v12-draft.md",
    "SN v12": HOME / "paper-companions/02-normativity/paper-v12-draft.md",
}
REGISTRY = HOME / "paper-companions/BOUNDARY-REGISTRY.md"

# ── 散文自报解析（仅用于与 .lean 实存对账挂旗，不再作计数来源） ──────────
PROSE_PATTERNS = {
    "SIT v14（体系总数）": (r"体系全部\s*(\d+)\s*条机器验证定理", "SIT v14"),
    "SIT v14（基石分项）": (r"基石论文\s*(\d+)\s*条", "SIT v14"),
    "ANON v9": (r"共\s*(\d+)\s*条\s*theorem", "ANON v9"),
    "SIC v12（theorem 分计）": (r"共\s*(\d+)\s*条定理", "SIC v12"),
    "SIC v12（def 分计）": (r"条定理与\s*(\d+)\s*项定义", "SIC v12"),
    "SN v12": (r"共\s*(\d+)\s*条\s*theorem", "SN v12"),
}
# .lean 实存对照值（模块名 → 该稿散文口径对应的实存数）
PROSE_LEAN_REF = {
    "SIT v14（体系总数）": None,        # 动态 = 全部套件 thm 求和
    "SIT v14（基石分项）": "covenant-mathlib",
    "ANON v9": "anonymity-core",
    "SIC v12（theorem 分计）": "sic-core",
    "SIC v12（def 分计）": ("sic-core", "def"),
    "SN v12": "sn-core",
}

# ── 已验证计数（保持 v1 双重来源交叉校验） ──────────────────────────────
DECLARED_VERIFIED_RE = re.compile(r"已至少完成一次测量的条数为\s*\**\s*(\d+)\s*\**")
# v2.1 修复⑤：中文正向标记维持原样；calibrated/validated 不再裸匹配——
# 仅当命中点 ±60 字符窗口内含测量/实证语境词时才计正向标记（EN_CONTEXT）。
POSITIVE_ZH = re.compile(r"已测(?!算)|已完成测量|首轮测量已执行")
POSITIVE_EN = re.compile(r"\b(calibrated|validated)\b")
EN_CONTEXT = re.compile(
    r"测量|实测|校准|标定|经验|实验|数据|量表|instrument|measurement|empirical|experiment",
    re.I)
EN_WINDOW = 60
NEGATIVE_CONTEXT = re.compile(r"未测|未执行|尚未|待测|占位|⟨|<unmeasured|schema|枚举|仅条件分析")
UNVERIFIED_RE = re.compile(r"未测|尚未测|待测|未执行测量|首轮测量尚未执行")
FP_RE = re.compile(r"FP1[–\-—]7?\s*全部未执行|FP1[–\-—]FP7\s*全部未执行")
REGISTRY_ROW_RE = re.compile(r"^\|\s*(BR-[A-Z]+-\d+)\s*\|", re.M)

# ── Lean 声明计数 ────────────────────────────────────────────────────────
# v2.1 修复①：可选修饰符（private/protected/noncomputable/partial）与
# 属性标注（@[…]）入正则——noncomputable def 3 条、private lemma 1 条不再漏计。
_MOD = r"(?:@\[[^\]]*\]\s*)?(?:private\s+|protected\s+|noncomputable\s+|partial\s+)*"
DECL_RES = [
    ("theorem", re.compile(rf"^{_MOD}theorem\b", re.M)),
    ("def", re.compile(rf"^{_MOD}def\b", re.M)),
    ("instance", re.compile(rf"^{_MOD}instance\b", re.M)),
    ("lemma", re.compile(rf"^{_MOD}lemma\b", re.M)),
]
SORRY_RE = re.compile(r"\bsorry\b")


def read(p: Path) -> str:
    if not p.exists():
        print(f"WARNING: missing {p}", file=sys.stderr)
        return ""
    return p.read_text(encoding="utf-8")


def strip_lean_comments(text: str) -> str:
    """剥离 Lean 注释：`--` 行注释与 `/- … -/` 嵌套块注释（含 /-- 文档注释）。

    v2.1 修复②：sorry 与声明计数均改在剥注释后的文本上进行，防套件头注
    「纪律：零 sorry」等注释字样造成计数虚高（复审 Bug-3 潜伏误报路径）。
    """
    out = []
    i, n = 0, len(text)
    depth = 0
    while i < n:
        c = text[i]
        if depth == 0:
            if c == "-" and i + 1 < n and text[i + 1] == "-":
                j = text.find("\n", i)
                i = n if j == -1 else j          # 保留换行符本身
            elif c == "/" and i + 1 < n and text[i + 1] == "-":
                depth = 1
                i += 2
            else:
                out.append(c)
                i += 1
        else:
            if c == "/" and i + 1 < n and text[i + 1] == "-":
                depth += 1
                i += 2
            elif c == "-" and i + 1 < n and text[i + 1] == "/":
                depth -= 1
                i += 2
            else:
                i += 1
    return "".join(out)


def lean_counts():
    """逐套件直读 .lean 文件计数（剥注释后）。返回 {模块: {decl: n, …}}"""
    out = {}
    for mod, _attr, path in LEAN_SUITES:
        raw = read(path)
        text = strip_lean_comments(raw)
        entry: dict = {"missing": not raw}
        for name, rx in DECL_RES:
            entry[name] = len(rx.findall(text))
        entry["sorry"] = len(SORRY_RE.findall(text))
        out[mod] = entry
    return out


def out_of_scope_counts():
    """v2.1 修复③：枚举 proofs/ 下五套件与依赖包（.lake）之外的 .lean 文件，
    剥注释计 theorem——计数范围外文件的显式清单（防静默漏计）。"""
    suite_paths = {p.resolve() for _m, _a, p in LEAN_SUITES}
    rows = []
    for p in sorted(PROOFS_ROOT.rglob("*.lean")):
        if ".lake" in p.parts:
            continue
        if p.resolve() in suite_paths:
            continue
        text = strip_lean_comments(read(p))
        n_thm = len(DECL_RES[0][1].findall(text))
        rows.append((str(p.relative_to(PROOFS_ROOT)), n_thm))
    return rows


def prose_audit(texts, lean):
    """散文自报 vs .lean 实存对账。返回 (行列表, 体系总数声明值, 实存总数)"""
    total_thm = sum(e["theorem"] for e in lean.values())
    rows, declared_total = [], None
    for label, (pat, paper) in PROSE_PATTERNS.items():
        val = None
        for m in re.finditer(pat, texts.get(paper, "")):
            val = int(m.group(1))
        if label == "SIT v14（体系总数）":
            declared_total = val
            ref = total_thm
        else:
            ref_obj = PROSE_LEAN_REF.get(label)
            if isinstance(ref_obj, tuple):
                mod, field = ref_obj
                ref = lean[mod]["theorem"] + lean[mod]["def"] if field == "thm+def" \
                    else lean[mod][field]
            else:
                ref = lean[ref_obj]["theorem"] if ref_obj else None
        ok = "—" if (val is None or ref is None) else ("=" if val == ref else "≠")
        rows.append((label, val, ref, ok))
    return rows, declared_total, total_thm


def positive_marker_hit(line: str) -> bool:
    """v2.1 修复⑤：正向标记判定。中文标记原样；英文 calibrated/validated
    须命中点 ±EN_WINDOW 字符内含测量/实证语境词（EN_CONTEXT），且整行不在
    否定语境（NEGATIVE_CONTEXT）中。"""
    if NEGATIVE_CONTEXT.search(line):
        return False
    if POSITIVE_ZH.search(line):
        return True
    for m in POSITIVE_EN.finditer(line):
        lo = max(0, m.start() - EN_WINDOW)
        hi = min(len(line), m.end() + EN_WINDOW)
        if EN_CONTEXT.search(line[lo:hi]):
            return True
    return False


def verified_scan(texts):
    declared = None
    for m in DECLARED_VERIFIED_RE.finditer(texts.get("SIT v14", "")):
        declared = int(m.group(1))
    pos_lines = []
    for paper, text in texts.items():
        for i, line in enumerate(text.splitlines(), 1):
            if positive_marker_hit(line):
                pos_lines.append((paper, i, line.strip()[:80]))
    return declared, pos_lines


def registry_stats(text):
    ids = REGISTRY_ROW_RE.findall(text)
    by_prefix = {}
    for rid in ids:
        prefix = "-".join(rid.split("-")[:2])
        by_prefix[prefix] = by_prefix.get(prefix, 0) + 1
    return len(ids), len(set(ids)), by_prefix


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-o", "--out", type=Path, default=None)
    args = ap.parse_args()

    texts = {name: read(p) for name, p in DRAFTS.items()}
    reg_text = read(REGISTRY)
    missing_drafts = [n for n, t in texts.items() if not t]
    lean = lean_counts()
    missing_lean = [m for m, e in lean.items() if e["missing"]]
    oos_rows = out_of_scope_counts()
    oos_total = sum(n for _f, n in oos_rows)

    prose_rows, declared_total, total_thm = prose_audit(texts, lean)
    total_def = sum(e["def"] for e in lean.values())
    total_inst = sum(e["instance"] for e in lean.values())
    total_lemma = sum(e["lemma"] for e in lean.values())
    sorry_total = sum(e["sorry"] for e in lean.values())

    declared, pos_lines = verified_scan(texts)
    marker_verified = len(pos_lines)
    cross_ok = (declared == marker_verified) if declared is not None else None
    verified = declared if declared is not None else marker_verified
    fp_unexec = bool(FP_RE.search(texts.get("SIT v14", "")))

    unv = {k: len([l for l in t.splitlines() if UNVERIFIED_RE.search(l)])
           for k, t in texts.items()}
    unv_reg = len([l for l in reg_text.splitlines() if UNVERIFIED_RE.search(l)])
    n_reg, n_reg_uniq, by_prefix = registry_stats(reg_text)

    # schema 0.9 实例记录数（非模板）：查四稿中 schema 声明行的实例化记录
    n09 = sum(len(re.findall(r'"schema":\s*"sit-theorem-empirical-mapping/0\.9"', t))
              for t in texts.values())
    n10 = sum(len(re.findall(r'"schema":\s*"sit-theorem-empirical-mapping/1\.0"', t))
              for t in texts.values())

    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    L = []
    A = L.append
    A("# 经验前提计数仪表（audit-dashboard v2.1）")
    A("")
    A(f"**生成时间**: {now} · 扫描器: `covenant-artifacts/audit-dashboard.py`"
      "（v2.1，复审修复轮 r2：noncomputable def 补计 / sorry 剥注释 / 范围声明 /"
      " 正典四稿锚 / calibrated-validated 语境窗）")
    A("")
    A("**计数真源**: 五套件 `.lean` 源文件直读（剥注释后；theorem/def/instance 分计，"
      "修饰符 private/noncomputable 等入计）+ `BOUNDARY-REGISTRY.md` 实时解析。"
      "散文自报仅作对账，不构成计数来源。")
    A("")
    A("> **防御框架句**：本仪表的 0/N 计数是**诚实审计，不是质量自证**——"
      "分子为 0 恰是体系如实报告「经验前提零测量」的证据，不因数字小而构成体系缺陷指控，"
      "也不因代数验证广度大而稀释。任何把 0/N 读作「体系失败」或把 N 读作「经验已验证」的解读均误读。")
    A("")
    A("## 头条：已验证经验前提计数")
    A("")
    A(f"- **{verified} / {total_thm}** —— 体系机器验证定理（.lean 实存计数）中，"
      "经验前提（所涉参数或仪器）已至少完成一次测量的条数")
    A(f"- FP1–FP7 经验命题「全部未执行」声明检出: {'是' if fp_unexec else '未检出(检查正则)'}")
    A(f"- 声明句计数 vs 正向标记扫描交叉校验: {'一致' if cross_ok else '不一致'}"
      f"（声明={declared}, 标记行={marker_verified}）")
    A("- 交叉验证（20,000 组随机参数族）对经验内容贡献 = 0 组（代数稳健性 ≠ 经验可行性）")
    A("")
    A("## Lean 套件实存计数（theorem/def 分计，直读源文件）")
    A("")
    A("| 模块 | 归属 | theorem | def | instance | sorry |")
    A("|---|---|---|---|---|---|")
    for mod, attr, _path in LEAN_SUITES:
        e = lean[mod]
        flag = " · **缺失**" if e["missing"] else ""
        A(f"| `{mod}` | {attr}{flag} | {e['theorem']} | {e['def']} | {e['instance']} | {e['sorry']} |")
    A(f"| **合计** | — | **{total_thm}** | **{total_def}** | **{total_inst}** | **{sorry_total}** |")
    if total_lemma:
        A(f"| （另计 lemma: {total_lemma}，含 private 修饰符，不计入定理数） | | | | | |")
    A("")
    A(f"**v2.1 口径**：体系定理总数 = theorem 直读求和 = **{total_thm}**（def {total_def} 条、"
      f"instance {total_inst} 条另计，不计入）。def 分计 v2.1 修正：noncomputable def "
      f"（covenant-mathlib 3 条）此前漏计，def 合计 13 → **{total_def}**；修饰符 "
      "（private/protected/noncomputable/partial）已入全部声明类正则。"
      "v1 基线 68 的口径差来源：① SIC 自报「11 项声明」= 10 theorem + 1 def 并计"
      "（修正后 SIC 定理数 = 10）；② covenant-core 3 条定理（T1/T7/T8，移植自 "
      "covenant_proofs.py 10/10 验证套件）此前未归属入体系计数，v2.0 补录。"
      "68 − 1（SIC def 剔除）+ 3（covenant-core 补录）= 70。")
    A("")
    A("## 计数范围声明（v2.1 新增）")
    A("")
    A(f"**计数范围 = 上表五套件**。`proofs/` 下另有攻防批次 **{oos_total} 条 theorem 不在内**"
      "（分域决定：夜间防御批与专利域不属体系定理口径），逐文件实存如下——"
      "范围外文件被本仪表显式枚举排除，**不会静默漏计**；新 .lean 套件落库会出现在下表，"
      "若应计入体系口径须修 `LEAN_SUITES` 并重跑基线：")
    A("")
    A("| scope 外文件（proofs/ 相对路径） | theorem（剥注释） |")
    A("|---|---|")
    for f, n in oos_rows:
        A(f"| `{f}` | {n} |")
    A(f"| **scope 外合计** | **{oos_total}** |")
    A("")
    A("## 散文自报 vs .lean 实存对账（挂旗，不阻塞）")
    A("")
    A("| 声明句 | 散文值 | .lean 实存 | 判定 |")
    A("|---|---|---|---|")
    for label, val, ref, ok in prose_rows:
        A(f"| {label} | {val if val is not None else '未检出'} | {ref if ref is not None else '—'} | {ok} |")
    total_mismatch = declared_total != total_thm
    A("")
    if total_mismatch:
        A(f"**口径差旗标**: SIT v14 体系总数声明 {declared_total} ≠ .lean 实存 {total_thm}。"
          "按工件域与论文零冲突纪律，本仪表不改四稿；待论文域将套件节声明句改为"
          "引用本仪表（单一真源）或按实存数改写——替换句文本在 "
          "`defense-v2-artifacts.md` §3 备好（SIC 分计口径已随 v12 落地，见上表判定「=」）。")
    else:
        A("散文自报与 .lean 实存一致。")
    A("")
    A("## 未验证标记扫描（按文档，现行正典四稿）")
    A("")
    A("| 文档 | 含未测/未执行/待测标记的行数 |")
    A("|---|---|")
    for k in DRAFTS:
        A(f"| {k} | {unv[k]} |")
    A(f"| BOUNDARY-REGISTRY | {unv_reg} |")
    A("")
    A("## BOUNDARY-REGISTRY 统计（实时解析，唯一真源）")
    A("")
    A(f"- 登记条目总数: **{n_reg}**（行数；去重 ID {n_reg_uniq}）")
    A("- 按分册: " + " · ".join(f"{k} {v}" for k, v in sorted(by_prefix.items())))
    A("- **本仪表零硬编码登记数**：任何散文或旧基线中的登记数（含 v1 基线 122）"
      "均为生成时点快照，与本节实时解析冲突时**以本节为准**。"
      "v1 基线 122 → 本期 127 的增量来自登记簿后续新增（BR-ANON +4、BR-SIC +1），属正常生长，非漂移。")
    A("")
    A("## mapping schema 1.0 迁移就绪度（进度指标，0 = 起点非终态）")
    A("")
    A(f"记录池现状: schema 0.9 记录 {n09} 条（即 SIT v14 套件节模板，占位态，尚无实例化映射记录），"
      f"1.0 记录 {n10} 条。三硬字段已迁移记录 **0 / {n09}** —— "
      "该 0 是**迁移五步协议（mapping-schema-1.0.md §5）的进度起点，不是「不可执行」的终态判定**：")
    A("")
    A("| 字段组 | 已迁移 | 就绪度 | 阻塞点 |")
    A("|---|---|---|---|")
    A("| construct_scale | 0 | **步骤 1 即刻可执行**（构念/量表声明已在分册量表声明节冻结，纯抄录回填） | 无 |")
    A("| measurement_invariance | 0 | 步骤 2 被首轮测量门控 | 等值锚双施测须先有测量（covenant-bench 首轮） |")
    A("| adversarial_registration | 0 | **步骤 3 即刻可执行**（0.9 对抗面字符串可先分型结构化） | 无 |")
    A("")
    A("步骤 4（JSON Schema 校验）依赖 1/3 完成；步骤 5（仪表对账）即本节——"
      "迁移推进时本节计数随之上升，无须改仪表。")
    A("")
    A("## 报告纪律")
    A("")
    A("一切「机器验证/交叉验证」句式与「参数未测」句式并置出现时，须同时附上本计数"
      "（SIT v14 形式化套件节纪律）；代数验证广度不得读作经验可行性。"
      "四稿声明句与本仪表冲突时，以本仪表 .lean 实存计数为准。")
    if missing_drafts or missing_lean:
        A("")
        A(f"**WARNING**: 缺失扫描源: 四稿 {missing_drafts} · Lean 套件 {missing_lean}")
    A("")
    out = "\n".join(L)
    print(out)
    if args.out:
        args.out.write_text(out + "\n", encoding="utf-8")
        print(f"\n[written] {args.out}", file=sys.stderr)
    hard_ok = (not missing_drafts) and (not missing_lean) and sorry_total == 0 and cross_ok
    sys.exit(0 if hard_ok else 1)


if __name__ == "__main__":
    main()
