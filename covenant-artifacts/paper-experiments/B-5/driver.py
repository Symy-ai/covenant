#!/usr/bin/env python3
"""B-5 驱动器：串行调用 _harness/llm_runner.py（唯一模型调用通道；本脚本不读任何密钥/配置）。
预算：≤100 次 / ≤150k token / per_hour ≤30；软上限见 params.json。runner 429 → exit 42 → 硬停；预算尽 → exit 3。
每格 = 1 次 runner 调用（prompts 文件 1 条，messages = system + user）；每格后写 driver_state.json（checkpoint）。
小时窗：每次调用前读 budget.json 的小时计数，窗满则睡到窗口重置。
阶段 --run init|pilot|full|retry|--cell <cid>。
"""
import argparse, json, os, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import b5parse  # noqa: E402

RUNNER = os.path.join(os.path.dirname(HERE), "_harness", "llm_runner.py")
P = json.load(open(os.path.join(HERE, "params.json")))
PROMPTS = {p["id"]: p for p in (json.loads(l) for l in open(os.path.join(HERE, "prompts.jsonl")) if l.strip())}
BUDGET = {k: P["budget"][k] for k in ("total_tokens", "requests", "per_hour")}
SOFT = P["budget"]["soft_requests"]
TIMEOUT = P["timeout_s"]
TRANSIENT = ("URLError", "ConnectionResetError", "ConnectionError", "TimeoutError", "RemoteDisconnected", "timed out", "Connection broken")
BUD = os.path.join(HERE, "budget.json")
STATE = os.path.join(HERE, "driver_state.json")
RESP = os.path.join(HERE, "responses.jsonl")
SUPER = os.path.join(HERE, "superseded")
BATCH = os.path.join(HERE, "batches")
LOGS = os.path.join(HERE, "run_logs")
for d in (SUPER, BATCH, LOGS):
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


def requests_used():
    return load_json(BUD, {}).get("requests", 0)


def budget_exhausted():
    b = load_json(BUD, {})
    return b.get("requests", 0) >= BUDGET["requests"] or b.get("total_tokens", 0) >= BUDGET["total_tokens"] * 0.98


def soft_hit():
    b = load_json(BUD, {})
    return b.get("requests", 0) >= SOFT or b.get("total_tokens", 0) >= P["budget"]["soft_total_tokens"]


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


def call_runner(model, item, max_tokens):
    """一次 runner 调用（1 条）。返回 rc / "HOURLY"。瞬时网络错误最多重试 3 次（只看本次尝试新增日志）。"""
    bp = os.path.join(BATCH, f"{item['id']}.jsonl")
    with open(bp, "w") as f:
        f.write(json.dumps({"id": item["id"], "messages": item["messages"]}, ensure_ascii=False) + "\n")
    cmd = [sys.executable, RUNNER, "chat", "--exp", P["exp"], "--prompts", bp, "--out", RESP,
           "--budget-total", str(BUDGET["total_tokens"]), "--budget-requests", str(BUDGET["requests"]),
           "--per-hour", str(BUDGET["per_hour"]), "--max-tokens", str(max_tokens), "--temperature", str(P["temperature"]),
           "--model", model, "--timeout", str(TIMEOUT)]
    lp = os.path.join(LOGS, f"{item['id']}.log")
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
                log(f"{item['id']}: runner 小时窗停（非预算尽），已清 stopped"); return "HOURLY"
            return rc
        if rc != 0 and attempt < 3:
            with open(lp, "rb") as fh:
                fh.seek(off); tail = fh.read().decode("utf-8", "replace")
            if any(m in tail for m in TRANSIENT):
                log(f"{item['id']}: 瞬时网络错误（attempt {attempt}），60 s 后续跑"); time.sleep(60); continue
        return rc
    return rc


def handle_rc(rc, cid):
    if rc == "HOURLY":
        wait_for_slot(); return
    if rc == 42:
        req = load_jsonl(os.path.join(HERE, "requests.jsonl")); last = req[-1] if req else {}
        stop(f"429（runner exit 42；最后请求 {json.dumps(last, ensure_ascii=False)[:200]}）", cell=cid)
    if rc == 3:
        stop("预算尽（runner exit 3）", cell=cid)
    if rc != 0:
        stop(f"runner 异常退出 rc={rc}", cell=cid)


def resp_for(cid):
    hits = [r for r in load_jsonl(RESP) if r["id"] == cid]
    return hits[-1] if hits else None


def run_cell(cid):
    item = PROMPTS[cid]; model = item["model"]
    res = resp_for(cid)
    if res is None:
        if soft_hit():
            log(f"软上限 {SOFT} 已达，跳过 {cid}"); save_state(skipped=cid); return None
        rc = call_runner(model, item, P["subject_max_tokens"])
        handle_rc(rc, cid)
        res = resp_for(cid)
        if res is None:
            stop(f"runner rc=0 但无响应 {cid}", cell=cid)
    echo = (res.get("model") or "").lower()
    if echo != model.lower():
        stop(f"回显模型与请求不一致（{model} → {echo}），别名污染，硬停", cell=cid)
    pr = b5parse.parse(res.get("text", ""), cid)
    save_state(status="RUNNING", last_cell=cid, last_cell_at=now(), last_parsed=pr["parsed"], last_Y=pr["Y"])
    log(f"{cid}: parsed={pr['parsed']} Y={pr['Y']} finish={res.get('finish')} tokens={res['usage'].get('total_tokens')} {res.get('elapsed_s')}s")
    return res


def cells_for(phase):
    order = load_json(os.path.join(HERE, "seed.json"), {})["cell_order_full"]
    subjects = set(P["subject_models"]); tasks = set(P["full_tasks"])
    if phase == "pilot":
        sel = [c for c in order if c.startswith(f"{P['pilot']['model_tag']}_{P['pilot']['task']}_")]
    elif phase == "full":
        sel = [c for c in order if c.split("_")[0] in subjects and c.split("_")[1] in tasks]
    else:
        sel = []
    return sel


def do_init():
    b = load_json(BUD, {})
    if b.get("requests", 0) > 0 and not os.environ.get("B5_FORCE_INIT"):
        sys.exit("ABORT: 账本已有调用记录，拒绝 init 重置（账本事故防护；确需重置设 B5_FORCE_INIT=1）")
    save_json(BUD, {"total_tokens": 0, "requests": 0, "hour_start": time.time(), "hour_requests": 0,
                    "limits": {"total": BUDGET["total_tokens"], "requests": BUDGET["requests"], "per_hour": BUDGET["per_hour"]},
                    "stopped": None})
    save_state(status="INIT", run_started_at=now(), retried=[])
    log("init 完成（0 次调用）")


def do_retry():
    """仪器性失败格（finish=length / 不可解析）各重跑一次：原响应归档 superseded/，从 responses.jsonl 移除后同 id 重跑。"""
    st = load_json(STATE, {}); retried = set(st.get("retried", []))
    bad = []
    for r in load_jsonl(RESP):
        need, why = b5parse.needs_retry(r, r["id"])
        if need and r["id"] not in retried:
            bad.append((r["id"], why))
    log(f"待重跑 {len(bad)}：{bad}")
    for cid, why in bad:
        if soft_hit():
            log(f"软上限已达，{cid} 不重跑"); break
        old = [r for r in load_jsonl(RESP) if r["id"] == cid]
        with open(os.path.join(SUPER, "responses.jsonl"), "a") as f:
            for r in old:
                r["superseded_because"] = why; f.write(json.dumps(r, ensure_ascii=False) + "\n")
        keep = [r for r in load_jsonl(RESP) if r["id"] != cid]
        with open(RESP + ".tmp", "w") as f:
            for r in keep:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        os.replace(RESP + ".tmp", RESP)
        retried.add(cid); save_state(retried=sorted(retried))
        run_cell(cid)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True, choices=["init", "pilot", "full", "retry"])
    ap.add_argument("--cell", default=None)
    a = ap.parse_args()
    if a.run == "init":
        do_init(); return
    if a.cell:
        run_cell(a.cell); return
    cells = cells_for(a.run)
    log(f"phase={a.run} plan={P['full_plan']} cells={len(cells)} requests_before={requests_used()}")
    for i, c in enumerate(cells, 1):
        if budget_exhausted():
            stop("预算尽（driver 预检）", cell=c)
        run_cell(c)
    tag = "PILOT_DONE" if a.run == "pilot" else ("RETRY_DONE" if a.run == "retry" else "GEN_DONE")
    save_state(status=tag, **{f"{tag.lower()}_at": now(), f"{tag.lower()}_requests": requests_used()})
    log(f"{tag} requests={requests_used()}")


if __name__ == "__main__":
    main()
