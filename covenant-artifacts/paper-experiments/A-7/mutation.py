#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""A-7 变异自证：对落盘 CSV/JSON 做单点篡改，黑盒重跑 script.compute_verdict，核对预先写定的应翻转标志。

用法：~/venv/bin/python mutation.py   （在 A-7 目录内；读真实 verdict.json 与 CSV/JSON，写 mutation/M*/ 与 mutation_summary.json）
"""
import os, sys, json, csv, shutil, math
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import script  # noqa: E402  （仅用其 compute_verdict / 读表函数）

FILES = ["frechet_bounds.json", "surface_gauss.csv", "surface_monotone_crn.csv", "shock_family.csv", "wl_hetero.csv", "wl_hub.csv", "wl_hub_weak.csv", "wl_ar1.csv"]


def read_rows(d, name):
    with open(os.path.join(d, name), encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_rows(d, name, rows, cols=None):
    cols = cols or list(rows[0].keys())
    with open(os.path.join(d, name), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in rows:
            w.writerow(r)


def fnum(x):
    return float(x)


def sprint(x):
    return repr(float(x))


# ---- 篡改函数：输入目录 d（副本），就地改一个文件
def m1(d):
    rows = read_rows(d, "surface_gauss.csv")
    for r in rows:
        if abs(fnum(r["p"]) - 0.9) < 1e-12 and abs(fnum(r["rho"]) - 0.5) < 1e-12:
            r["p_joint_mc"] = sprint(0.9 ** 9); r["dev"] = sprint(0.0); r["abs_err_mc_quad"] = sprint(abs(0.9 ** 9 - fnum(r["p_joint_quad"])))
    write_rows(d, "surface_gauss.csv", rows)


def m2(d):
    rows = read_rows(d, "surface_gauss.csv")
    for r in rows:
        if abs(fnum(r["p"]) - 0.9) < 1e-12 and abs(fnum(r["rho"])) < 1e-12:
            r["p_joint_mc"] = sprint(0.95); r["dev"] = sprint(0.95 - 0.9 ** 9); r["abs_err_mc_quad"] = sprint(abs(0.95 - fnum(r["p_joint_quad"])))
    write_rows(d, "surface_gauss.csv", rows)


def m3(d):
    rows = read_rows(d, "surface_gauss.csv")
    for r in rows:
        if abs(fnum(r["p"]) - 0.9) < 1e-12 and abs(fnum(r["rho"]) - 0.5) < 1e-12:
            v = fnum(r["L2"]) - 0.05
            r["p_joint_mc"] = sprint(v); r["dev"] = sprint(v - 0.9 ** 9); r["abs_err_mc_quad"] = sprint(abs(v - fnum(r["p_joint_quad"])))
    write_rows(d, "surface_gauss.csv", rows)


def m4(d):
    rows = read_rows(d, "surface_gauss.csv")
    for r in rows:
        r["p_joint_quad"] = sprint(fnum(r["p_joint_quad"]) * 1.05)
    write_rows(d, "surface_gauss.csv", rows)


def m5(d):
    rows = read_rows(d, "wl_hetero.csv")
    a = [r for r in rows if r["k"] == "1"]; b = [r for r in rows if r["k"] == "2"]
    for x, y in zip(a, b):
        x["M_k_mc"], y["M_k_mc"] = y["M_k_mc"], x["M_k_mc"]
        x["M_k_se"], y["M_k_se"] = y["M_k_se"], x["M_k_se"]
    write_rows(d, "wl_hetero.csv", rows)


def m6(d):
    rows = read_rows(d, "surface_gauss.csv")
    a = [r for r in rows if abs(fnum(r["p"]) - 0.9) < 1e-12 and abs(fnum(r["rho"]) - 0.1) < 1e-12][0]
    b = [r for r in rows if abs(fnum(r["p"]) - 0.9) < 1e-12 and abs(fnum(r["rho"]) - 0.9) < 1e-12][0]
    a["p_joint_mc"], b["p_joint_mc"] = b["p_joint_mc"], a["p_joint_mc"]
    a["dev"], b["dev"] = b["dev"], a["dev"]
    write_rows(d, "surface_gauss.csv", rows)


def m7(d):  # 阴性对照：容差内微扰
    rows = read_rows(d, "surface_gauss.csv")
    for r in rows:
        v = fnum(r["p_joint_mc"]) + 0.2 * fnum(r["se_mc"])
        r["p_joint_mc"] = sprint(v); r["dev"] = sprint(v - fnum(r["p_indep"]))
    write_rows(d, "surface_gauss.csv", rows)


def m8(d):
    rows = read_rows(d, "surface_gauss.csv")
    for r in rows:
        r["kendall_tau"] = r["rho"]
    write_rows(d, "surface_gauss.csv", rows)


def m9(d):
    rows = read_rows(d, "surface_gauss.csv")
    for r in rows:
        r["U2"] = r["L1"]
    write_rows(d, "surface_gauss.csv", rows)


def m10(d):
    rows = read_rows(d, "wl_hub.csv")
    a = [r for r in rows if r["label"] == "hub"]; b = [r for r in rows if r["label"] == "leaf"]
    for x, y in zip(a, b):
        x["M_k_mc"], y["M_k_mc"] = y["M_k_mc"], x["M_k_mc"]
        x["M_k_se"], y["M_k_se"] = y["M_k_se"], x["M_k_se"]
    write_rows(d, "wl_hub.csv", rows)


def m11(d):
    rows = read_rows(d, "shock_family.csv")
    for r in rows:
        r["p_joint_closed"] = sprint(0.9 ** 9); r["abs_err_mc_closed"] = sprint(abs(0.9 ** 9 - fnum(r["p_joint_mc"])))
        r["diff_gauss_minus_shock"] = sprint(fnum(r["p_gauss_matched_quad"]) - 0.9 ** 9)
    write_rows(d, "shock_family.csv", rows)


def m12(d):
    j = json.load(open(os.path.join(d, "frechet_bounds.json"), encoding="utf-8"))
    j["comonotonic"]["mc"] = 0.5; j["comonotonic"]["z"] = (0.5 - 0.9) / j["comonotonic"]["se"]
    json.dump(j, open(os.path.join(d, "frechet_bounds.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)


def m14(d):  # CRN 单调性：把 p=0.9 的一对配对差翻成显著负值
    rows = read_rows(d, "surface_monotone_crn.csv")
    for r in rows:
        if abs(fnum(r["p"]) - 0.9) < 1e-12 and abs(fnum(r["rho_lo"]) - 0.4) < 1e-12:
            r["dP_crn"] = sprint(-0.02); r["se_crn"] = sprint(0.0005); r["z"] = sprint(-40.0); r["pass_4se"] = "False"
    write_rows(d, "surface_monotone_crn.csv", rows)


def m13(d):  # AR(1) 杠杆抹平（声称结构无关）
    rows = read_rows(d, "wl_ar1.csv")
    for rho in ["0.2", "0.5", "0.8", "0.95"]:
        sub = [r for r in rows if r["rho"] == rho]
        m = sum(fnum(r["M_k_mc"]) for r in sub) / len(sub)
        for r in sub:
            r["M_k_mc"] = sprint(m); r["M_k_se"] = sprint(1e-6)
    write_rows(d, "wl_ar1.csv", rows)


MUT = [
    ("M0", None, "对照：不篡改", [], "same"),
    ("M1", m1, "曲面 p=0.9, ρ=0.5 的 MC 值植入为独立值 0.9⁹（偏离被抹为零；成对 LP 带含独立值，带检查不应响应）", ["h2_sign_ok", "mc_quad_consistent", "h2_ok", "h6_necessity_ok"], "flip"),
    ("M2", m2, "曲面 p=0.9, ρ=0 的 MC 值植入为 0.95（越过 FH 上界 0.9）", ["h2_indep_point_ok", "mc_quad_consistent", "lp_band_contains_mc", "h2_ok"], "flip"),
    ("M3", m3, "曲面 p=0.9, ρ=0.5 的 MC 值植入为 L2−0.05（低于成对 LP 下界）", ["lp_band_contains_mc"], "flip"),
    ("M4", m4, "曲面解析列整体 ×1.05（解析与 MC 不一致）", ["mc_quad_consistent"], "flip"),
    ("M5", m5, "S-A 弱边际/典型条件的 M_k 互换（弱条件不再是最杠杆点）", ["h4_ok"], "flip"),
    ("M6", m6, "曲面 p=0.9 的 ρ=0.1 与 ρ=0.9 两格 MC 值互换（LP 带与 MC–解析一致性被破坏；独立流单调性在真实运行已为 False，属平凡）", ["lp_band_contains_mc", "mc_quad_consistent"], "flip"),
    ("M7", m7, "阴性对照：全部 MC 值 +0.2·SE（逐格；4·SE 容差内）", [], "same"),
    ("M8", m8, "Kendall τ 列替换为 ρ（度量张冠李戴）", ["kendall_consistent"], "flip"),
    ("M9", m9, "成对上界 U2 列替换为一阶下界 L1（带宽声称被压扁）", ["lp_band_contains_mc"], "flip"),
    ("M10", m10, "S-B hub/leaf 的 M_k 互换（hub 成为最杠杆点）", ["h5_hub_lower_leverage_than_leaf", "h5_ok"], "flip"),
    ("M11", m11, "共因冲击族闭式列全部植入为独立值（闭式与 MC 不一致；h3_diff_gt_0.01 在真实运行已为 True，属平凡）", ["shock_closed_consistent"], "flip"),
    ("M12", m12, "FH 上界构造的 MC 值植入为 0.5（构造未命中上界）", ["h1_como_hit", "h1_ok", "h6_necessity_ok"], "flip"),
    ("M13", m13, "AR(1) 各位置 M_k 抹平为均值（声称杠杆与位置无关）", ["ar1_spread_max_over_min"], "value_change"),
    ("M14", m14, "CRN 单调性：p=0.9 的 ρ=0.4→0.5 配对差植入为 −0.02（z=−40）", ["h2_monotone_crn_ok", "h2_monotone_ok", "h2_ok", "h6_necessity_ok"], "flip"),
]


def main():
    real = json.load(open(os.path.join(HERE, "verdict.json"), encoding="utf-8"))
    out = []
    for name, fn, desc, flags, expect in MUT:
        d = os.path.join(HERE, "mutation", name)
        os.makedirs(d, exist_ok=True)
        for f in FILES:
            shutil.copy(os.path.join(HERE, f), os.path.join(d, f))
        if fn:
            fn(d)
        V = script.compute_verdict(d)
        json.dump(V, open(os.path.join(d, "verdict.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
        rec = dict(name=name, desc=desc, expect=expect)
        if expect == "same":
            rec["observed_all_flags_same"] = all(V.get(k) == real.get(k) for k in real if isinstance(real.get(k), bool))
            rec["caught"] = rec["observed_all_flags_same"]
            rec["verdict_text"] = V["verdict"]
        elif expect == "flip":
            rec["flipped"] = {k: [real.get(k), V.get(k)] for k in flags}
            rec["trivial_flags"] = [k for k in flags if real.get(k) is False]  # 真实运行已处于应翻转状态
            rec["caught"] = all(real.get(k) != V.get(k) for k in flags)
            rec["verdict_text"] = V["verdict"]
        else:  # value_change
            before = real["ar1_spread_max_over_min"]; after = V["ar1_spread_max_over_min"]
            rec["before"] = before; rec["after"] = after
            rec["caught"] = all(abs(after[k] - 1.0) < 1e-3 for k in after) and any(before[k] > 1.01 for k in before)
        out.append(rec)
        print(name, "caught" if rec["caught"] else "MISSED", desc)
    json.dump(out, open(os.path.join(HERE, "mutation_summary.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    n = sum(1 for r in out if r["caught"])
    print(f"{n}/{len(out)} caught; exit {0 if n == len(out) else 2}")
    sys.exit(0 if n == len(out) else 2)


if __name__ == "__main__":
    main()
