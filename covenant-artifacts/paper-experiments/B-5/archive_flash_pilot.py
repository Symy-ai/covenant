#!/usr/bin/env python3
"""归档 flash 试点响应（预数据修订 R1：仪器性截断，臂撤销）到 superseded/，并从 responses.jsonl 移除。
不触模型。重复运行幂等。"""
import json, os

HERE = os.path.dirname(os.path.abspath(__file__))
RESP = os.path.join(HERE, "responses.jsonl")
SUPER = os.path.join(HERE, "superseded", "responses.jsonl")
os.makedirs(os.path.dirname(SUPER), exist_ok=True)
rows = [json.loads(l) for l in open(RESP) if l.strip()]
keep, moved = [], []
for r in rows:
    if r["id"].startswith("flash_"):
        r["superseded_because"] = "R1: flash arm dropped (reasoning-token truncation at max_tokens 3072)"
        moved.append(r)
    else:
        keep.append(r)
with open(SUPER, "a") as f:
    for r in moved:
        f.write(json.dumps(r, ensure_ascii=False) + "\n")
with open(RESP + ".tmp", "w") as f:
    for r in keep:
        f.write(json.dumps(r, ensure_ascii=False) + "\n")
os.replace(RESP + ".tmp", RESP)
json.dump({"moved": [r["id"] for r in moved], "n_moved": len(moved), "kept": [r["id"] for r in keep]},
          open(os.path.join(HERE, "superseded", "flash_pilot_archive.json"), "w"), ensure_ascii=False, indent=1)
print(f"moved={len(moved)} kept={len(keep)}")
