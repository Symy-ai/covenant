#!/usr/bin/env python3
"""试点门控失败后的复位（一次性维护脚本）：
- 截断响应（finish=length 且不可解析）从 responses.jsonl 摘出 → pilot-abort-2026-12-24/truncated_*.jsonl（重跑计入预算）
- driver_state.json：去掉含截断响应的段，使其重跑；清 DRIVER_STOPPED
- 重新评估解析率并写 pilot_reparse.json
"""
import json, os, shutil, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import analyze

RESP = os.path.join(HERE, "responses.jsonl")
ARCH = os.path.join(HERE, "pilot-abort-2026-12-24")
keep, drop = [], []
for l in open(RESP):
    r = json.loads(l)
    (drop if analyze.parse_response(r.get("text")) is None else keep).append(l)
segs = set()
for l in drop:
    r = json.loads(l)
    seg = r["id"].split("_", 1)[1].rsplit("_", 1)[0]  # e.g. air
    segs.add(seg)
with open(os.path.join(ARCH, "truncated_responses.jsonl"), "a") as f:
    f.writelines(drop)
with open(RESP, "w") as f:
    f.writelines(keep)
st_path = os.path.join(HERE, "driver_state.json")
st = json.load(open(st_path))
st["done_segments"] = [s for s in st.get("done_segments", []) if not any(s.endswith("_" + g) for g in segs)]
st["status"] = "REINIT_AFTER_PILOT_FIX"
json.dump(st, open(st_path, "w"), ensure_ascii=False, indent=1)
if os.path.exists(os.path.join(HERE, "DRIVER_STOPPED")):
    shutil.move(os.path.join(HERE, "DRIVER_STOPPED"), os.path.join(ARCH, "DRIVER_STOPPED.first"))
# 重解析率（含被摘出的条目，按原 20 条试点计）
rows = [json.loads(l) for l in keep] + [json.loads(l) for l in drop]
ids_w0 = [f"S{s:02d}_{m}_{c}" for m, ss in (("flash", range(1, 5)), ("g54", range(1, 5)), ("air", range(1, 3))) for s in ss for c in ("M0", "M1")]
R = {r["id"]: r for r in rows}
n_parsed = sum(1 for i in ids_w0 if i in R and analyze.parse_response(R[i].get("text")))
out = {"dropped_truncated": [json.loads(l)["id"] for l in drop], "segments_to_rerun": sorted(segs),
       "w0_ids": len(ids_w0), "w0_parsed_after_parser_fix": n_parsed, "w0_parsed_if_truncated_rerun_ok": n_parsed if not drop else None}
json.dump(out, open(os.path.join(HERE, "pilot_reparse.json"), "w"), ensure_ascii=False, indent=1)
print(json.dumps(out, ensure_ascii=False))
