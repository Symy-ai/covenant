#!/usr/bin/env python3
"""账本修复：init 误重置了 budget.json（清掉了 flash 试点 10 次 / 36,548 token 与小时窗计数）。
按 superseded/responses.jsonl 与 requests.jsonl 的逐条记录恢复 requests / total_tokens / hour_requests / hour_start。
幂等：只在 requests 少于 requests.jsonl 行数时补。不触模型。"""
import json, os, time

HERE = os.path.dirname(os.path.abspath(__file__))
BUD = os.path.join(HERE, "budget.json")
b = json.load(open(BUD))
req = [json.loads(l) for l in open(os.path.join(HERE, "requests.jsonl")) if l.strip()]
ok_calls = [r for r in req if "http_error" not in r]
n_log = len(ok_calls)
if b["requests"] >= n_log:
    print(f"账本已完整 requests={b['requests']} >= log {n_log}，无需修复"); raise SystemExit
# 每次成功调用的 token：responses.jsonl ∪ superseded/responses.jsonl 按 id 查 usage；日志无 token 字段
usage = {}
for p in (os.path.join(HERE, "responses.jsonl"), os.path.join(HERE, "superseded", "responses.jsonl")):
    if os.path.exists(p):
        for l in open(p):
            r = json.loads(l); usage[r["id"]] = r["usage"]["total_tokens"]
tok = sum(usage.get(r["id"], 0) for r in ok_calls)
missing = [r["id"] for r in ok_calls if r["id"] not in usage]
first_ts = None
# requests.jsonl 无时间戳；窗口起点取最早 run 日志 START 行不可靠，改用 budget 旧 hour_start（init 前）——从 seed/run 日志不可得，
# 因此 hour_start 取 flash 试点启动时刻 2026-12-24 12:07:02 CST（run_pilot.log START 行）。
hour_start = time.mktime(time.strptime("2026-12-24 12:07:02", "%Y-%m-%d %H:%M:%S"))
now = time.time()
in_window = 0 if now - hour_start >= 3600 else n_log
b.update({"requests": n_log, "total_tokens": tok, "hour_requests": in_window, "hour_start": hour_start, "stopped": None})
tmp = BUD + ".tmp"; json.dump(b, open(tmp, "w"), ensure_ascii=False, indent=1); os.replace(tmp, BUD)
json.dump({"repaired_at": time.strftime("%F %T"), "requests": n_log, "total_tokens": tok, "missing_usage_ids": missing,
           "hour_start_source": "run_pilot.log START 行 2026-12-24 12:07:02"},
          open(os.path.join(HERE, "budget_repair.json"), "w"), ensure_ascii=False, indent=1)
print(json.dumps({"requests": n_log, "total_tokens": tok, "hour_requests": in_window, "missing": missing}, ensure_ascii=False))
