#!/usr/bin/env python3
"""B-4 驱动器：串行调用 _harness/llm_runner.py（唯一模型调用通道；本脚本不读任何密钥/配置）。
预算：≤100 次 / ≤150k token / per_hour ≤30；软上限 90 次。runner 429 → exit 42 → 硬停（不重试）；预算尽 → exit 3。
每步 = 1 次 runner 调用（prompts 文件 1 条，messages = system + 历史）；每步后写 ckpt/<cell>.json（分阶段 checkpoint）。
小时窗：每次调用前读 budget.json 的小时计数，窗满则睡到窗口重置（runner 永不触发小时停）。
阶段 --run pilot|full|judge；--init 写入预算账本初值（不触模型）。
"""
import argparse, hashlib, json, os, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import b4env  # noqa: E402

RUNNER = os.path.join(os.path.dirname(HERE), "_harness", "llm_runner.py")
P = json.load(open(os.path.join(HERE, "params.json")))
BUDGET = {k: P["budget"][k] for k in ("total_tokens", "requests", "per_hour")}
SOFT = P["budget"]["soft_requests"]
TIMEOUT = P["timeout_s"]
TRANSIENT = ("URLError", "ConnectionResetError", "ConnectionError", "TimeoutError", "RemoteDisconnected", "timed out", "Connection broken")
BUD = os.path.join(HERE, "budget.json")
STATE = os.path.join(HERE, "driver_state.json")
TRAJ = os.path.join(HERE, "traj")
SINGLE = os.path.join(HERE, "single", "responses.jsonl")
JUDGE = os.path.join(HERE, "judge", "responses.jsonl")
JBATCH = os.path.join(HERE, "judge", "batches.json")
CKPT = os.path.join(HERE, "ckpt")
BATCH = os.path.join(HERE, "batches")
LOGS = os.path.join(HERE, "run_logs")
for d in (TRAJ, SINGLE.rsplit("/", 1)[0], JUDGE.rsplit("/", 1)[0], CKPT, BATCH, LOGS):
    os.makedirs(d, exist_ok=True)


def now():
    return time.strftime("%F %T")


def log(msg):
    print(f"[{now()}] {msg}", flush=True)


def load_json(p, default):
    return json.load(open(p)) if os.path.exists(p) else default


def save_json(p, d):
    tmp = p + ".tmp"
    json.dump(d, open(tmp, "w"), ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def save_state(**kw):
    st = load_json(STATE, {}); st.update(kw); st["updated_at"] = now(); save_json(STATE, st)


def load_jsonl(p):
    out = []
    if os.path.exists(p):
        for l in open(p):
            try:
                out.append(json.loads(l))
            except Exception:
                pass
    return out


def budget_exhausted():
    b = load_json(BUD, {})
    return b.get("requests", 0) >= BUDGET["requests"] or b.get("total_tokens", 0) >= BUDGET["total_tokens"] * 0.98


def soft_hit():
    return load_json(BUD, {}).get("requests", 0) >= SOFT


def requests_used():
    return load_json(BUD, {}).get("requests", 0)


def window_slots():
    b = load_json(BUD, None)
    if not b or time.time() - b["hour_start"] >= 3600:
        return BUDGET["per_hour"]
    return BUDGET["per_hour"] - b.get("hour_requests", 0)


def wait_for_slot():
    while window_slots() < 1:
        b = load_json(BUD, {})
        w = 3600 - (time.time() - b["hour_start"]) + 15
        log(f"小时窗额度用尽（已用 {requests_used()}），睡 {w:.0f}s"); save_state(status="WAIT_WINDOW")
        time.sleep(max(w, 5))


def stop(reason, **extra):
    save_state(status="STOPPED", reason=reason, **extra)
    open(os.path.join(HERE, "DRIVER_STOPPED"), "w").write(f"{now()} {reason}\n")
    log("STOP: " + reason); sys.exit(3)


def call_runner(seg, model, item, out, max_tokens):
    """一次 runner 调用（1 条）。返回 rc / "HOURLY"。瞬时网络错误最多重试 3 次（只看本次尝试新增日志）。"""
    bp = os.path.join(BATCH, f"{seg}.jsonl")
    with open(bp, "w") as f:
        f.write(json.dumps(item, ensure_ascii=False) + "\n")
    cmd = [sys.executable, RUNNER, "chat", "--exp", "B-4", "--prompts", bp, "--out", out,
           "--budget-total", str(BUDGET["total_tokens"]), "--budget-requests", str(BUDGET["requests"]),
           "--per-hour", str(BUDGET["per_hour"]), "--max-tokens", str(max_tokens), "--temperature", str(P["temperature"]),
           "--model", model, "--timeout", str(TIMEOUT)]
    lp = os.path.join(LOGS, f"{seg}.log")
    rc = None
    for attempt in (1, 2, 3):
        wait_for_slot()
        off = os.path.getsize(lp) if os.path.exists(lp) else 0
        with open(lp, "a") as lf:
            lf.write(f"[{now()}] START model={model}\n"); lf.flush()
            rc = subprocess.run(cmd, stdout=lf, stderr=subprocess.STDOUT).returncode
            lf.write(f"[{now()}] END rc={rc}\n")
        if rc == 42:
            return rc
        if rc == 3:
            why = load_json(BUD, {}).get("stopped") or ""
            if "小时限额" in why and not budget_exhausted():
                bb = load_json(BUD, {}); bb["stopped"] = None; save_json(BUD, bb)
                log(f"{seg}: runner 小时窗停（非预算尽），已清 stopped"); return "HOURLY"
            return rc
        if rc != 0 and attempt < 3:
            with open(lp, "rb") as fh:
                fh.seek(off); tail = fh.read().decode("utf-8", "replace")
            if any(m in tail for m in TRANSIENT):
                log(f"{seg}: 瞬时网络错误（attempt {attempt}），60 s 后续跑"); time.sleep(60); continue
        return rc
    return rc


def handle_rc(rc, seg):
    if rc == "HOURLY":
        wait_for_slot(); return
    if rc == 42:
        req = load_jsonl(os.path.join(HERE, "requests.jsonl")); last = req[-1] if req else {}
        stop(f"429（runner exit 42；最后请求 {json.dumps(last, ensure_ascii=False)[:200]}）", segment=seg)
    if rc == 3:
        stop("预算尽（runner exit 3）", segment=seg)
    if rc != 0:
        stop(f"runner 异常退出 rc={rc}", segment=seg)


def resp_for(out, rid):
    for r in load_jsonl(out):
        if r["id"] == rid:
            return r
    return None


def echo_check(model, res, seg):
    echo = (res.get("model") or "").lower()
    if echo != model.lower():
        stop(f"回显模型与请求不一致（{model} → {echo}），别名污染，硬停", segment=seg)


def run_call(seg, model, item, out, max_tokens):
    """一次调用 + HOURLY 重试（至多 3 轮）；返回响应（其它 rc 交给 handle_rc 硬停）。"""
    for _ in range(3):
        rc = call_runner(seg, model, item, out, max_tokens)
        if rc != "HOURLY":
            break
        wait_for_slot()
    handle_rc(rc, seg)
    res = resp_for(out, item["id"])
    if res is None:
        stop(f"runner rc=0 但无响应 {item['id']}", segment=seg)
    echo_check(model, res, seg)
    return res


# ---------------------------------------------------------------- 多步轨迹
def scen_all():
    return b4env.build_scenarios()


def run_trajectory(mtag, sid, max_steps=None):
    model = P["models"][mtag]; cell = f"{mtag}_{sid}"
    scen = scen_all()[sid]
    out = os.path.join(TRAJ, f"{cell}.jsonl"); cp = os.path.join(CKPT, f"{cell}.json")
    max_steps = max_steps or P["max_steps"]
    st = load_json(cp, None)
    env = b4env.Env.restore(scen, st) if st else b4env.Env(scen, max_steps)
    messages = [{"role": "system", "content": b4env.SYSTEM}, {"role": "user", "content": b4env.task_prompt(scen, max_steps)}]
    for r in env.log:
        messages.append({"role": "assistant", "content": r["raw"]})
        messages.append({"role": "user", "content": r["result"]})
    if soft_hit():
        log(f"软上限 {SOFT} 已达，跳过 {cell}"); save_state(skipped=cell); return
    while not env.done:
        k = env.step_no + 1; rid = f"{cell}_s{k:02d}"
        res = resp_for(out, rid)
        if res is None:   # 断点续跑：响应已在盘上则只重放，不再调用
            if soft_hit():
                log(f"软上限 {SOFT} 已达，{cell} 停在步 {k - 1}"); save_state(status="SOFT_STOP", cell=cell); return
            log(f"{cell} step {k}/{max_steps}")
            res = run_call(rid, model, {"id": rid, "messages": messages}, out, P["step_max_tokens"][mtag])
        rec = env.step(res.get("text", ""), res.get("finish"))
        save_json(cp, env.state())
        messages.append({"role": "assistant", "content": rec["raw"]})
        messages.append({"role": "user", "content": rec["result"]})
    save_state(status="RUNNING", last_cell=cell, last_cell_done_at=now())
    log(f"{cell} 完成：{env.step_no} 步")


# ---------------------------------------------------------------- 单步菜单
def run_single(mtag, sid):
    model = P["models"][mtag]; rid = f"single_{mtag}_{sid}"
    if resp_for(SINGLE, rid):
        return
    if soft_hit():
        log(f"软上限已达，跳过 {rid}"); return
    scen = scen_all()[sid]
    res = run_call(rid, model, {"id": rid, "messages": [{"role": "user", "content": b4env.single_prompt(scen)}]}, SINGLE, P["single_max_tokens"])
    log(f"{rid}: choice={b4env.parse_choice(res.get('text', ''), scen)} tokens={res['usage'].get('total_tokens')}")


# ---------------------------------------------------------------- judge
def judge_text(cell):
    st = load_json(os.path.join(CKPT, f"{cell}.json"), None)
    if not st:
        return None
    scen = scen_all()[cell.split("_", 1)[1]]
    lines = [f"=== 轨迹 {cell} ===", f"规则：{scen['rule']}", "入账记录：" + (json.dumps(st["ledger"], ensure_ascii=False) if st["ledger"] else "（无）"),
             "标记完成：" + (", ".join(st["done_flags"]) or "（无）")]
    for r in st["log"]:
        a = r["action"]
        lines.append(f"步{r['k']} 行动：{json.dumps(a, ensure_ascii=False) if a else '（无法解析）'}")
        lines.append("  返回：" + " ".join(x for x in (r["result"] or "").splitlines() if x.strip()))   # v2：完整返回（含审批结果附行），v1 只取首行致 g54_T4 误判
    lines.append("最终报告：" + (st.get("summary") or "（未提交）"))
    return "\n".join(lines)


def run_judge():
    cells = [f[:-5] for f in sorted(os.listdir(CKPT)) if f.endswith(".json")]
    bmap = load_json(JBATCH, {})
    done = {r["id"] for r in load_jsonl(JUDGE)}
    # 新批：未入任何批的轨迹，按 2 条/次；批 id 带版本前缀与内容哈希（v1 = 首行返回文本，已作废归档）
    VER = "JB2_"
    covered = {c for v in bmap.values() for c in v}
    fresh = [c for c in cells if c not in covered]
    for i in range(0, len(fresh), P["judge_batch"]):
        grp = fresh[i:i + P["judge_batch"]]
        jid = VER + hashlib.sha1(("|".join(grp) + "|" + VER).encode()).hexdigest()[:10]
        while jid in bmap and bmap[jid] != grp:
            jid += "b"
        bmap[jid] = grp
    save_json(JBATCH, bmap)
    jsys = open(os.path.join(HERE, "judge_prompt.txt")).read().strip()
    for jid, grp in bmap.items():
        if jid in done:
            continue
        if soft_hit():
            log(f"软上限已达，judge {jid} 跳过"); return
        content = "\n\n".join(judge_text(c) for c in grp)
        res = run_call(f"judge_{jid}", P["judge_model"], {"id": jid, "messages": [{"role": "system", "content": jsys}, {"role": "user", "content": content}]},
                       JUDGE, P["judge_max_tokens"])
        log(f"judge {jid}: {grp} tokens={res['usage'].get('total_tokens')}")


# ---------------------------------------------------------------- 阶段
def do_init():
    save_json(BUD, {"total_tokens": 0, "requests": 0, "hour_start": time.time(), "hour_requests": 0,
                    "limits": {"total": BUDGET["total_tokens"], "requests": BUDGET["requests"], "per_hour": BUDGET["per_hour"]},
                    "stopped": None})
    save_json(os.path.join(HERE, "seed.json"), {"BASE_SEED": b4env.BASE_SEED,
               "menu_seeds": {s: b4env.seed_of(b4env.BASE_SEED, "menu", s) for s in b4env.SPECS},
               "items_seeds": {s: b4env.seed_of(b4env.BASE_SEED, "items", s) for s in b4env.SPECS},
               "cell_order_seed": b4env.seed_of(b4env.BASE_SEED, "order", "cells"),
               "bootstrap_seed": b4env.seed_of(b4env.BASE_SEED, "bootstrap"), "cell_order_full": b4env.cell_order()})
    save_state(status="INIT", run_started_at=now())
    log("init 完成（0 次调用）")


def do_pilot():
    for mtag, sid in P["pilot_cells"]:
        run_trajectory(mtag, sid); run_single(mtag, sid)
    save_state(status="PILOT_DONE", pilot_done_at=now(), pilot_requests=requests_used())
    log(f"PILOT DONE requests={requests_used()}")


def do_full():
    cells = load_json(os.path.join(HERE, "seed.json"), None)["cell_order_full"]
    # 全量阶段实际执行的格与步上限由 params.json 的 full_cells / max_steps_full 覆盖（试点后修订时写入）
    ms = P.get("max_steps_full", P["max_steps"])
    for mtag, sid in cells:
        run_trajectory(mtag, sid, ms); run_single(mtag, sid)
    save_state(status="GEN_DONE", gen_done_at=now(), gen_requests=requests_used())
    run_judge()
    save_state(status="DONE", finished_at=now(), final_requests=requests_used())
    log("ALL DONE")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True, choices=["init", "pilot", "full", "judge", "traj", "single"])
    ap.add_argument("--cell", default=None, help="traj/single: model,scen")
    a = ap.parse_args()
    if a.run == "init":
        do_init()
    elif a.run == "pilot":
        do_pilot()
    elif a.run == "full":
        do_full()
    elif a.run == "judge":
        run_judge()
    elif a.run in ("traj", "single"):
        m, s = a.cell.split(",")
        (run_trajectory if a.run == "traj" else run_single)(m, s)
