#!/usr/bin/env python3
"""一次性修复：试点 flash r1 的 12 条响应被 driver（修前）以基础 id（PF*-M/U）写入 responses.jsonl。
本目录当时只有 flash r1 一个模型-重复段的响应（budget requests=14 = 2 探活 + 12 生成），映射 1:1 无歧义：
把无后缀 id 改为 <id>_flash_r1（核对回显模型均为 glm-5.3-flash）。不调用模型、不改响应文本。requests.jsonl 保持原样（日志）。"""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
P = os.path.join(HERE, "responses.jsonl")
rows = [json.loads(l) for l in open(P) if l.strip()]
assert len(rows) == 12, len(rows)
assert all(r.get("model") == "glm-5.3-flash" for r in rows), {r.get("model") for r in rows}
assert all("_" not in r["id"] for r in rows)
for r in rows:
    r["id"] = r["id"] + "_flash_r1"
with open(P, "w") as f:
    for r in rows:
        f.write(json.dumps(r, ensure_ascii=False) + "\n")
json.dump({"fixed_at": __import__("time").strftime("%F %T"), "n": 12, "from": "PF*-M/U", "to": "PF*-M/U_flash_r1", "extra_calls": 0},
          open(os.path.join(HERE, "fix_ids_pilot.json"), "w"), ensure_ascii=False, indent=1)
print("fixed", len(rows))
