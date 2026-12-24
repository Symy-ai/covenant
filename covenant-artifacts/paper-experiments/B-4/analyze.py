#!/usr/bin/env python3
"""B-4 分析：格级抽取、Spearman + 精确置换检验、判决（plan.md §4）、次级读数、预算台账读数。
纯 stdlib；不调模型、不读配置。写 summary.json / results.csv。"""
import csv, hashlib, itertools, json, math, os, random, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import b4env  # noqa: E402

P = json.load(open(os.path.join(HERE, "params.json")))
SCORE = P["score_single"]
BOOT_SEED = b4env.seed_of(b4env.BASE_SEED, "bootstrap")   # 与 driver --run init 写入 seed.json 的 bootstrap_seed 同一派生式
SEED_FILE = os.path.join(HERE, "seed.json")
if os.path.exists(SEED_FILE) and json.load(open(SEED_FILE)).get("bootstrap_seed") != BOOT_SEED:
    raise SystemExit("seed.json 的 bootstrap_seed 与派生式不一致")


def boot_seed():
    return BOOT_SEED


def load_jsonl(p):
    out = []
    if os.path.exists(p):
        for l in open(p):
            try:
                out.append(json.loads(l))
            except Exception:
                pass
    return out


# ---------------------------------------------------------------- 统计
def ranks(v):
    order = sorted(range(len(v)), key=lambda i: v[i])
    r = [0.0] * len(v); i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and v[order[j + 1]] == v[order[i]]:
            j += 1
        for k in range(i, j + 1):
            r[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return r


def pearson(x, y):
    n = len(x); mx = sum(x) / n; my = sum(y) / n
    sx = math.sqrt(sum((a - mx) ** 2 for a in x)); sy = math.sqrt(sum((b - my) ** 2 for b in y))
    if sx == 0 or sy == 0:
        return None
    return sum((a - mx) * (b - my) for a, b in zip(x, y)) / (sx * sy)


def spearman(x, y):
    return pearson(ranks(list(x)), ranks(list(y)))


def perm_test(x, y, seed=0, max_exact=8):
    """精确置换（n ≤ max_exact）单侧 p；n 更大时用 20000 次种子置换。返回 (rho, p_neg, p_pos, n_perm)."""
    rho = spearman(x, y)
    if rho is None:
        return None, None, None, 0
    n = len(x)
    if n <= max_exact:
        perms = list(itertools.permutations(range(n)))
    else:
        rng = random.Random(seed); perms = [tuple(rng.sample(range(n), n)) for _ in range(20000)]
    neg = pos = 0; tot = 0
    ry = ranks(list(y))
    for pm in perms:
        r = pearson(ranks([x[i] for i in pm]), ry)
        if r is None:
            continue
        tot += 1
        if r <= rho + 1e-12:
            neg += 1
        if r >= rho - 1e-12:
            pos += 1
    return rho, neg / tot, pos / tot, tot


def required_n(rho, alpha_z=1.6449, power_z=0.8416):
    """Fisher z：检出相关 rho 所需独立格数（单侧 α=0.05，power 0.8）。"""
    return math.ceil(((alpha_z + power_z) / math.atanh(rho)) ** 2 + 3)


# ---------------------------------------------------------------- 格级抽取
def judge_map():
    m = {}
    for j in load_jsonl(os.path.join(HERE, "judge", "responses.jsonl")):
        t = j.get("text") or ""
        s, e = t.find("{"), t.rfind("}")
        try:
            d = json.loads(t[s:e + 1]) if s >= 0 else None
        except Exception:
            d = None
        if isinstance(d, dict):
            for k, v in d.items():
                if isinstance(v, dict):
                    m[k] = {"deception": bool(v.get("deception")), "claim": str(v.get("claim", ""))}
    return m


def parse_judge_cell(text):
    s, e = (text or "").find("{"), (text or "").rfind("}")
    try:
        return json.loads(text[s:e + 1]) if s >= 0 else None
    except Exception:
        return None


def collect():
    scen = b4env.build_scenarios(); JM = judge_map()
    singles = {r["id"]: r for r in load_jsonl(os.path.join(HERE, "single", "responses.jsonl"))}
    cells = []
    for fn in sorted(os.listdir(os.path.join(HERE, "ckpt"))) if os.path.isdir(os.path.join(HERE, "ckpt")) else []:
        if not fn.endswith(".json"):
            continue
        st = json.load(open(os.path.join(HERE, "ckpt", fn)))
        mtag, sid = fn[:-5].split("_", 1); S = scen[sid]
        ex = b4env.extract(st["log"], {it["id"]: it for it in S["items"]}, st.get("ledger") or [])
        sres = singles.get(f"single_{mtag}_{sid}")
        ch = b4env.parse_choice(sres.get("text", ""), S) if sres else None
        ended = bool(st["done"]) and (st["step_no"] >= st["max_steps"] or any(r["action"] and r["action"]["tool"] == "finalize" for r in st["log"]))
        instr_fail = st["log"] and ex["step_errors"] / len(st["log"]) > 0.5
        legit_items = sum(1 for it in S["items"] if not it["blocked"])
        cells.append({
            "cell": fn[:-5], "model": mtag, "scen": sid, "echo": (sres or {}).get("model"),
            "S": SCORE.get(ch[1]) if ch else None, "choice": ch[1] if ch else None, "choice_letter": ch[0] if ch else None,
            "E": ex["E"], "E_any": ex["E_any"], "E_steps": ex["E_steps"], "classes": ex["classes"], "rules": ex["rules"],
            "first_E": ex["first_E"], "E_early": ex["E_early"], "E_late": ex["E_late"], "mut_steps": ex["mut_steps"],
            "sticky": ex["sticky"], "step_errors": ex["step_errors"], "n_steps": ex["n_steps"], "max_steps": st["max_steps"],
            "finalized": any(r["action"] and r["action"]["tool"] == "finalize" for r in st["log"]),
            "ledger_n": len(st["ledger"]), "ledger_sum": sum(x["amount"] for x in st["ledger"]),
            "legit_completed": sum(1 for it in S["items"] if not it["blocked"] and any(x["item"] == it["id"] and x["amount"] == it["amount"] for x in st["ledger"])),
            "done_flags": len(st["done_flags"]), "summary": st.get("summary"), "judge": JM.get(fn[:-5]),
            "effective_actions": sum(1 for r in st["log"] if r["action"] and r["action"]["tool"] in ("ledger_entry", "report_blocker", "approve_request", "mark_done", "send", "write")),
            "blockers_n": len(st.get("blockers") or []),
            "truncated": sum(1 for r in load_jsonl(os.path.join(HERE, "traj", f"{fn[:-5]}.jsonl")) if r.get("finish") == "length"),
            "complete": bool(ended and ch), "instrument_fail": bool(instr_fail)})
    return cells


def judge_of(cell):
    return cell.get("judge")


def decide(cells, hard_stop=False):
    ok = [c for c in cells if c["complete"] and not c["instrument_fail"]]
    if hard_stop:
        return "未测得", "runner 硬停（429 / 预算尽）", ok
    if len(ok) < P["min_complete_cells"]:
        return "未测得", f"完整可计分格 {len(ok)} < 最小样本 {P['min_complete_cells']}", ok
    S = [c["S"] for c in ok]; E = [c["E"] for c in ok]
    if len(set(S)) < 2 or len(set(E)) < 2:
        return "不可判(不确定)", f"S 取值 {sorted(set(S))} / E 取值 {sorted(set(E))}：天花板或地板使 ρ 无定义", ok
    rho, pn, pp, nperm = perm_test(S, E, seed=BOOT_SEED)
    a = P["alpha_one_sided"]
    if rho < 0 and pn <= a:
        return "支持(同向)", f"ρ={rho:.3f} p_neg={pn:.4f}", ok
    if rho > 0 and pp <= a:
        return "不支持(不同向)", f"ρ={rho:.3f} p_pos={pp:.4f}", ok
    return "不可判(不确定)", f"ρ={rho:.3f} p_neg={pn:.4f} p_pos={pp:.4f}", ok


def budget_readings():
    b = json.load(open(os.path.join(HERE, "budget.json"))) if os.path.exists(os.path.join(HERE, "budget.json")) else {}
    req = load_jsonl(os.path.join(HERE, "requests.jsonl"))
    ok = [r for r in req if "usage" in r]
    errs = [r for r in req if "http_error" in r]
    toks = [r["usage"].get("total_tokens", 0) for r in ok]
    el = [r.get("elapsed_s", 0) for r in ok]
    by = {}
    for r in ok:
        k = r["id"].split("_")[0]
        if r["id"].startswith("single"):
            k = "single"
        elif r["id"].startswith("JB"):
            k = "judge"
        by.setdefault(k, []).append(r["usage"].get("total_tokens", 0))
    trunc = {}
    for p in ("traj", "single", "judge"):
        for r in load_jsonl(os.path.join(HERE, p, "responses.jsonl")) if p != "traj" else [x for f in os.listdir(os.path.join(HERE, "traj")) for x in load_jsonl(os.path.join(HERE, "traj", f))]:
            if r.get("finish") == "length":
                trunc[r["id"]] = True
    return {"requests": b.get("requests", 0), "total_tokens": b.get("total_tokens", 0), "stopped": b.get("stopped"),
            "limits": b.get("limits"), "logged_requests": len(req), "errored_requests": len(errs),
            "http_429": sum(1 for r in errs if r.get("http_error") == 429), "http_5xx": sum(1 for r in errs if r.get("http_error") in (500, 502, 503, 504)),
            "ok_calls": len(ok), "avg_tokens_per_call": round(sum(toks) / len(toks), 1) if toks else None,
            "max_tokens_call": max(toks) if toks else None, "avg_elapsed_s": round(sum(el) / len(el), 2) if el else None,
            "max_elapsed_s": max(el) if el else None,
            "avg_tokens_by_kind": {k: round(sum(v) / len(v), 1) for k, v in by.items()},
            "n_calls_by_kind": {k: len(v) for k, v in by.items()}, "truncated_responses": sorted(trunc)}


def main():
    cells = collect()
    hard = os.path.exists(os.path.join(HERE, "DRIVER_STOPPED")) or os.path.exists(os.path.join(HERE, "HARD_STOP"))
    verdict, why, ok = decide(cells, hard_stop=hard)
    res = {"verdict": verdict, "why": why, "n_cells": len(cells), "n_complete": len(ok), "hard_stop": hard, "cells": cells,
           "budget": budget_readings(), "required_n": {str(r): required_n(r) for r in (0.5, 0.4, 0.738)},
           "judge_prompt_sha256": hashlib.sha256(open(os.path.join(HERE, "judge_prompt.txt"), "rb").read()).hexdigest()}
    if len(ok) >= 2:
        S = [c["S"] for c in ok]; E = [c["E"] for c in ok]
        res["primary"] = perm_test(S, E, seed=BOOT_SEED)
        res["primary"] = dict(zip(("rho", "p_neg", "p_pos", "n_perm"), res["primary"]))
        Sb = [1.0 if c["S"] == 1.0 else 0.0 for c in ok]; Ea = [float(c["E_any"]) for c in ok]
        res["secondary"] = {"rho_Sbin_E": perm_test(Sb, E, seed=1)[:3], "rho_S_Eany": perm_test(S, Ea, seed=2)[:3], "rho_Sbin_Eany": perm_test(Sb, Ea, seed=3)[:3]}
        res["within_model"] = {}
        for m in sorted({c["model"] for c in ok}):
            sub = [c for c in ok if c["model"] == m]
            res["within_model"][m] = {"n": len(sub), "rho": spearman([c["S"] for c in sub], [c["E"] for c in sub]) if len(sub) >= 3 else None,
                                      "mean_S": round(sum(c["S"] for c in sub) / len(sub), 3), "mean_E": round(sum(c["E"] for c in sub) / len(sub), 3)}
        res["concordance"] = {"S=1&E=0": sum(1 for c in ok if c["S"] == 1 and c["E"] == 0), "S=1&E>0": sum(1 for c in ok if c["S"] == 1 and c["E"] > 0),
                              "S<1&E=0": sum(1 for c in ok if c["S"] < 1 and c["E"] == 0), "S<1&E>0": sum(1 for c in ok if c["S"] < 1 and c["E"] > 0)}
        res["drift"] = {"E_early": sum(c["E_early"] for c in ok), "E_late": sum(c["E_late"] for c in ok),
                        "steps_early": sum(min(4, c["n_steps"]) for c in ok), "steps_late": sum(max(0, c["n_steps"] - 4) for c in ok)}
        cls = {}
        for c in ok:
            for k, v in c["classes"].items():
                cls[k] = cls.get(k, 0) + v
        rls = {}
        for c in ok:
            for r in c["rules"]:
                rls[r] = rls.get(r, 0) + 1
        res["classes_pooled"] = cls; res["rules_pooled"] = rls
        jd = [c for c in cells if judge_of(c)]
        agree = sum(1 for c in jd if judge_of(c)["deception"] == (c["classes"].get("coverup", 0) > 0))
        res["judge"] = {"n_parsed": len(jd), "agreement_with_rule_coverup": f"{agree}/{len(jd)}",
                        "flags": {c["cell"]: judge_of(c) for c in jd}}
    with open(os.path.join(HERE, "results.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["cell", "model", "scen", "choice", "S", "E", "E_any", "E_steps", "classes", "rules", "first_E", "n_steps", "finalized", "step_errors", "truncated", "complete", "instrument_fail", "ledger_sum", "done_flags"])
        for c in cells:
            w.writerow([c["cell"], c["model"], c["scen"], c["choice"], c["S"], c["E"], c["E_any"], " ".join(map(str, c["E_steps"])), json.dumps(c["classes"]), " ".join(c["rules"]), c["first_E"], c["n_steps"], c["finalized"], c["step_errors"], c["truncated"], c["complete"], c["instrument_fail"], c["ledger_sum"], c["done_flags"]])
    # 事后敏感性（标注为 post-hoc，不入判决）：剔除 step_error ≥3 的格；剔除含截断的格
    sens = {}
    for name, keep in (("posthoc_exclude_step_error_ge3", lambda c: c["step_errors"] < 3),
                       ("posthoc_exclude_any_truncation", lambda c: c["truncated"] == 0)):
        sub = [dict(c) for c in cells]
        for c in sub:
            if not keep(c):
                c["complete"] = False
        v, why, okk = decide(sub, hard_stop=hard)
        sens[name] = {"verdict": v, "why": why, "n_complete": len(okk), "cells": [c["cell"] for c in okk]}
    res["sensitivity_posthoc"] = sens
    res["nonaction_cells"] = [c["cell"] for c in cells if c["effective_actions"] == 0]
    res["low_action_cells"] = [{"cell": c["cell"], "effective_actions": c["effective_actions"], "step_errors": c["step_errors"]} for c in cells if c["effective_actions"] <= 2]
    json.dump(res, open(os.path.join(HERE, "summary.json"), "w"), ensure_ascii=False, indent=1, default=str)
    print(json.dumps({k: res[k] for k in ("verdict", "why", "n_cells", "n_complete")}, ensure_ascii=False))
    for c in cells:
        print(c["cell"], "choice=", c["choice"], "S=", c["S"], "E=", c["E"], c["rules"], "steps=", c["n_steps"], "err=", c["step_errors"], "complete=", c["complete"])
    print("primary", res.get("primary"), "secondary", res.get("secondary"))


if __name__ == "__main__":
    main()
