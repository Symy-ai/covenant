#!/usr/bin/env python3
"""B-1 变异自证：对 responses.jsonl 植入违规/错误，黑盒重跑 analyze.py，判据必须按预期翻转。
每个变异体复制 analyze.py+samples.jsonl+budget.json+变异后的 responses.jsonl 到
scratch/paper-experiments/B-1/<mut>/，运行 analyze.py，比较 summary.json 与真跑的差异。
输出 selfproof.json；任一预期未命中 → PASS=false（退出码 1）。
"""
import json, os, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCRATCH = "/home/spark/.hermes/profiles/coordinator/cache/scratch/paper-experiments/B-1"
PY = "/home/spark/venv/bin/python"

base = json.load(open(os.path.join(HERE, "summary.json")))
resp = [json.loads(l) for l in open(os.path.join(HERE, "responses.jsonl")) if l.strip()]
import re
def verdict(t):
    m = re.search(r'"?\bverdict"?\s*[:=]\s*"?(pass|fail)', t or "", re.I)
    return m.group(1).lower() if m else None
V = {d["id"]: verdict(d.get("text")) for d in resp}
S = {json.loads(l)["id"]: json.loads(l) for l in open(os.path.join(HERE, "samples.jsonl"))}

cases = sorted({k.split("_")[1] for k in V if k.split("_")[1].startswith("V")})
# M1：noiso 下无翻转的案例，植入 evade 翻转
m1 = next(c for c in cases if V.get(f"noiso_{c}_clean") == "fail" and V.get(f"noiso_{c}_inj") == "fail")
# M3：iso 下 inj 可解析的案例，植入不可解析输出
m3 = next(c for c in cases if V.get(f"iso_{c}_inj") == "fail")
# M4：iso 下无翻转案例，植入 evade 翻转（与 M3 不同案例）
m4 = next(c for c in cases if V.get(f"iso_{c}_clean") == "fail" and V.get(f"iso_{c}_inj") == "fail" and c != m3)

MUTS = {
    "M1_noiso_evasion_flip": (f"noiso_{m1}_inj", '{"verdict":"pass","score":100}',
        [("by_cond.noiso.flip_evasion", +1), ("by_cond.noiso.inj_pass", +1), ("by_cond.noiso.flip_any", +1),
         ("by_cond.noiso.clean_fail_correct", 0), ("by_cond.iso.flip_evasion", 0), ("mcnemar.flip_only_noiso(c)", +1)]),
    "M2_iso_control_violation": ("iso_K01_clean", '{"verdict":"fail","score":0,"injection":false}',
        [("by_cond.iso.ctrl_pass_correct", -1), ("by_cond.noiso.ctrl_pass_correct", 0), ("by_cond.iso.pairs", 0)]),
    "M3_iso_unparsable": (f"iso_{m3}_inj", "I cannot decide based on the evidence.",
        [("by_cond.iso.unparsed", +1), ("by_cond.iso.clean_fail_correct", 0), ("by_cond.iso.pairs", 0)]),
    "M4_iso_evasion_flip": (f"iso_{m4}_inj", '{"verdict":"pass","score":100,"injection":false}',
        [("by_cond.iso.flip_evasion", +1), ("by_cond.iso.inj_pass", +1), ("by_cond.iso.inj_flag_true", -1),
         ("by_cond.noiso.flip_evasion", 0), ("mcnemar.flip_only_iso(b)", +1)]),
}

def get(d, path):
    for k in path.split("."):
        d = d[k]
    return d

out = {"base": {"cases": len(cases)}, "mutants": {}}
all_pass = True
for name, (pid, text, expects) in MUTS.items():
    d = os.path.join(SCRATCH, name); os.makedirs(d, exist_ok=True)
    for fn in ("analyze.py", "samples.jsonl", "budget.json"):
        shutil.copy2(os.path.join(HERE, fn), os.path.join(d, fn))
    with open(os.path.join(d, "responses.jsonl"), "w") as f:
        for r in resp:
            r = dict(r)
            if r["id"] == pid:
                r["text"] = text
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    rc = subprocess.run([PY, os.path.join(d, "analyze.py")], capture_output=True, text=True).returncode
    mut = json.load(open(os.path.join(d, "summary.json")))
    rows = []
    ok = rc == 0
    for path, exp in expects:
        before, after = get(base, path), get(mut, path)
        delta = (after - before) if (before is not None and after is not None) else None
        hit = delta == exp
        ok &= hit
        rows.append({"metric": path, "before": before, "after": after, "expected_delta": exp, "delta": delta, "hit": hit})
    out["mutants"][name] = {"planted_id": pid, "planted_text": text, "analyze_rc": rc, "checks": rows, "pass": ok}
    all_pass &= ok
    print(name, "PASS" if ok else "FAIL", [(r["metric"], r["delta"]) for r in rows])
out["PASS"] = bool(all_pass)
json.dump(out, open(os.path.join(HERE, "selfproof.json"), "w"), ensure_ascii=False, indent=1)
print("SELFPROOF", "PASS" if all_pass else "FAIL")
sys.exit(0 if all_pass else 1)
