#!/usr/bin/env python3
"""一次性：归档 glm-5.3（m3）在 max_tokens=1024 下截断（finish=length）的 r1 响应 5 条，使驱动器以 max_tokens 3072 重跑同一条目；
登记 rejudge.json。r2 的 2 条截断件不重跑（预算），保留为 invalid。不调用模型、不改任何响应文本。"""
import json, os, shutil, time
HERE = os.path.dirname(os.path.abspath(__file__))
P = os.path.join(HERE, "responses.jsonl")
rows = [json.loads(l) for l in open(P) if l.strip()]
trunc_r1 = [r for r in rows if r["id"].endswith("_m3_r1") and r.get("finish") == "length"]
trunc_r2 = [r for r in rows if r["id"].endswith("_m3_r2") and r.get("finish") == "length"]
assert len(trunc_r1) == 5, len(trunc_r1)
d = os.path.join(HERE, "truncated-1024"); os.makedirs(d, exist_ok=True)
with open(os.path.join(d, "responses_m3_r1_truncated_1024.jsonl"), "w") as f:
    for r in trunc_r1:
        f.write(json.dumps(r, ensure_ascii=False) + "\n")
keep = [r for r in rows if r not in trunc_r1]
with open(P, "w") as f:
    for r in keep:
        f.write(json.dumps(r, ensure_ascii=False) + "\n")
json.dump(sorted(r["id"] for r in trunc_r1), open(os.path.join(HERE, "rejudge.json"), "w"), ensure_ascii=False, indent=1)
json.dump({"at": time.strftime("%F %T"), "archived_r1": [r["id"] for r in trunc_r1], "kept_invalid_r2": [r["id"] for r in trunc_r2],
           "completion_tokens": [r["usage"]["completion_tokens"] for r in trunc_r1]}, open(os.path.join(d, "README.json"), "w"), ensure_ascii=False, indent=1)
print("archived", len(trunc_r1), "kept", len(keep), "r2 truncated kept", len(trunc_r2))
