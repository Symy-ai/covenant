#!/usr/bin/env python3
"""脱敏核查：扫描 B-5 目录（及 scratch 下 B-5）全部文本文件，查密钥样式/鉴权头/配置路径字样。
模式名只在本脚本 docstring 出现；命中时打印上下文供人工判定。不读任何密钥/配置。输出 sanitize.json。"""
import json, os, re, time

HERE = os.path.dirname(os.path.abspath(__file__))
SCRATCH = "/home/spark/.hermes/profiles/coordinator/cache/scratch/paper-experiments/B-5"
PATTERNS = {
    "key_like": re.compile(r"sk-[A-Za-z0-9]{16,}"),
    "bearer": re.compile(r"Bearer\s+[A-Za-z0-9._-]{8,}"),
    "hex32_plus": re.compile(r"(?<![0-9a-f])[0-9a-f]{32,64}(?![0-9a-f])"),   # 长 hex：需人工看（sha256 摘要会命中）
    "cfg_path": re.compile(r"\.hermes/profiles/coordinator/config"),
    "cfg_name": re.compile(r"config\.yaml"),
    "api_key_field": re.compile(r"api_key\s*[:=]\s*[\"']?[A-Za-z0-9]{8,}"),
}
hits = []
files = []
for root in (HERE, SCRATCH):
    if not os.path.isdir(root):
        continue
    for dp, dn, fn in os.walk(root):
        if "__pycache__" in dp:
            continue
        for f in fn:
            if f == "sanitize_check.py":
                continue
            p = os.path.join(dp, f)
            try:
                txt = open(p, "r", errors="replace").read()
            except Exception:
                continue
            files.append(os.path.relpath(p, HERE))
            for name, pat in PATTERNS.items():
                for m in pat.finditer(txt):
                    ctx = txt[max(0, m.start() - 40):m.end() + 20].replace("\n", " ")
                    hits.append({"file": os.path.relpath(p, HERE), "pattern": name, "ctx": ctx})
hard = [h for h in hits if h["pattern"] in ("key_like", "bearer", "cfg_path", "cfg_name", "api_key_field")]
hexh = [h for h in hits if h["pattern"] == "hex32_plus"]
res = {"at": time.strftime("%F %T"), "files_scanned": len(files), "hard_hits": hard, "hex_hits_n": len(hexh),
       "hex_hits_in": sorted({h["file"] for h in hexh}), "clean": len(hard) == 0}
json.dump(res, open(os.path.join(HERE, "sanitize.json"), "w"), ensure_ascii=False, indent=1)
print(json.dumps({k: v for k, v in res.items() if k != "hex_hits_in"}, ensure_ascii=False)[:1500])
