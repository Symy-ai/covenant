#!/usr/bin/env python3
"""公用 LLM 实验 runner（论文实验线 B 类）。
- 密钥只从 Hermes coordinator 配置运行时读取，绝不写入任何产物/日志。
- 硬预算：总 token、总请求数、每小时请求数；每次调用前预检，不足即停（exit 3）。
- 429：硬停不轰炸（exit 42，写 STOPPED 标记）；5xx/超时：最多重试 1 次（30s 退避）。
- 账本：budget.json（原子写）；逐请求日志 requests.jsonl（无密钥）。
用法：
  llm_runner.py chat --exp B-1 --budget-total 400000 --budget-requests 400 --per-hour 150 \
      --system "..." --prompts prompts.jsonl --out responses.jsonl [--max-tokens 512] [--temperature 0] [--model X] [--concurrency 1]
  prompts.jsonl 每行: {"id": "...", "content": "..."} 或 {"id": "...", "messages": [...]}
  输出每行: {"id", "text", "usage", "model", "elapsed_s", "stop_reason"?}
  llm_runner.py models --exp B-1   # 列出端点可用模型（记 1 次请求）
"""
import argparse, json, os, re, sys, time, urllib.request, urllib.error, threading, fcntl

CFG = "/home/spark/.hermes/profiles/coordinator/config.yaml"
ROOT = "/home/spark/briefs/paper-experiments"

def load_cfg():
    cfg = open(CFG).read()
    key = re.search(r'^\s*api_key:\s*["\']?([^"\'\s]+)', cfg, re.M).group(1)
    base = re.search(r'^\s*base_url:\s*["\']?([^"\'\s]+)', cfg, re.M).group(1)
    model = re.search(r'^\s*default:\s*["\']?([^"\'\s]+)', cfg, re.M).group(1)
    return key, base.rstrip('/'), model

class Budget:
    def __init__(self, path, total, requests, per_hour):
        self.path = path; self.lock = threading.Lock()
        if os.path.exists(path):
            self.d = json.load(open(path))
        else:
            self.d = {"total_tokens": 0, "requests": 0, "hour_start": time.time(), "hour_requests": 0,
                      "limits": {"total": total, "requests": requests, "per_hour": per_hour}, "stopped": None}
        self.d["limits"] = {"total": total, "requests": requests, "per_hour": per_hour}
        if self.d.get("stopped"):
            sys.exit(f"ABORT: 账本已标记 STOPPED: {self.d['stopped']}（要重跑请换 --exp 或手工清 stopped 字段）")
    def _save(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(self.d, f, ensure_ascii=False, indent=1); f.flush(); os.fsync(f.fileno())
        os.replace(tmp, self.path)
    def precheck(self, est_tokens):
        with self.lock:
            now = time.time()
            if now - self.d["hour_start"] >= 3600:
                self.d["hour_start"] = now; self.d["hour_requests"] = 0
            L = self.d["limits"]
            if L["requests"] and self.d["requests"] >= L["requests"]:
                return "请求总数达上限"
            if L["per_hour"] and self.d["hour_requests"] >= L["per_hour"]:
                wait = 3600 - (now - self.d["hour_start"])
                return f"小时限额达上限，{wait:.0f}s 后重置"
            if L["total"] and self.d["total_tokens"] + est_tokens > L["total"]:
                return f"token 预算不足（已用 {self.d['total_tokens']}，需 {est_tokens}，上限 {L['total']}）"
            self.d["requests"] += 1; self.d["hour_requests"] += 1
            self._save()
            return None
    def add(self, tokens):
        with self.lock:
            self.d["total_tokens"] += tokens; self._save()
    def stop(self, why):
        with self.lock:
            self.d["stopped"] = f"{time.strftime('%F %T')} {why}"; self._save()

def call(key, base, model, messages, max_tokens, temperature, timeout):
    body = json.dumps({"model": model, "messages": messages, "max_tokens": max_tokens, "temperature": temperature}).encode()
    req = urllib.request.Request(base + "/chat/completions", data=body,
                                 headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
    t = time.time()
    try:
        r = urllib.request.urlopen(req, timeout=timeout)
        d = json.loads(r.read())
        u = d.get("usage", {}) or {}
        return {"text": d["choices"][0]["message"].get("content", ""), "usage": u, "model": d.get("model", model),
                "elapsed_s": round(time.time() - t, 2), "finish": d["choices"][0].get("finish_reason")}
    except urllib.error.HTTPError as e:
        msg = e.read()[:300].decode("utf-8", "replace")
        return {"http_error": e.code, "error": msg, "elapsed_s": round(time.time() - t, 2)}

def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("chat")
    c.add_argument("--exp", required=True); c.add_argument("--system", default=None)
    c.add_argument("--prompts", required=True); c.add_argument("--out", required=True)
    c.add_argument("--budget-total", type=int, default=0); c.add_argument("--budget-requests", type=int, default=0)
    c.add_argument("--per-hour", type=int, default=120); c.add_argument("--max-tokens", type=int, default=512)
    c.add_argument("--temperature", type=float, default=0.0); c.add_argument("--model", default=None)
    c.add_argument("--timeout", type=int, default=180); c.add_argument("--limit", type=int, default=0, help="只跑前 N 条（试点）")
    m = sub.add_parser("models"); m.add_argument("--exp", required=True)
    a = ap.parse_args()
    key, base, default_model = load_cfg()
    exp_dir = os.path.join(ROOT, a.exp); os.makedirs(exp_dir, exist_ok=True)
    bpath = os.path.join(exp_dir, "budget.json")
    lock = open(os.path.join(exp_dir, ".lock"), "w"); fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    if a.cmd == "models":
        req = urllib.request.Request(base + "/models", headers={"Authorization": "Bearer " + key})
        try:
            d = json.loads(urllib.request.urlopen(req, timeout=60).read())
            ids = [x.get("id") for x in d.get("data", [])]
            json.dump({"models": ids, "at": time.strftime("%F %T")}, open(os.path.join(exp_dir, "models.json"), "w"), ensure_ascii=False, indent=1)
            print("\n".join(ids))
        except urllib.error.HTTPError as e:
            print("HTTP", e.code, e.read()[:200]); sys.exit(1)
        return
    budget = Budget(bpath, a.budget_total, a.budget_requests, a.per_hour)
    model = a.model or default_model
    done = set()
    if os.path.exists(a.out):
        for line in open(a.out):
            try: done.add(json.loads(line)["id"])
            except Exception: pass
    items = [json.loads(l) for l in open(a.prompts) if l.strip()]
    if a.limit: items = items[:a.limit]
    log = open(os.path.join(exp_dir, "requests.jsonl"), "a")
    out = open(a.out, "a")
    n_ok = n_err = 0
    for it in items:
        if it["id"] in done: continue
        msgs = it.get("messages") or ([{"role": "system", "content": a.system}] if a.system else []) + [{"role": "user", "content": it["content"]}]
        est = a.max_tokens + sum(len(json.dumps(m, ensure_ascii=False)) // 2 for m in msgs)
        why = budget.precheck(est)
        if why:
            print("STOP:", why); budget.stop(why); sys.exit(3)
        res = None
        for attempt in (1, 2):
            res = call(key, base, model, msgs, a.max_tokens, a.temperature, a.timeout)
            log.write(json.dumps({"id": it["id"], "attempt": attempt, **{k: v for k, v in res.items() if k != "text"}}, ensure_ascii=False) + "\n"); log.flush()
            if res.get("http_error") == 429:
                budget.stop("429 rate limit（硬停不轰炸）"); print("STOP: 429"); sys.exit(42)
            if res.get("http_error") in (500, 502, 503, 504) and attempt == 1:
                time.sleep(30); continue
            break
        if "http_error" in res:
            n_err += 1; print("ERR", it["id"], res["http_error"], res.get("error", "")[:120]); continue
        budget.add(res["usage"].get("total_tokens", est))
        out.write(json.dumps({"id": it["id"], **res}, ensure_ascii=False) + "\n"); out.flush(); n_ok += 1
        print(f"OK {it['id']} tokens={res['usage'].get('total_tokens')} {res['elapsed_s']}s")
    print(f"DONE ok={n_ok} err={n_err} total_tokens={budget.d['total_tokens']} requests={budget.d['requests']}")

if __name__ == "__main__":
    main()
