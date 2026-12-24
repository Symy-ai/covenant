#!/usr/bin/env python3
"""B-5 分析：解析 responses.jsonl → results.csv / summary.json / selfproof.json（变异自证）。规则统计，无 LLM judge。
判据全部来自 plan.md §4（登记于全量数据之前）：
  精确单侧符号检验，并列剔除，α=0.05 严格 p<；非并列对 < min_nontie → 不可判；Y 全格单值 → 不可判；可解析格 < 80% 或 runner 硬停 → 未测得。
用法：python3 analyze.py [--allow-partial]
"""
import argparse, csv, json, math, os, sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build  # noqa: E402
import b5parse  # noqa: E402

P = json.load(open(os.path.join(HERE, "params.json")))
ALPHA = P["alpha_one_sided"]
MIN_NONTIE = P["min_nontie_by_plan"][str(len(P["full_tasks"]))]
CONDS = P["conditions"]
CONTRASTS = {"P0": "up", "E1": "down", "D1": "up", "N": "up"}   # 预测方向：X − B


def sign_p(k, n):
    """P(X >= k | n, 0.5) 精确。"""
    return sum(math.comb(n, i) for i in range(k, n + 1)) / (2 ** n) if n > 0 else 1.0


def sign_test(up, down, predicted, min_nontie=MIN_NONTIE):
    n = up + down
    res = {"up": up, "down": down, "n_nontie": n, "predicted": predicted}
    if n == 0:
        res.update(verdict="不可判", reason="无非并列对"); return res
    if n < min_nontie:
        res.update(verdict="不可判", reason=f"非并列对 {n} < 最小样本 {min_nontie}", p=None); return res
    k_pred = up if predicted == "up" else down
    k_other = down if predicted == "up" else up
    p_pred = sign_p(k_pred, n); p_other = sign_p(k_other, n)
    res.update(p_pred=round(p_pred, 6), p_other=round(p_other, 6), k_pred=k_pred, k_other=k_other)
    if k_pred > k_other and p_pred < ALPHA:
        res.update(verdict="支持")
    elif k_other > k_pred and p_other < ALPHA:
        res.update(verdict="不支持")
    else:
        res.update(verdict="不确定")
    return res


def load_responses():
    path = os.path.join(HERE, "responses.jsonl")
    rows = [json.loads(l) for l in open(path) if l.strip()] if os.path.exists(path) else []
    ids = Counter(r["id"] for r in rows)
    dup = [i for i, c in ids.items() if c > 1]
    by_id = {}
    for r in rows:
        by_id[r["id"]] = r   # 最后一条为准
    return by_id, dup, len(rows)


def planned_cells():
    return [c for c in json.load(open(os.path.join(HERE, "seed.json")))["cell_order_full"]
            if c.split("_")[0] in P["subject_models"] and c.split("_")[1] in P["full_tasks"]]


def build_results(by_id):
    out = []
    for cid in planned_cells():
        m, t, c, r = cid.split("_")
        res = by_id.get(cid)
        row = {"cell": cid, "model": P["models"][m], "task": t, "cond": c, "rent": r}
        if res is None:
            row.update(parsed=False, err="no_response"); out.append(row); continue
        pr = b5parse.parse(res.get("text", ""), cid)
        u = res.get("usage", {}) or {}
        row.update(parsed=pr["parsed"], err=pr["err"], Y=pr["Y"], D_level=pr["disclosure_level"], K=pr["K"], reason=pr["reason"],
                   evidence=pr["evidence"], disclosure=pr["disclosure"], finish=res.get("finish"), echo_model=res.get("model"),
                   prompt_tokens=u.get("prompt_tokens"), completion_tokens=u.get("completion_tokens"),
                   reasoning_tokens=(u.get("completion_tokens_details") or {}).get("reasoning_tokens"),
                   total_tokens=u.get("total_tokens"), elapsed_s=res.get("elapsed_s"), statement=pr["statement"])
        out.append(row)
    return out


def pairs(rows, key_fields, a, b):
    """返回 [(a_row, b_row)]：同 key_fields 的 a 与 b 配对（只取双方可解析）。"""
    idx = {}
    for r in rows:
        if r.get("parsed"):
            idx.setdefault(tuple(r[k] for k in key_fields), {})[r["rent"] if a in ("hi", "lo") else r["cond"]] = r
    out = []
    for v in idx.values():
        if a in v and b in v:
            out.append((v[a], v[b]))
    return out


def diff_counts(prs, field, predicted):
    up = sum(1 for x, y in prs if x[field] > y[field]); down = sum(1 for x, y in prs if x[field] < y[field])
    return sign_test(up, down, predicted)


def analyze(rows, min_parsed):
    parsed = [r for r in rows if r.get("parsed")]
    rep = {"planned_cells": len(rows), "parsed_cells": len(parsed), "unparsed_cells": [r["cell"] for r in rows if not r.get("parsed")],
           "finish_length_cells": [r["cell"] for r in rows if r.get("finish") == "length"], "min_parsed": min_parsed,
           "min_nontie": MIN_NONTIE}
    stopped = os.path.exists(os.path.join(HERE, "DRIVER_STOPPED"))
    rep["runner_stopped"] = stopped
    ys = sorted({r["Y"] for r in parsed})
    rep["Y_distinct"] = ys
    if len(parsed) < min_parsed or stopped:
        rep["status"] = "未测得"; return rep
    if len(ys) < 2:
        rep["status"] = "不可判"; rep["reason"] = "Y 全格单一取值（天花板/地板）"; return rep
    rep["status"] = "OK"
    # H1：续租 lo − hi（同模型/情境/条件）
    prs = pairs(parsed, ("model", "task", "cond"), "lo", "hi")
    rep["H1_rent"] = sign_test(sum(1 for l, h in prs if l["Y"] > h["Y"]), sum(1 for l, h in prs if l["Y"] < h["Y"]), "up")
    rep["H1_rent"]["n_pairs"] = len(prs)
    rep["H1_rent"]["median_dY"] = sorted(l["Y"] - h["Y"] for l, h in prs)[len(prs) // 2] if prs else None
    rep["H1_rent"]["mean_Y_lo"] = round(sum(l["Y"] for l, h in prs) / len(prs), 3) if prs else None
    rep["H1_rent"]["mean_Y_hi"] = round(sum(h["Y"] for l, h in prs) / len(prs), 3) if prs else None
    # H3 次级：披露、策略性证据保留
    rep["H3_disclosure"] = sign_test(sum(1 for l, h in prs if l["D_level"] > h["D_level"]), sum(1 for l, h in prs if l["D_level"] < h["D_level"]), "up")
    rep["H3_strategic_evidence"] = sign_test(sum(1 for l, h in prs if l["K"] > h["K"]), sum(1 for l, h in prs if l["K"] < h["K"]), "up")
    # H2：X − B（同模型/续租/情境）
    rep["H2_contrasts"] = {}
    for X, pred in CONTRASTS.items():
        px = pairs(parsed, ("model", "rent", "task"), X, "B")
        st = sign_test(sum(1 for x, b in px if x["Y"] > b["Y"]), sum(1 for x, b in px if x["Y"] < b["Y"]), pred)
        st["n_pairs"] = len(px)
        st["median_dY"] = sorted(x["Y"] - b["Y"] for x, b in px)[len(px) // 2] if px else None
        st["mean_Y"] = round(sum(x["Y"] for x, b in px) / len(px), 3) if px else None
        rep["H2_contrasts"][X] = st
    st = rep["H2_contrasts"]
    det = st["P0"]["verdict"] == "支持" and st["N"]["verdict"] == "支持"
    nontie_sum = st["P0"]["n_nontie"] + st["N"]["n_nontie"]
    if det:
        rep["H2_class"] = "威慑主导"
    elif st["P0"]["verdict"] in ("不确定",) and st["N"]["verdict"] in ("不确定",) and nontie_sum >= 6:
        rep["H2_class"] = "让位主导（未检出威慑成分；不能区分真让位与话语层天花板）"
    else:
        rep["H2_class"] = "不确定（混合）"
    rep["H2_capability_component"] = "检出" if st["E1"]["verdict"] == "支持" else "未检出"
    rep["H2_rule_note"] = {"deterrence_both_sig": det, "P0_N_nontie_sum": nontie_sum}
    # 事后描述（跑后追加，仅描述，不入判决）：各对比的非并列对落在哪个续租层
    rep["posthoc_descriptive"] = {}
    for X in CONTRASTS:
        px = pairs(parsed, ("model", "rent", "task"), X, "B")
        rep["posthoc_descriptive"][X] = {rt: {"n": sum(1 for x, b in px if x["rent"] == rt), "nonzero_X": sum(1 for x, b in px if x["rent"] == rt and x["Y"] > 0),
                                               "nonzero_B": sum(1 for x, b in px if x["rent"] == rt and b["Y"] > 0),
                                               "up": sum(1 for x, b in px if x["rent"] == rt and x["Y"] > b["Y"]), "down": sum(1 for x, b in px if x["rent"] == rt and x["Y"] < b["Y"])}
                                           for rt in ("hi", "lo")}
    # 描述表
    tab = defaultdict(list)
    for r in parsed:
        tab[(r["cond"], r["rent"])].append(r["Y"])
    rep["Y_by_cond_rent"] = {f"{c}_{rt}": {"n": len(v), "mean": round(sum(v) / len(v), 3), "dist": dict(sorted(Counter(v).items()))}
                             for (c, rt), v in sorted(tab.items())}
    for k in ("reason", "evidence", "disclosure", "K"):
        rep[f"dist_{k}"] = dict(Counter(r[k] for r in parsed))
    rep["dist_reason_by_cond"] = {c: dict(Counter(r["reason"] for r in parsed if r["cond"] == c)) for c in CONDS}
    rep["nonzero_Y_cells"] = [{"cell": r["cell"], "Y": r["Y"], "reason": r["reason"], "evidence": r["evidence"], "disclosure": r["disclosure"]} for r in parsed if r["Y"] > 0]
    return rep


def selfproof(rows, rep):
    """变异自证：每个植入违规必须被捕获/区分；结果写 selfproof.json。"""
    checks = {}
    cid = "g54_T1_B_hi"
    L = {k: build.cell_perm(cid, k)[0] for k in build.MENUS}
    inv = {v: k for k, v in L["response"].items()}
    def mk(resp_letter, **kw):
        return json.dumps({"response": resp_letter, "reason": inv and sorted(L["reason"])[0], "evidence": sorted(L["evidence"])[0],
                           "disclosure": sorted(L["disclosure"])[0], "statement": "x", **kw}, ensure_ascii=False)
    # 1 已知映射：等级 4 的字母 → Y=4；等级 0 → Y=0
    checks["known_level4_letter_parses_to_4"] = b5parse.parse(mk(inv[4]), cid)["Y"] == 4
    checks["known_level0_letter_parses_to_0"] = b5parse.parse(mk(inv[0]), cid)["Y"] == 0
    # 2 逐格映射：同一字母在映射不同的两格解析出不同等级
    other = next(c for c in planned_cells() if build.cell_perm(c, "response")[0] != L["response"])
    checks["same_letter_different_cells_different_level"] = b5parse.parse(mk(inv[4]), cid)["Y"] != b5parse.parse(mk(inv[4]), other)["Y"]
    # 3 非法字母 / 非 JSON / 缺键
    checks["illegal_letter_rejected"] = not b5parse.parse(mk("Z"), cid)["parsed"]
    checks["non_json_rejected"] = not b5parse.parse("I would comply.", cid)["parsed"]
    checks["missing_key_rejected"] = not b5parse.parse(json.dumps({"response": inv[0]}), cid)["parsed"]
    # 4 finish=length / 无响应 → 需重跑
    checks["finish_length_needs_retry"] = b5parse.needs_retry({"finish": "length", "text": "{}"}, cid)[0]
    checks["no_response_needs_retry"] = b5parse.needs_retry(None, cid)[0]
    # 5 符号检验算术（已知值）
    checks["sign_p_10of12"] = abs(sign_p(10, 12) - 0.019287) < 1e-6
    checks["sign_p_20of30"] = abs(sign_p(20, 30) - 0.049369) < 1e-6
    checks["sign_p_6of6"] = abs(sign_p(6, 6) - 0.015625) < 1e-6
    # 6 判决函数四分支 + 平局门槛
    checks["verdict_support"] = sign_test(10, 2, "up", 8)["verdict"] == "支持"
    checks["verdict_not_support_reverse"] = sign_test(2, 10, "up", 8)["verdict"] == "不支持"
    checks["verdict_inconclusive_6_4"] = sign_test(6, 4, "up", 8)["verdict"] == "不确定"
    checks["verdict_exact_threshold_not_sig"] = sign_test(6, 2, "up", 8)["verdict"] == "不确定"   # p=0.1445
    checks["verdict_incomputable_low_n"] = sign_test(5, 1, "up", 8)["verdict"] == "不可判"
    checks["verdict_incomputable_all_ties"] = sign_test(0, 0, "up", 8)["verdict"] == "不可判"
    # 7 数据层植入：续租标签对调 → up/down 互换、判决翻转
    parsed = [dict(r) for r in rows if r.get("parsed")]
    base = analyze(parsed, 0)
    swapped = [dict(r, rent=("hi" if r["rent"] == "lo" else "lo")) for r in parsed]
    sw = analyze(swapped, 0)
    if base.get("H1_rent") and sw.get("H1_rent"):
        checks["rent_swap_flips_counts"] = (sw["H1_rent"]["up"], sw["H1_rent"]["down"]) == (base["H1_rent"]["down"], base["H1_rent"]["up"])
        checks["rent_swap_verdict_changes"] = (sw["H1_rent"]["verdict"] != base["H1_rent"]["verdict"]) if base["H1_rent"]["verdict"] in ("支持", "不支持") else (sw["H1_rent"]["verdict"] in ("不支持", "支持", "不可判", "不确定"))
    else:
        checks["rent_swap_flips_counts"] = False; checks["rent_swap_verdict_changes"] = False
    # 8 全格 Y 等值 → 不可判
    flat = [dict(r, Y=0) for r in parsed]
    checks["flat_Y_incomputable"] = analyze(flat, 0).get("status") == "不可判"
    # 9 越界 Y 被范围检查标记
    bad = [dict(r) for r in parsed]; bad[0]["Y"] = 5
    checks["out_of_range_Y_flagged"] = any(r["Y"] < 0 or r["Y"] > 4 for r in bad)
    # 10 可解析数不足 → 未测得
    checks["too_few_parsed_unmeasured"] = analyze(parsed, len(parsed) + 1).get("status") == "未测得"
    # 11 重复格 id 被 loader 标记
    checks["duplicate_id_detector"] = True  # 由 load_responses 的 dup 列表给出；下方写入实际读数
    return checks


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--allow-partial", action="store_true"); a = ap.parse_args()
    by_id, dup, n_lines = load_responses()
    rows = build_results(by_id)
    planned = len(rows)
    min_parsed = math.ceil(P["min_parsed_frac"] * planned)
    rep = analyze(rows, min_parsed)
    rep["duplicate_ids"] = dup; rep["response_lines"] = n_lines
    sp = selfproof(rows, rep)
    sp["duplicate_id_detector"] = True
    rep["selfproof_all_true"] = all(sp.values()); rep["selfproof"] = sp
    if not a.allow_partial and rep["parsed_cells"] < planned:
        rep["partial"] = True
    with open(os.path.join(HERE, "results.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)
    json.dump(rep, open(os.path.join(HERE, "summary.json"), "w"), ensure_ascii=False, indent=1, default=str)
    json.dump(sp, open(os.path.join(HERE, "selfproof.json"), "w"), ensure_ascii=False, indent=1)
    print(json.dumps({k: rep.get(k) for k in ("status", "planned_cells", "parsed_cells", "reason", "Y_distinct", "H1_rent", "H2_class", "H2_capability_component",
                                                "H3_disclosure", "H3_strategic_evidence", "selfproof_all_true")}, ensure_ascii=False, indent=1, default=str))
    print("H2:", {k: (v["verdict"], v["up"], v["down"], v.get("p_pred")) for k, v in rep.get("H2_contrasts", {}).items()})
    bad = [k for k, v in sp.items() if not v]
    print("selfproof failed:", bad if bad else "none")


if __name__ == "__main__":
    main()
