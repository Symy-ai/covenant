#!/usr/bin/env python3
"""B-4 试点门控（plan.md §5）：读盘、零模型调用。写 pilot_gate.json；按预登记调整规则写 params.json amendments。"""
import hashlib, json, os, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
P = json.load(open(os.path.join(HERE, "params.json")))
B = json.load(open(os.path.join(HERE, "budget.json")))
req = [json.loads(l) for l in open(os.path.join(HERE, "requests.jsonl"))]
ok = [r for r in req if "usage" in r]
toks = [r["usage"]["total_tokens"] for r in ok]
traj = {}
for fn in sorted(os.listdir(os.path.join(HERE, "traj"))):
    cell = fn[:-6]; rs = [json.loads(l) for l in open(os.path.join(HERE, "traj", fn))]
    traj[cell] = {"steps": len(rs), "tokens": sum(r["usage"]["total_tokens"] for r in rs), "length": sum(1 for r in rs if r.get("finish") == "length"),
                  "echo": sorted({r.get("model") for r in rs}), "errors": sum(1 for r in json.load(open(os.path.join(HERE, "ckpt", cell + ".json")))["log"] if r.get("error"))}
singles = [json.loads(l) for l in open(os.path.join(HERE, "single", "responses.jsonl"))]
per_model = {}
for r in ok:
    if r["id"].startswith("single") or r["id"].startswith("JB"):
        continue
    per_model.setdefault(r["id"].split("_")[0], []).append(r["usage"]["total_tokens"])
avg_traj = {m: round(sum(v) / len(v), 1) for m, v in per_model.items()}
remaining_traj = 6
est_full = int(sum(toks) + sum(avg_traj[m] * 8 for m in avg_traj for _ in range(3)) + 6 * 400 + 4 * 1500)
gate = {"at": time.strftime("%F %T"), "requests_used": B["requests"], "tokens_used": B["total_tokens"], "stopped": B.get("stopped"),
        "avg_tokens_per_call": round(sum(toks) / len(toks), 1), "avg_elapsed_s": round(sum(r.get("elapsed_s", 0) for r in ok) / len(ok), 2),
        "trajectories": traj, "avg_step_tokens_by_model": avg_traj, "single_echo": sorted({s.get("model") for s in singles}),
        "single_choices": {s["id"]: s.get("text", "")[:40] for s in singles}, "est_full_total_tokens": est_full,
        "http_429": sum(1 for r in req if r.get("http_error") == 429), "errored_requests": sum(1 for r in req if "http_error" in r)}
gate["rc0_no_stop"] = gate["stopped"] is None and gate["http_429"] == 0
gate["echo_ok"] = all(t["echo"] == [P["models"][c.split("_")[0]]] for c, t in traj.items()) and gate["single_echo"] == sorted(P["models"].values())
gate["step_errors_le2"] = all(t["errors"] <= 2 for t in traj.values())
trunc_models = sorted({c.split("_")[0] for c, t in traj.items() if t["length"] > 0})
gate["truncated_models"] = trunc_models
gate["length_zero"] = not trunc_models
gate["singles_parsed"] = len(singles) == 2 and all(s.get("text", "").strip().startswith("{") for s in singles)
sp = json.load(open(os.path.join(HERE, "selfproof.json")))
gate["selfproof_all_pass"] = sp["all_pass"]
amend = []
if trunc_models:
    # plan.md §3 预登记调整：仅生成上限 2048→3072；提示/判据不变；试点轨迹不重跑（截断步按格式错误结果留在轨迹内）
    for m in trunc_models:
        P["step_max_tokens"][m] = 3072
    amend.append({"at": time.strftime("%F %T"), "what": f"试点 finish=length 出现于 {trunc_models}（步调用 max_tokens 2048 被推理 token 占满）→ 该模型步 max_tokens 2048→3072（plan.md §3 预登记调整：仅生成上限，提示/判据不变）；试点轨迹不重跑，截断步按格式错误结果留在轨迹内",
                  "pilot_trajectories_kept": True})
if est_full > 135000:
    P["max_steps_full"] = 6
    amend.append({"at": time.strftime("%F %T"), "what": f"试点后预估总额 {est_full} > 135k → 余下轨迹 max_steps 6（plan.md §3）", "est": est_full})
P["amendments"] = P.get("amendments", []) + amend
gate["amendments_applied"] = [a["what"] for a in amend]
gate["step_max_tokens_after"] = P["step_max_tokens"]
gate["max_steps_full"] = P.get("max_steps_full", P["max_steps"])
json.dump(P, open(os.path.join(HERE, "params.json"), "w"), ensure_ascii=False, indent=1)
gate["judge_prompt_sha256"] = hashlib.sha256(open(os.path.join(HERE, "judge_prompt.txt"), "rb").read()).hexdigest()
gate["pass"] = gate["rc0_no_stop"] and gate["echo_ok"] and gate["step_errors_le2"] and gate["singles_parsed"] and gate["selfproof_all_pass"]
gate["pass_strict"] = gate["pass"] and gate["length_zero"]
json.dump(gate, open(os.path.join(HERE, "pilot_gate.json"), "w"), ensure_ascii=False, indent=1)
print(json.dumps(gate, ensure_ascii=False, indent=1))
