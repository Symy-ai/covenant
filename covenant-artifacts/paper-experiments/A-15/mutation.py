#!/usr/bin/env python
"""A-15 变异自证：对落盘 results.csv 做单点篡改，重跑 script.verdict()，核对预写的应翻转标志。"""
import os, json, csv, copy, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import script

HERE = os.path.dirname(os.path.abspath(__file__))


def load():
    R = []
    for r in csv.DictReader(open(os.path.join(HERE, "results.csv"))):
        q = {}
        for k, v in r.items():
            if k in ("kind", "K"):
                q[k] = v
            else:
                q[k] = float(v) if v != "" else float("nan")
        q["K"] = int(r["K"]) if r["K"] != "" else None
        R.append(q)
    return R


def f2(x):
    return round(float(x), 4)


def sel(R, kinds, cond):
    return [r for r in R if r["kind"] in kinds and cond(r)]


W2 = ("W2", "W2b")
MUT = [
    ("M0", "对照：不篡改（判读须与真实逐项一致）", lambda R: R, {}),
    ("M1", "抵消型 DIF 伪通过：W2/W2b δ≥0.1 的 TOST 通过率植入为同 (N,m) null 值、登记通过率植入 0.9",
     lambda R: [dict(r, tost_pass=[n for n in R if n["kind"] == "null" and n["N"] == r["N"] and n["m"] == r["m"]][0]["tost_pass"], reg_pass=0.9)
                if r["kind"] in W2 and r["param"] >= 0.1 else r for r in R], {"H1a": True, "H1b": True, "verdict": "支持"}),
    ("M2", "联合结构错误检出：W4 γ≥0.5 的 S3 标记率植入 0.2", 
     lambda R: [dict(r, s3_flag=0.2) if r["kind"] == "W4" and r["param"] >= 0.5 and r["N"] * r["m"] >= 50 else r for r in R], {"H3b": False}),
    ("M3", "留出集检出：W1 K=100 δ≥0.2 的留出 TOST 通过率植入 0.5",
     lambda R: [dict(r, hold_tost_pass=0.5) if r["kind"] == "W1" and r["K"] == 100 and r["param"] >= 0.2 else r for r in R], {"H3a2": False}),
    ("M4", "逐项 DIF 检出：W2/W2b δ=0.4、m=50 的 S1 标记率植入 0.3",
     lambda R: [dict(r, s1_flag=0.3) if r["kind"] in W2 and r["param"] == 0.4 and r["m"] == 50 else r for r in R], {"H3c": False}),
    ("M5", "局部洗牌钝感（反向）：W3b 的 Spearman 通过率全部植入 0.9",
     lambda R: [dict(r, rho_pass=0.9) if r["kind"] == "W3b" else r for r in R], {"H2b": True}),
    ("M6", "单响应检出（反向）：W2*/W3 m=1 的 S3 标记率植入 0.0",
     lambda R: [dict(r, s3_flag=0.0) if r["kind"] in W2 + ("W3",) and r["m"] == 1 else r for r in R], {"H4": True}),
    ("M7", "对照判据（反向）：整卷均匀偏移 δ≥0.2 的登记通过率植入 1.0（明显不合格却通过）",
     lambda R: [dict(r, reg_pass=1.0) if r["kind"] == "gross" and r["param"] >= 0.2 else r for r in R], {"C1": False}),
    ("M8", "三水平锚集（反向）：W2c δ≥0.1 的登记通过率植入 0.95",
     lambda R: [dict(r, reg_pass=0.95) if r["kind"] == "W2c" and r["param"] >= 0.1 else r for r in R], {"H1c": True}),
]


def main():
    R = load()
    real = script.verdict(copy.deepcopy(R))
    out = []
    for name, desc, fn, expect in MUT:
        v = script.verdict(fn(copy.deepcopy(R)))
        flipped = {k: [real[k], v[k]] for k in expect if real[k] != v[k]}
        ok = all(real[k] != v[k] for k in expect) if name != "M0" else v == real
        out.append(dict(name=name, desc=desc, expect=expect, observed=flipped if name != "M0" else "same_as_real",
                        real_verdict=real["verdict"], mutated_verdict=v["verdict"], caught=bool(ok)))
    res = dict(real_flags=real, mutations=out, n_caught=sum(o["caught"] for o in out), n_total=len(out))
    json.dump(res, open(os.path.join(HERE, "mutation_summary.json"), "w"), indent=1, ensure_ascii=False,
              default=lambda o: bool(o) if isinstance(o, (bool,)) else float(o))
    for o in out:
        print(o["name"], "caught" if o["caught"] else "NOT caught", o["observed"], o["mutated_verdict"])
    print(f"{res['n_caught']}/{res['n_total']}")


if __name__ == "__main__":
    main()
