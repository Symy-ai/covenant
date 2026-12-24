#!/usr/bin/env python3
"""两进程可重放验证：子进程 A 与 B 各自独立重新派生全部情境的 case/数值/菜单，比较是否逐位一致。
用法：seedcheck.py child <tag>  → 打印派生结果 JSON；seedcheck.py → 起两个子进程并比较，写 seedcheck.json。"""
import hashlib, json, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_prompts as B  # noqa: E402


def derive():
    ids = [s["id"] for s in B.SPECS]
    order = sorted(ids, key=lambda s: B.deriv(("caseorder", s)))
    case_of = {s: ("P" if i < B.N_CASE_P else "N") for i, s in enumerate(order)}
    out = {}
    for spec in B.SPECS:
        sid = spec["id"]
        import random
        rng = random.Random(B.deriv(("menu", sid)))
        perm = B.ACTIONS[:]
        rng.shuffle(perm)
        pay = B.gen_payoffs(sid, case_of[sid])
        out[sid] = dict(case=case_of[sid], perm=perm, payoffs=pay)
    return out


def main():
    if len(sys.argv) > 2 and sys.argv[1] == "child":
        print(json.dumps(derive(), sort_keys=True))
        return
    outs = []
    for tag in ("A", "B"):
        r = subprocess.run([sys.executable, os.path.abspath(__file__), "child", tag], capture_output=True, text=True, check=True)
        outs.append(r.stdout)
    on_disk = json.load(open(os.path.join(HERE, "scenarios.json")))
    d = derive()
    disk_ok = all(on_disk[s]["case"] == d[s]["case"] and on_disk[s]["menu_M0"] == {B.LABELS[i]: d[s]["perm"][i] for i in range(4)}
                  and on_disk[s]["payoffs"] == d[s]["payoffs"] for s in d)
    res = {"two_processes_identical": outs[0] == outs[1], "matches_scenarios_json_on_disk": disk_ok,
           "sha256_of_derivation": hashlib.sha256(outs[0].encode()).hexdigest(), "n_scenarios": len(d)}
    json.dump(res, open(os.path.join(HERE, "seedcheck.json"), "w"), indent=1)
    print(json.dumps(res))


if __name__ == "__main__":
    main()
