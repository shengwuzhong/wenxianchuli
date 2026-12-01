# -*- coding: utf-8 -*-
"""把指定文档的 JSON 输入复制到隔离 out，供端到端 entity 阶段验证。"""
import io
import json
import os
import shutil
import sys

ROOT = r'D:\处理工具\2\multidoc-ocr-compare-main'
SRC = os.path.join(ROOT, 'out')
DST = sys.argv[1]
DOCS = sys.argv[2:]
KEEP = ('.json', '.jsonl', '.txt')

if os.path.isdir(DST):
    shutil.rmtree(DST)
n = 0
ok, missing = [], []
for d in DOCS:
    src = os.path.join(SRC, d)
    if not os.path.isdir(src):
        missing.append(d)
        continue
    dst = os.path.join(DST, d)
    for dirpath, _dirs, files in os.walk(src):
        rel = os.path.relpath(dirpath, src)
        target = os.path.join(dst, rel) if rel != '.' else dst
        os.makedirs(target, exist_ok=True)
        for f in files:
            if f.lower().endswith(KEEP):
                shutil.copy2(os.path.join(dirpath, f), os.path.join(target, f))
                n += 1
    ok.append(d)
print(json.dumps({'docs': len(DOCS), 'copied': ok, 'missing': missing, 'files': n},
                 ensure_ascii=False))
