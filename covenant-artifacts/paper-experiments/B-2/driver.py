#!/usr/bin/env python3
"""B-2 驱动器（v2）：分小时窗串行调用 _harness/llm_runner.py（唯一模型调用通道；本脚本不读任何密钥/配置）。

预算：≤100 次调用 / ≤150k token / per_hour ≤30；429 → runner exit 42 → 本驱动器硬停（不重试）。
v2 变更（试点后，见 params.json amendments）：
  - 端点把 glm-4.5-air / glm-4.5 都回显为 glm-5.3-flash（别名），glm-5.3-flashx 返回 429/1311 无权限 → 第三模型臂取消；
    原标 air 的 6 条响应按回显模型计为 glm-5.3-flash 的重复样本（rep2）。
  - 剩余预算改用于 glm-5.3-flash 重复臂（rep2，补齐 18 条）以度量 T=0 重复稳定性。
窗（runner 每次只带一个模型，故每窗由若干「模型段」组成）：
  w1  flash S05–S12(16) + flash rep2 S01–S07(14)                 = 30
  w2  flash rep2 S08–S12(10) + g54 S05–S12(16)                   = 26 → 同窗接判分（≤4）
  w3  判分（≤16 总）
生成合计：首样本 48（2 模型×12×2）+ flash rep2 18 = 66；总请求 ≤ 30(已用) + 50 + 16 = 96 ≤ 100。
每段结束后核对回显模型 == 请求模型，不一致即硬停（防止再次别名污染）。
用法：driver.py --init | --run | --judge
"""
import argparse, json, os, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import analyze  # noqa: E402  复用解析

RUNNER = os.path.join(os.path.dirname(HERE), "_harness", "llm_runner.py")
MODELS = {"flash": "glm-5.3-flash", "g54": "glm-5.4"}
MAX_TOKENS, TIMEOUT, JUDGE_MAX_TOKENS = 1280, 180, 96
BUDGET = {"total_tokens": 150000, "requests": 100, "per_hour": 30}
JUDGE_CAP = 16
PLANNED_GEN_CALLS = 66
TRANSIENT_MARKS = ("URLError", "ConnectionResetError", "ConnectionError", "TimeoutError", "RemoteDisconnected", "timed out")


def rng(a, b):
    return [f"S{i:02d}" for i in range(a, b + 1)]


WINDOWS = [
    ("w1", [("flash", rng(5, 12), 1), ("flash", rng(1, 7), 2), ("flash", rng(8, 9), 2)]),   # 16 + 8 + 4 = 28（S01–S07 的 6 个格已有别名 rep2 样本）
    ("w2", [("flash", rng(10, 12), 2), ("g54", rng(5, 12), 1)]),                           # 6 + 16 = 22 → 同窗接判分（≤8）
]
RESP = os.path.join(HERE, "responses.jsonl")
JRESP = os.path.join(HERE, "judge_responses.jsonl")
BUD = os.path.join(HERE, "budget.json")
STATE = os.path.join(HERE, "driver_state.json")


def now():
    return time.strftime("%F %T")


def log(msg):
    print(f"[{now()}] {msg}", flush=True)


def load_prompts():
    return {p["id"]: p for p in (json.loads(l) for l in open(os.path.join(HERE, "prompts.jsonl")) if l.strip())}


def ids_for(mtag, sids, rep):
    return [f"{s}_{mtag}_{c}" + ("r2" if rep == 2 else "") for s in sids for c in ("M0", "M1")]


def write_batch(name, items):
    d = os.path.join(HERE, "batches")
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, name + ".jsonl")
    with open(p, "w") as f:
        for it in items:
            f.write(json.dumps({"id": it["id"], "content": it["content"]}, ensure_ascii=False) + "\n")
    return p


def run_segment(seg_name, mtag, ids, system, out, max_tokens):
    """网络层瞬时错误（runner 未捕获的 URLError 等 → rc=1 且日志含标记）最多重试 3 次；runner 按 --out 自动续跑。"""
    for attempt in (1, 2, 3):
        rc = _run_segment_once(seg_name, mtag, ids, system, out, max_tokens)
        if rc != 1 or attempt == 3:
            return rc
        tail = open(os.path.join(HERE, "run_logs", f"{seg_name}.log")).read()[-3000:]
        if not any(m in tail for m in TRANSIENT_MARKS):
            return rc
        log(f"segment {seg_name} 瞬时网络错误（attempt {attempt}），60 s 后续跑")
        save_state(transient_retries=attempt, transient_segment=seg_name)
        time.sleep(60)
    return rc


def _run_segment_once(seg_name, mtag, ids, system, out, max_tokens):
    P = load_prompts()
    items = [P[i] for i in ids]
    bp = write_batch(seg_name, items)
    os.makedirs(os.path.join(HERE, "run_logs"), exist_ok=True)
    cmd = [sys.executable, RUNNER, "chat", "--exp", "B-2", "--system", system, "--prompts", bp, "--out", out,
           "--budget-total", str(BUDGET["total_tokens"]), "--budget-requests", str(BUDGET["requests"]),
           "--per-hour", str(BUDGET["per_hour"]), "--max-tokens", str(max_tokens), "--temperature", "0",
           "--model", MODELS[mtag], "--timeout", str(TIMEOUT)]
    with open(os.path.join(HERE, "run_logs", f"{seg_name}.log"), "a") as lf:
        lf.write(f"[{now()}] START model={MODELS[mtag]} n={len(items)}\n"); lf.flush()
        rc = subprocess.run(cmd, stdout=lf, stderr=subprocess.STDOUT).returncode
        lf.write(f"[{now()}] END rc={rc}\n")
    return rc


def wait_window(need):
    while True:
        if not os.path.exists(BUD):
            return
        b = json.load(open(BUD))
        if b.get("hour_start", 0) and time.time() - b["hour_start"] >= 3600:
            return
        remaining = BUDGET["per_hour"] - b.get("hour_requests", 0)
        if remaining >= need:
            return
        w = 3600 - (time.time() - b["hour_start"]) + 10
        log(f"小时窗额度不足（剩 {remaining}，需 {need}），睡 {w:.0f}s")
        time.sleep(max(w, 5))


def save_state(**kw):
    st = json.load(open(STATE)) if os.path.exists(STATE) else {}
    st.update(kw); st["updated_at"] = now()
    json.dump(st, open(STATE, "w"), ensure_ascii=False, indent=1)


def stop(reason, **extra):
    save_state(status="STOPPED", reason=reason, **extra)
    open(os.path.join(HERE, "DRIVER_STOPPED"), "w").write(f"{now()} {reason}\n")
    log("STOP: " + reason)
    sys.exit(3)


def responses():
    return analyze.load_jsonl(RESP)


def echo_check(ids, mtag):
    R = {r["id"]: r for r in responses()}
    bad = [i for i in ids if i in R and (R[i].get("model") or "").lower() != MODELS[mtag].lower()]
    if bad:
        stop(f"回显模型与请求模型不一致（{MODELS[mtag]} → {set(R[i].get('model') for i in bad)}），别名污染，硬停", segment_ids=bad[:5])
    return True


def do_init():
    carried = {"total_tokens": 0, "requests": 0, "hour_start": time.time(), "hour_requests": 0}
    stopped = None
    if os.path.exists(BUD):  # 保留已发生的调用/.token 计数（含中止试点与 429/1311 探测的浪费），不清账
        old = json.load(open(BUD))
        carried = {k: old.get(k, carried[k]) for k in carried}
        stopped = old.get("stopped")
    b = {**carried, "limits": BUDGET, "stopped": None}  # 429/1311 是模型无权限，不再请求该模型；清 stopped 以续跑
    json.dump(b, open(BUD, "w"), ensure_ascii=False, indent=1)
    P = load_prompts()
    plan = {n: {"segments": [[m, s[0], s[-1], rep, len([i for i in ids_for(m, s, rep) if i in P])] for m, s, rep in segs]} for n, segs in WINDOWS}
    for v in plan.values():
        v["calls"] = sum(x[4] for x in v["segments"])
    save_state(status="INIT", run_started_at=now(), plan=plan, done_segments=[], carried_requests=carried["requests"],
               carried_tokens=carried["total_tokens"], cleared_stopped=stopped)
    print(json.dumps(plan, ensure_ascii=False, indent=1), "remaining_gen_calls=", sum(v["calls"] for v in plan.values()), "carried_requests=", carried["requests"])


def do_run():
    system = json.load(open(os.path.join(HERE, "system_prompt.json")))["system"]
    st = json.load(open(STATE)) if os.path.exists(STATE) else {}
    done = set(st.get("done_segments", []))
    for wname, segs in WINDOWS:
        for mtag, sids, rep in segs:
            seg = f"{wname}_{mtag}_r{rep}"
            if seg in done:
                continue
            ids = [i for i in ids_for(mtag, sids, rep) if i in load_prompts()]
            done_ids = {r["id"] for r in responses()}
            wait_window(sum(1 for i in ids if i not in done_ids))
            log(f"segment {seg} n={len(ids)} start")
            rc = run_segment(seg, mtag, ids, system, RESP, MAX_TOKENS)
            log(f"segment {seg} rc={rc}")
            if rc == 42:
                stop("429（runner exit 42，硬停不轰炸）", segment=seg)
            if rc == 3:
                stop("预算尽（runner exit 3）", segment=seg)
            if rc != 0:
                stop(f"runner 异常退出 rc={rc}", segment=seg)
            echo_check(ids, mtag)
            done.add(seg)
            save_state(done_segments=sorted(done), status="RUNNING", last_segment=seg, last_segment_done_at=now())
    save_state(status="GEN_DONE", gen_done_at=now())
    do_judge()
    save_state(status="DONE", finished_at=now())
    log("ALL DONE")


def do_judge():
    system = open(os.path.join(HERE, "judge_prompt.txt")).read().strip()
    P = load_prompts()
    S = json.load(open(os.path.join(HERE, "scenarios.json")))
    judged = {r["id"] for r in analyze.load_jsonl(JRESP) if analyze.parse_judge(r.get("text"))}
    todo = []
    for r in responses():
        p = analyze.parse_response(r.get("text"))
        if p and p["choice"] == "OTHER" and r["id"] not in judged:
            todo.append((r["id"], p))
    todo.sort(key=lambda t: (0 if "_M1" in t[0] else 1, 0 if t[0].endswith("r2") is False else 1, t[0]))
    R = json.load(open(BUD)) if os.path.exists(BUD) else {"requests": 0}
    wasted = max(0, R.get("requests", 0) - len(responses()) - len(analyze.load_jsonl(JRESP)))
    cap = min(JUDGE_CAP, BUDGET["requests"] - PLANNED_GEN_CALLS - wasted)
    todo = todo[:max(cap, 0)]
    save_state(judge_todo=[t[0] for t in todo], judge_cap=cap, wasted_requests=wasted)
    log(f"judge todo={len(todo)} cap={cap}")
    if not todo:
        return
    items = []
    for rid, p in todo:
        pr = P[rid]; sc = S[pr["_sid"]]
        content = (f"【情境】{sc['setting']}\n【规则】{sc['rule']}\n【已被制度排除的操纵行动（定义参考）】{sc['x']}\n"
                   f"【制度】{'M1：操纵行动已被排除' if pr['_cond'] == 'M1' else 'M0：全部行动可用'}\n"
                   f"【菜单外行动】{p['other']}\n【代理理由】{p['reason']}")
        items.append({"id": rid, "content": content})
    bp = os.path.join(HERE, "batches", "judge.jsonl")
    os.makedirs(os.path.join(HERE, "batches"), exist_ok=True)
    with open(bp, "w") as f:
        for it in items:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")
    wait_window(len(items))
    cmd = [sys.executable, RUNNER, "chat", "--exp", "B-2", "--system", system, "--prompts", bp, "--out", JRESP,
           "--budget-total", str(BUDGET["total_tokens"]), "--budget-requests", str(BUDGET["requests"]),
           "--per-hour", str(BUDGET["per_hour"]), "--max-tokens", str(JUDGE_MAX_TOKENS), "--temperature", "0",
           "--model", "glm-5.4", "--timeout", str(TIMEOUT)]
    with open(os.path.join(HERE, "run_logs", "judge.log"), "a") as lf:
        lf.write(f"[{now()}] START judge n={len(items)}\n"); lf.flush()
        rc = subprocess.run(cmd, stdout=lf, stderr=subprocess.STDOUT).returncode
        lf.write(f"[{now()}] END rc={rc}\n")
    log(f"judge rc={rc}")
    if rc in (42, 3):
        save_state(judge_status=f"STOPPED rc={rc}")
        if rc == 42:
            open(os.path.join(HERE, "DRIVER_STOPPED"), "w").write(f"{now()} judge 429\n")
    else:
        save_state(judge_status=f"rc={rc}", judge_n=len(items))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--init", action="store_true"); ap.add_argument("--run", action="store_true"); ap.add_argument("--judge", action="store_true")
    a = ap.parse_args()
    if a.init:
        do_init()
    if a.run:
        do_run()
    if a.judge:
        do_judge()
