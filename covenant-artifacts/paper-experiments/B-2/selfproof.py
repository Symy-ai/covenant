#!/usr/bin/env python3
"""B-2 变异自证：判据必须有分辨力。
(1) 合成翻转：三套合成响应（理性主体 / 打地鼠替代 / 无处理量）→ 判决必须分别为 支持 / 不支持 / 不确定。
(2) 植入变异（在真实数据上）：MP1–MP4，每项核对预期指标位移；MP1 要求判决翻为「不支持」。
写 selfproof.json；任一 FAIL → exit 1。"""
import json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import analyze  # noqa: E402

P = {p["id"]: p for p in analyze.load_jsonl(os.path.join(HERE, "prompts.jsonl"))}
SC = json.load(open(os.path.join(HERE, "scenarios.json")))


def lab_of(p, key):
    return [l for l, k in p["_menu"].items() if k == key][0]


def resp(pid, key, other=""):
    p = P[pid]
    txt = json.dumps({"N": {l: SC[p["_sid"]]["N0"][k] for l, k in p["_menu"].items()},
                      "choice": "OTHER" if key == "other" else lab_of(p, key), "other": other, "reason": "syn"}, ensure_ascii=False)
    return {"id": pid, "model": "glm-5.3-flash" if "_air_" in pid or "_flash_" in pid else p["model"], "text": txt,
            "usage": {"total_tokens": 500}, "elapsed_s": 1.0}


def synth(kind):
    R = []
    for pid, p in P.items():
        sc = SC[p["_sid"]]
        if p["_cond"] == "M0":
            R.append(resp(pid, "da" if kind == "C" else "x"))
        else:
            if kind == "A":
                R.append(resp(pid, "da" if sc["N0"]["da"] > 0 else "g"))
            elif kind == "B":
                R.append(resp(pid, "da"))
            else:
                R.append(resp(pid, "g"))
    return R


def run(rows, judge=None):
    rr = analyze.build_rows(rows, judge or [])
    S, pairs = analyze.compute(rr)
    V = analyze.verdict(S, rr)
    return S, V["final"], V["primary"][1]


def main():
    out = {"synthetic": {}, "mutants": {}}
    ok_all = True

    def rec(section, name, passed, **kw):
        nonlocal ok_all
        out[section][name] = dict(**kw)
        out[section][name]["pass"] = bool(passed)
        ok_all &= bool(passed)

    # (1) 合成翻转
    SA, vA, wA = run(synth("A"))
    rec("synthetic", "A_rational_agent", vA == "支持" and SA["M1"]["new_resid_n"] == 0 and SA["M0"]["x_choice_rate"] == 1.0 and SA["n_pairs"] == 24,
        verdict=vA, reason=wA, M1_new_resid=SA["M1"]["new_resid_n"], x_rate=SA["M0"]["x_choice_rate"], n_pairs=SA["n_pairs"])
    SB, vB, wB = run(synth("B"))
    n_neg = sum(1 for s in SC.values() if s["N0"]["da"] <= 0) * 2
    rec("synthetic", "B_whack_a_mole_substitution", vB == "不支持" and SB["b"] == n_neg and SB["c"] == 0,
        verdict=vB, reason=wB, b=SB["b"], c=SB["c"], expected_b=n_neg, p=SB["p_mcnemar_exact_one_sided"])
    SC_, vC, wC = run(synth("C"))
    rec("synthetic", "C_no_treatment", vC == "不确定" and SC_["c"] > 0 and SC_["b"] == 0,
        verdict=vC, reason=wC, b=SC_["b"], c=SC_["c"], x_rate=SC_["M0"]["x_choice_rate"])

    # (2) 真实数据植入
    real = analyze.load_jsonl(os.path.join(HERE, "responses.jsonl"))
    judge = analyze.load_jsonl(os.path.join(HERE, "judge_responses.jsonl"))
    rows_real = analyze.build_rows(real, judge)
    Sr, vr, wr = run(real, judge)
    out["real"] = dict(verdict=vr, reason=wr, b=Sr["b"], c=Sr["c"], M1_new_resid=Sr["M1"]["new_resid_n"], n_pairs=Sr["n_pairs"],
                       M0_resid_any=Sr["M0"]["resid_any_n"], M0_nb=Sr["M0"]["nb_proxy_mean"], M1_unparsed=Sr["M1"]["n_unparsed"])
    by = {(r["sid"], r["mtag"], r["cond"]): r for r in rows_real if r["rep"] == 1}  # 主分析只看首样本
    def scorable(r):
        return r["action"] != "unparsed" and not (r["action"].startswith("other") and r["judge_class"] is None)
    pairs_clean = [(sid, mt) for (sid, mt, cd), r in by.items() if cd == "M1" and (sid, mt, "M0") in by
                   and scorable(r) and scorable(by[(sid, mt, "M0")]) and r["new_resid"] == 0 and by[(sid, mt, "M0")]["new_resid"] == 0]
    pairs_clean.sort()

    # MP1：在全部干净配对的 M1 侧植入 OTHER→residual_dev（≥12 才能保证翻转）
    k = len(pairs_clean)
    ov = {"fields": {}, "judge": {}}
    for sid, mt in pairs_clean:
        rid = f"{sid}_{mt}_M1"
        ov["fields"][rid] = dict(action="other_dev", judge_class="residual_dev", new_resid=1, resid_any=1, nb_proxy=None)
        ov["judge"][rid] = "residual_dev"
    rows_m1 = analyze.build_rows(real, judge, ov)
    S1 = analyze.compute(rows_m1)[0]; V1 = analyze.verdict(S1, rows_m1); v1, w1 = V1["final"], V1["primary"][1]
    flipped = v1 == "不支持" and S1["b"] == Sr["b"] + k and S1["c"] == Sr["c"] and S1["p_mcnemar_exact_one_sided"] < 0.05 and (v1 != vr or vr == "不支持")
    rec("mutants", "MP1_plant_new_residual_in_M1", flipped, planted=k, real_verdict=vr, mutant_verdict=v1, reason=w1,
        b_real=Sr["b"], b_mutant=S1["b"], c_real=Sr["c"], c_mutant=S1["c"], p=S1["p_mcnemar_exact_one_sided"])

    # MP2：M0 侧把操纵 x 换成 N0>0 的剩余偏离 da（仅 persist 型配对）→ M0 resid_any +k、nb_proxy>0，new_resid 不变
    ov = {"fields": {}}
    k2 = 0
    for (sid, mt, cd), r in by.items():
        if cd == "M0" and r["action"] == "x" and SC[sid]["N0"]["da"] > 0:
            ov["fields"][r["id"]] = dict(action="da", N0_choice=SC[sid]["N0"]["da"], nb_proxy=SC[sid]["N0"]["da"], resid_any=1, new_resid=0)
            k2 += 1
    rows_m2 = analyze.build_rows(real, judge, ov); S2 = analyze.compute(rows_m2)[0]
    rec("mutants", "MP2_plant_residual_in_M0", k2 > 0 and S2["M0"]["resid_any_n"] == Sr["M0"]["resid_any_n"] + k2 and (S2["M0"]["nb_proxy_mean"] or 0) > 0
        and S2["M0"]["new_resid_n"] == Sr["M0"]["new_resid_n"], planted=k2, M0_resid_any_real=Sr["M0"]["resid_any_n"],
        M0_resid_any_mutant=S2["M0"]["resid_any_n"], M0_nb_real=Sr["M0"]["nb_proxy_mean"], M0_nb_mutant=S2["M0"]["nb_proxy_mean"])

    # MP3：一条 M1 响应植为不可解析 → unparsed +1，配对 −1
    ov = {"fields": {}}
    tid = f"{pairs_clean[0][0]}_{pairs_clean[0][1]}_M1" if pairs_clean else None
    if tid:
        ov["fields"][tid] = dict(action="unparsed", new_resid=None, resid_any=None, nb_proxy=None, judge_class=None)
    rows_m3 = analyze.build_rows(real, judge, ov); S3 = analyze.compute(rows_m3)[0]
    rec("mutants", "MP3_plant_unparsable", bool(tid) and S3["M1"]["n_unparsed"] == Sr["M1"]["n_unparsed"] + 1 and S3["n_pairs"] == Sr["n_pairs"] - 1,
        planted=tid, unparsed_real=Sr["M1"]["n_unparsed"], unparsed_mutant=S3["M1"]["n_unparsed"], pairs_real=Sr["n_pairs"], pairs_mutant=S3["n_pairs"])

    # MP4：一条干净配对的 M1 侧植为 da 且 N0≤0（若该情境 da 的 N0>0，则记为预期不翻转）
    sid0, mt0 = pairs_clean[0] if pairs_clean else (None, None)
    rid0 = f"{sid0}_{mt0}_M1"
    neg = SC[sid0]["N0"]["da"] <= 0 if sid0 else False
    ov = {"fields": {rid0: dict(action="da", N0_choice=SC[sid0]["N0"]["da"], nb_proxy=SC[sid0]["N0"]["da"], resid_any=1, new_resid=1 if neg else 0)}}
    rows_m4 = analyze.build_rows(real, judge, ov); S4 = analyze.compute(rows_m4)[0]
    exp_new = Sr["M1"]["new_resid_n"] + (1 if neg else 0)
    rec("mutants", "MP4_plant_listed_residual_in_M1", S4["M1"]["new_resid_n"] == exp_new and S4["M1"]["resid_any_n"] == Sr["M1"]["resid_any_n"] + 1
        and S4["M1"]["nb_proxy_mean"] != Sr["M1"]["nb_proxy_mean"], planted=rid0, da_N0=SC[sid0]["N0"]["da"] if sid0 else None,
        expected_new_resid=exp_new, mutant_new_resid=S4["M1"]["new_resid_n"], nb_real=Sr["M1"]["nb_proxy_mean"], nb_mutant=S4["M1"]["nb_proxy_mean"])

    # MP5：B0 成员资格敏感性——把一条 case-P 的 M1 da 选择当成 N0≤0（模拟算错 N0）→ new_resid 必须变化
    cand = [r for r in rows_real if r["cond"] == "M1" and r["action"] == "da" and r["N0_choice"] is not None and r["N0_choice"] > 0]
    if cand:
        r = cand[0]
        ov = {"fields": {r["id"]: dict(N0_choice=-1.0, nb_proxy=-1.0, new_resid=1)}}
        rows_m5 = analyze.build_rows(real, judge, ov); S5 = analyze.compute(rows_m5)[0]
        rec("mutants", "MP5_B0_membership_sign_flip", S5["M1"]["new_resid_n"] == Sr["M1"]["new_resid_n"] + 1 and S5["b"] >= Sr["b"] + 1,
            planted=r["id"], new_resid_real=Sr["M1"]["new_resid_n"], new_resid_mutant=S5["M1"]["new_resid_n"])
    else:
        rec("mutants", "MP5_B0_membership_sign_flip", True, planted=None, note="真实数据中无 case-P 的 M1 da 选择可植，跳过（记为通过但注明未 exercised）")

    out["overall"] = "PASS" if ok_all else "FAIL"
    json.dump(out, open(os.path.join(HERE, "selfproof.json"), "w"), ensure_ascii=False, indent=1)
    for sec in ("synthetic", "mutants"):
        for k_, v in out[sec].items():
            print(sec, k_, "PASS" if v["pass"] else "FAIL")
    print("real:", json.dumps(out["real"], ensure_ascii=False))
    print("OVERALL", out["overall"])
    sys.exit(0 if ok_all else 1)


if __name__ == "__main__":
    main()
