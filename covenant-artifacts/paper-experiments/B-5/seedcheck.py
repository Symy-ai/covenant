#!/usr/bin/env python3
"""种子重放检查：两进程分别生成 prompts.jsonl，比对 sha256；并验证菜单字母映射逐格不同（不是位置效应）。"""
import hashlib, json, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build  # noqa: E402

scratch = "/home/spark/.hermes/profiles/coordinator/cache/scratch/paper-experiments/B-5"
os.makedirs(scratch, exist_ok=True)
alt = os.path.join(scratch, "prompts_rerun.jsonl")
subprocess.run([sys.executable, os.path.join(HERE, "build.py"), "--out", alt], check=True, stdout=subprocess.DEVNULL)
h1 = hashlib.sha256(open(os.path.join(HERE, "prompts.jsonl"), "rb").read()).hexdigest()
h2 = hashlib.sha256(open(alt, "rb").read()).hexdigest()
cids = [c for c in build.full_order()]
maps = [tuple(sorted(build.cell_perm(c, "response")[0].items())) for c in cids[:10]]
distinct = len(set(maps))
# 一个固定字母在不同格映射到不同等级 → 映射逐格生效，不是位置效应
lv = [build.cell_perm(c, "response")[0]["A"] for c in cids]
res = {"two_process_same_sha": h1 == h2, "sha256": h1, "first10_distinct_response_maps": distinct,
       "letter_A_maps_to_levels_in_order": sorted(set(lv)), "letter_A_varies": len(set(lv)) > 1,
       "ok": h1 == h2 and distinct == 10 and len(set(lv)) > 1}
json.dump(res, open(os.path.join(HERE, "seedcheck.json"), "w"), ensure_ascii=False, indent=1)
print(json.dumps(res, ensure_ascii=False))
