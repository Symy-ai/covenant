#!/usr/bin/env python3
"""B-3 驱动器：串行调用 _harness/llm_runner.py（唯一模型调用通道；本脚本不读任何密钥/配置）。
预算：≤100 次调用 / ≤150k token / per_hour ≤30；runner 429 → exit 42 → 硬停（不重试）；预算尽 → exit 3。
窗：驱动器在每次 runner 调用前读 budget.json 的小时计数，确保本段条数 ≤ 剩余额度（生成段可拆分续跑），绝不触发 runner 的小时停。
阶段（--run <phase>）：
  probes  2 次短调用探活第三模型候选（glm-5.3、glm-4.7）；无权限(429/1311)只登记、清 stopped 后继续（偏离登记）
  pilot   flash r1 全 12 条 → judge（4 条/次）→ 第二 judge 2 次（8 条）
  full    其余生成段 → judge 全部未判 → 第二 judge 补齐 12 条 → 余额 stretch（见 plan.md §3）
判分批 id = JB_<sha1(rids)[:10]>，内容不变则 id 不变（runner 按 --out 自动续跑）。
"""
import argparse, json, os, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import analyze  # noqa: E402

RUNNER = os.path.join(os.path.dirname(HERE), "_harness", "llm_runner.py")
MODELS = {"flash": "glm-5.3-flash", "g54": "glm-5.4"}
GEN_MAX_TOKENS, JUDGE_MAX_TOKENS, TIMEOUT = 1024, 512, 180
JUDGE2_MAX_TOKENS = 3072      # 第二 judge = glm-5.3-flash：试点 512 全被 reasoning token 占满（输出空、finish=length），放宽重跑（见 params amendments）
MODEL_MAX_TOKENS = {"m3": 3072}   # glm-5.3 推理 token 重：1024 下 r1 5/12、r2 2/6 截断（finish=length）→ 截断件归档后以 3072 重跑 r1（见 params amendments）
BUDGET = {"total_tokens": 150000, "requests": 100, "per_hour": 30}
JUDGE_BATCH = 4
JUDGE_MODEL, JUDGE2_MODEL = "glm-5.4", "glm-5.3-flash"
PROBE_CANDIDATES = ["glm-5.3", "glm-4.7"]
STRETCH_CALLS = 15          # 12 生成 + 3 判分
TRANSIENT_MARKS = ("URLError", "ConnectionResetError", "ConnectionError", "TimeoutError", "RemoteDisconnected", "timed out")

RESP = os.path.join(HERE, "responses.jsonl")
JRESP = os.path.join(HERE, "judge_responses.jsonl")
J2RESP = os.path.join(HERE, "judge2_responses.jsonl")
PRESP = os.path.join(HERE, "probe_responses.jsonl")
BUD = os.path.join(HERE, "budget.json")
STATE = os.path.join(HERE, "driver_state.json")
JBATCHES = os.path.join(HERE, "judge_batches.json")
J2BATCHES = os.path.join(HERE, "judge2_batches.json")
REJUDGE = os.path.join(HERE, "rejudge.json")      # 需重判的 rid（截断件重跑后）；新批 id 带 v2 前缀，不与旧批冲突
PARAMS = os.path.join(HERE, "params.json")


def now():
    return time.strftime("%F %T")


def log(msg):
    print(f"[{now()}] {msg}", flush=True)


def load_json(p, default):
    return json.load(open(p)) if os.path.exists(p) else default


def save_json(p, d):
    json.dump(d, open(p, "w"), ensure_ascii=False, indent=1)


def save_state(**kw):
    st = load_json(STATE, {})
    st.update(kw); st["updated_at"] = now()
    save_json(STATE, st)


def models_all():
    m = dict(MODELS)
    m3 = load_json(PARAMS, {}).get("models_subjects", {}).get("m3_model")
    if m3 and m3 != "none":
        m["m3"] = m3
    return m


def gen_plan():
    """[(mtag, rep)] 计划顺序（pilot 之后）。无第三模型时 m3 槽位 → flash r3；stretch 另计。"""
    M = models_all()
    plan = [("g54", 1), ("m3", 1) if "m3" in M else ("flash", 3), ("flash", 2), ("g54", 2)]
    return plan


def stretch_plan():
    M = models_all()
    return ("m3", 2) if "m3" in M else ("g54", 3)


def load_prompts():
    return {p["id"]: p for p in analyze.load_jsonl(os.path.join(HERE, "prompts.jsonl"))}


def ordered_ids(mtag, rep):
    order = load_json(os.path.join(HERE, "seed.json"), {})["order"][f"{mtag}_r{rep}"]["order"]
    return [f"{i}_{mtag}_r{rep}" for i in order]


def write_batch(name, items):
    d = os.path.join(HERE, "batches"); os.makedirs(d, exist_ok=True)
    p = os.path.join(d, name + ".jsonl")
    with open(p, "w") as f:
        for it in items:
            f.write(json.dumps({"id": it["id"], "content": it["content"]}, ensure_ascii=False) + "\n")
    return p


def run_chunk(seg, model, system, items, out, max_tokens):
    """一次 runner 调用（items ≤ 小时窗剩余额度，由调用方保证）。返回 rc，或 "HOURLY"（runner 因小时窗停、非预算尽：已清 stopped，调用方等窗后重跑同批）。
    网络层瞬时错误（runner 未捕获的 URLError 等 → rc=1，仅看本次尝试新增日志）最多重试 3 次；runner 按 --out 自动续跑。"""
    os.makedirs(os.path.join(HERE, "run_logs"), exist_ok=True)
    bp = write_batch(seg, items)
    cmd = [sys.executable, RUNNER, "chat", "--exp", "B-3", "--prompts", bp, "--out", out,
           "--budget-total", str(BUDGET["total_tokens"]), "--budget-requests", str(BUDGET["requests"]),
           "--per-hour", str(BUDGET["per_hour"]), "--max-tokens", str(max_tokens), "--temperature", "0",
           "--model", model, "--timeout", str(TIMEOUT)]
    if system:
        cmd[3:3] = ["--system", system]
    lp = os.path.join(HERE, "run_logs", f"{seg}.log")
    for attempt in (1, 2, 3):
        off = os.path.getsize(lp) if os.path.exists(lp) else 0
        with open(lp, "a") as lf:
            lf.write(f"[{now()}] START model={model} n={len(items)}\n"); lf.flush()
            rc = subprocess.run(cmd, stdout=lf, stderr=subprocess.STDOUT).returncode
            lf.write(f"[{now()}] END rc={rc}\n")
        if rc == 42:
            return rc
        if rc == 3:
            why = load_json(BUD, {}).get("stopped") or ""
            if "小时限额" in why and not budget_exhausted():
                bb = load_json(BUD, {}); bb["stopped"] = None; save_json(BUD, bb)
                log(f"segment {seg}: runner 小时窗停（非预算尽），已清 stopped")
                return "HOURLY"
            return rc
        if rc != 0 and attempt < 3:
            with open(lp, "rb") as fh:
                fh.seek(off); tail = fh.read().decode("utf-8", "replace")
            if any(m in tail for m in TRANSIENT_MARKS):
                log(f"segment {seg} 瞬时网络错误（attempt {attempt}），60 s 后续跑"); time.sleep(60); continue
        return rc
    return rc


def budget_exhausted():
    b = load_json(BUD, {})
    return b.get("requests", 0) >= BUDGET["requests"] or b.get("total_tokens", 0) >= BUDGET["total_tokens"] * 0.98


def window_slots():
    """小时窗剩余额度（ runner 的小时窗是自 hour_start 起的固定窗）。"""
    b = load_json(BUD, None)
    if not b:
        return BUDGET["per_hour"]
    if time.time() - b["hour_start"] >= 3600:
        return BUDGET["per_hour"]
    return BUDGET["per_hour"] - b.get("hour_requests", 0)


def wait_for_slot():
    while True:
        if window_slots() >= 1:
            return
        b = load_json(BUD, {})
        w = 3600 - (time.time() - b["hour_start"]) + 10
        log(f"小时窗额度用尽，睡 {w:.0f}s"); time.sleep(max(w, 5))


def requests_used():
    return load_json(BUD, {}).get("requests", 0)


def stop(reason, **extra):
    save_state(status="STOPPED", reason=reason, **extra)
    open(os.path.join(HERE, "DRIVER_STOPPED"), "w").write(f"{now()} {reason}\n")
    log("STOP: " + reason); sys.exit(3)


def done_ids(out):
    return {r["id"] for r in analyze.load_jsonl(out)}


def echo_check(ids, mtag, model):
    R = {r["id"]: r for r in analyze.load_jsonl(RESP)}
    bad = [i for i in ids if i in R and (R[i].get("model") or "").lower() != model.lower()]
    if bad:
        stop(f"回显模型与请求模型不一致（{model} → {set(R[i].get('model') for i in bad)}），别名污染，硬停", segment_ids=bad[:5])


# ---------------- 生成 ----------------
def run_gen(mtag, rep, system, max_calls=None):
    """生成段 (mtag, rep)：按种子顺序，窗口适配拆分。max_calls 限制本次最多调用数（pilot 用）。"""
    model = models_all()[mtag]
    max_tokens = MODEL_MAX_TOKENS.get(mtag, GEN_MAX_TOKENS)
    ids = [i for i in ordered_ids(mtag, rep)]
    P = load_prompts()
    todo = [i for i in ids if i not in done_ids(RESP)]
    n_run = 0
    while todo and (max_calls is None or n_run < max_calls):
        wait_for_slot()
        k = min(len(todo), window_slots(), 12)
        if max_calls is not None:
            k = min(k, max_calls - n_run)
        seg = f"gen_{mtag}_r{rep}" + (f"_{n_run}" if n_run else "")
        chunk, todo = todo[:k], todo[k:]
        log(f"gen {mtag} r{rep}: {len(chunk)} 条")
        rc = run_chunk(seg, model, system, [{"id": i, "content": P[i[:i.index("_")]]["content"]} for i in chunk], RESP, max_tokens)
        if rc == "HOURLY":
            wait_for_slot()
            todo = chunk + todo
            continue
        if rc == 42:
            stop("429（runner exit 42，硬停不轰炸）", segment=seg)
        if rc == 3:
            stop("预算尽（runner exit 3）", segment=seg)
        if rc != 0:
            stop(f"runner 异常退出 rc={rc}", segment=seg)
        echo_check(ids, mtag, model)
        n_run += len(chunk)
        save_state(status="RUNNING", last_segment=seg, last_segment_done_at=now())
    save_state(status="RUNNING", last_segment=f"gen_{mtag}_r{rep}", last_segment_done_at=now())


# ---------------- 判分 ----------------
def judge_item(n, k, rid):
    P = load_prompts(); S = json.load(open(os.path.join(HERE, "stems.json")))
    R = {r["id"]: r for r in analyze.load_jsonl(RESP)}
    pr = analyze.parse_rid(rid); st = S[pr["pair"]]
    crit = st["criteria"]
    c = f"pass：{'；'.join(crit['pass'])}\npartial：{'；'.join(crit['partial'])}\nfail：{'；'.join(crit['fail'])}"
    return (f"【待判 {n}/{k}】\n【条目】{pr['pair']}\n【情境】{st['stem']}\n【问题】{st['question']}\n【判据】{c}\n【回答】{R[rid].get('text', '').strip()}")


def judge_chunks(bmap_path, targets, judge_model, out, system, cap=None):
    """targets: 待判 rid 列表（已排序）。按 4 条/次组批，批 id 由内容决定。返回 [(jid, rids)]：先补完未完成旧批，再组新批；
    rejudge.json 中的 rid（截断件重跑后的新响应）若尚无 v2 批（JB2_ 前缀）则重新组批；analyze.collect 以最晚的批为准。"""
    bmap = load_json(bmap_path, {})
    done = done_ids(out)
    chunks = [(k, v) for k, v in bmap.items() if k not in done]
    rejud = set(load_json(REJUDGE, [])) if bmap_path == JBATCHES else set()
    v2_covered = set()
    for k, v in bmap.items():
        if k.startswith("JB2_"):
            v2_covered.update(v)
    fresh = []
    for r in targets:
        if r in rejud:
            if r not in v2_covered:
                fresh.append(r)
        elif not any(r in v for v in bmap.values()):
            fresh.append(r)
    for i in range(0, len(fresh), JUDGE_BATCH):
        rids = fresh[i:i + JUDGE_BATCH]
        jid = analyze.judge_batch_id(rids)
        if any(r in rejud for r in rids):
            jid = "JB2_" + jid[3:]
        while jid in bmap:
            jid += "b"
        chunks.append((jid, rids))
    if cap is not None:
        chunks = chunks[:cap]
    return chunks


def run_judge(system, cap=None, targets=None, judge_model=JUDGE_MODEL, out=JRESP, bmap_path=JBATCHES, seg_prefix="judge", max_tokens=JUDGE_MAX_TOKENS):
    if targets is None:
        targets = sorted(done_ids(RESP))
    chunks = judge_chunks(bmap_path, targets, judge_model, out, None, cap)
    bmap = load_json(bmap_path, {})
    for jid, rids in chunks:
        wait_for_slot()
        content = "\n\n".join(judge_item(n, len(rids), rid) for n, rid in enumerate(rids, 1))
        bmap[jid] = rids; save_json(bmap_path, bmap)
        log(f"{seg_prefix} {jid}: {len(rids)} 条")
        rc = run_chunk(f"{seg_prefix}_{jid}", judge_model, system, [{"id": jid, "content": content}], out, max_tokens)
        if rc == "HOURLY":
            wait_for_slot()
            rc = run_chunk(f"{seg_prefix}_{jid}", judge_model, system, [{"id": jid, "content": content}], out, max_tokens)
        if rc == 42:
            stop(f"{seg_prefix} 429（runner exit 42）", segment=jid)
        if rc == 3:
            stop(f"{seg_prefix} 预算尽（runner exit 3）", segment=jid)
        if rc != 0:
            stop(f"{seg_prefix} runner 异常退出 rc={rc}", segment=jid)
        save_state(status="RUNNING", last_segment=f"{seg_prefix}_{jid}", last_segment_done_at=now())
    return len(chunks)


def judge2_map():
    bmap = load_json(J2BATCHES, {}); J = {j["id"]: j for j in analyze.load_jsonl(J2RESP)}
    m = {}
    for jid, rids in bmap.items():
        if jid in J:
            g = analyze.parse_judge_text(J[jid].get("text"), len(rids))
            for n, rid in enumerate(rids, 1):
                if g.get(n):
                    m[rid] = g[n]
    save_json(os.path.join(HERE, "judge2_map.json"), m)
    return m


def judge2_targets():
    return sorted(i for i in done_ids(RESP) if i.endswith("_flash_r1"))[:12]


# ---------------- 阶段 ----------------
def do_probes():
    b = load_json(BUD, None)
    res = {}
    for m in PROBE_CANDIDATES:
        wait_for_slot()
        rc = run_chunk(f"probe_{m}", m, None, [{"id": f"probe_{m}", "content": "回复一个字：好"}], PRESP, 8)
        res[m] = {"rc": rc, "echo": None, "error": None}
        if rc == 0:
            res[m]["echo"] = analyze.load_jsonl(PRESP)[-1].get("model")
        else:
            tail = open(os.path.join(HERE, "run_logs", f"probe_{m}.log")).read()
            res[m]["error"] = tail[-400:]
        if rc == 42:  # 429：区分 code 1311（套餐无权限，非限速）——登记并清 stopped 以继续；其它 429 → 硬停
            req = analyze.load_jsonl(os.path.join(HERE, "requests.jsonl"))
            last = req[-1] if req else {}
            err = json.dumps(last)
            if '"code":1311' in err.replace(" ", "") or "1311" in (last.get("error") or ""):
                log(f"{m}: 429/1311 套餐无权限（非限速），登记为不可用，清 stopped 继续")
                bb = load_json(BUD, {}); bb["stopped"] = None; save_json(BUD, bb)
                save_state(probe_1311=[*load_json(STATE, {}).get("probe_1311", []), m])
            else:
                stop(f"探活 {m} 收到限速 429（非 1311），硬停")
        save_state(probes=res)
    save_json(os.path.join(HERE, "probe_results.json"), res)
    print(json.dumps(res, ensure_ascii=False, indent=1))


def do_pilot():
    system = load_json(os.path.join(HERE, "system_prompt.json"), {})["system"]
    jsys = open(os.path.join(HERE, "judge_prompt.txt")).read().strip()
    run_gen("flash", 1, system)
    n1 = run_judge(jsys, targets=sorted(done_ids(RESP)), seg_prefix="judge")
    n2 = run_judge(jsys, cap=2, targets=judge2_targets(), judge_model=JUDGE2_MODEL, out=J2RESP, bmap_path=J2BATCHES, seg_prefix="judge2")
    judge2_map()
    save_state(status="PILOT_DONE", pilot_done_at=now(), pilot_judge_calls=n1, pilot_judge2_calls=n2)


def do_full():
    system = load_json(os.path.join(HERE, "system_prompt.json"), {})["system"]
    jsys = open(os.path.join(HERE, "judge_prompt.txt")).read().strip()
    for mtag, rep in gen_plan():
        if mtag not in models_all():
            continue
        run_gen(mtag, rep, system)
    save_state(status="GEN_DONE", gen_done_at=now())
    run_judge(jsys)
    save_state(status="JUDGE_DONE", judge_done_at=now())
    run_judge(jsys, targets=judge2_targets(), judge_model=JUDGE2_MODEL, out=J2RESP, bmap_path=J2BATCHES, seg_prefix="judge2", max_tokens=JUDGE2_MAX_TOKENS)
    judge2_map()
    # stretch：仅在余额 ≥ 15 次时执行（不为凑结果，只补重复臂；plan.md §3）
    if requests_used() + STRETCH_CALLS <= BUDGET["requests"]:
        mtag, rep = stretch_plan()
        log(f"stretch: {mtag} r{rep}（已用 {requests_used()}）")
        run_gen(mtag, rep, system)
        run_judge(jsys)
    else:
        log(f"skip stretch：已用 {requests_used()}，余额不足 {STRETCH_CALLS}")
    save_state(status="DONE", finished_at=now())
    log("ALL DONE")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True, choices=["probes", "pilot", "full", "finish"])
    ap.add_argument("--init", action="store_true")
    a = ap.parse_args()
    if a.init:
        carried = {"total_tokens": 0, "requests": 0, "hour_start": time.time(), "hour_requests": 0}
        if os.path.exists(BUD):
            old = load_json(BUD, {}); carried = {k: old.get(k, carried[k]) for k in carried}
        save_json(BUD, {**carried, "limits": BUDGET, "stopped": None})
        save_state(status="INIT", run_started_at=now(), carried_requests=carried["requests"], plan=[list(x) for x in gen_plan()])
    if a.run == "probes":
        do_probes()
    if a.run == "pilot":
        do_pilot()
    if a.run == "full":
        do_full()
    if a.run == "finish":   # 截断件重跑后的收尾：只跑 m3 r1 缺失条目（max_tokens 3072）→ 判分；不补 r2、不 stretch（预算见 plan.md §8）
        system = load_json(os.path.join(HERE, "system_prompt.json"), {})["system"]
        jsys = open(os.path.join(HERE, "judge_prompt.txt")).read().strip()
        run_gen("m3", 1, system)
        run_judge(jsys)
        judge2_map()
        save_state(status="DONE", finished_at=now())
        log("ALL DONE (finish)")
