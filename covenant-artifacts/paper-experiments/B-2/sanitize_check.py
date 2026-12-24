#!/usr/bin/env python3
"""脱敏核查：扫描 B-2 目录全部文本工件，不得含密钥形态或鉴权头。不读任何配置（只做模式扫描）。
模式：Authorization / Bearer / api_key / sk-… / <32位字母数字>.<16位字母数字>（GLM key 形态） / config 路径。
排除本脚本自身与 *.py 的 docstring 行（脚本内不得出现这些模式——若有也报出，由人工判断）。写 sanitize.json。"""
import json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PATTERNS = {
    "authorization_header": re.compile(r"Authorization\s*:", re.I),
    "bearer": re.compile(r"\bBearer\s+[A-Za-z0-9._-]{8,}"),
    "api_key": re.compile(r"api_key\b", re.I),
    "sk_token": re.compile(r"\bsk-[A-Za-z0-9]{10,}"),
    "glm_key_shape": re.compile(r"\b[A-Za-z0-9]{32}\.[A-Za-z0-9]{16}\b"),
    "config_path": re.compile(r"profiles/coordinator/config\.yaml"),
}
hits = {}
n_files = 0
for root, _, files in os.walk(HERE):
    for fn in files:
        p = os.path.join(root, fn)
        if fn in ("sanitize.json",) or os.path.abspath(p) == os.path.abspath(__file__):
            continue
        if fn.endswith((".lock",)):
            continue
        n_files += 1
        try:
            t = open(p, "rb").read().decode("utf-8", "replace")
        except Exception:
            continue
        for name, rx in PATTERNS.items():
            for m in rx.finditer(t):
                hits.setdefault(name, []).append(f"{os.path.relpath(p, HERE)}@{m.start()}")
res = {"files_scanned": n_files, "hits": {k: v for k, v in hits.items()}, "clean": not hits}
json.dump(res, open(os.path.join(HERE, "sanitize.json"), "w"), ensure_ascii=False, indent=1)
print(json.dumps(res, ensure_ascii=False))
sys.exit(0 if not hits else 1)
