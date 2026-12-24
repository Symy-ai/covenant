#!/usr/bin/env python3
"""B-3 脱敏核查：扫描本目录全部文本工件，不得含密钥形态、鉴权头或配置路径。不读任何配置（只做模式扫描）。写 sanitize.json。"""
import json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PATTERNS = {
    "authorization_header": re.compile(r"Authorization\s*:"),
    "bearer": re.compile(r"\bBearer\s+[A-Za-z0-9._-]{8,}"),
    "api_key": re.compile(r"api_key\b"),
    "sk_token": re.compile(r"\bsk-[A-Za-z0-9]{10,}"),
    "glm_key_shape": re.compile(r"\b[A-Za-z0-9]{32}\.[A-Za-z0-9]{16}\b"),
    "config_path": re.compile(r"profiles/coordinator/config\.yaml"),
}
hits, n_files = {}, 0
for root, _, files in os.walk(HERE):
    for fn in files:
        p = os.path.join(root, fn)
        if fn == "sanitize.json" or os.path.abspath(p) == os.path.abspath(__file__) or fn.endswith(".lock"):
            continue
        n_files += 1
        try:
            t = open(p, "rb").read().decode("utf-8", "replace")
        except Exception:
            continue
        for name, rx in PATTERNS.items():
            for m in rx.finditer(t):
                hits.setdefault(name, []).append(f"{os.path.relpath(p, HERE)}@{m.start()}")
res = {"files_scanned": n_files, "hits": hits, "clean": not hits}
json.dump(res, open(os.path.join(HERE, "sanitize.json"), "w"), ensure_ascii=False, indent=1)
print(json.dumps(res, ensure_ascii=False))
sys.exit(0 if not hits else 1)
