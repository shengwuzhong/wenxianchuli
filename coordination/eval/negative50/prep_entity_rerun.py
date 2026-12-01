# -*- coding: utf-8 -*-
"""把 50 篇负例 + 42 篇疑似漏抽的 JSON 输入复制到隔离 out，供 --stage entity 重跑。"""
import io
import json
import os
import shutil
import sys

ROOT = r'D:\处理工具\2\multidoc-ocr-compare-main'
SRC = os.path.join(ROOT, 'out')
NEG = os.path.join(ROOT, 'coordination', 'eval', 'negative50', 'negative50.json')
DST = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'out_agent', 'deepseek', 'neg50')
KEEP = ('.json', '.jsonl', '.txt')


def main():
    neg = json.load(io.open(NEG, encoding='utf-8'))
    docs = [d['doc'] for d in neg['docs']] + [s['doc'] for s in neg.get('suspects_excluded') or []]
    docs = list(dict.fromkeys(docs))
    if os.path.isdir(DST):
        shutil.rmtree(DST)
    n_files = 0
    ok, missing = [], []
    for d in docs:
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
                    n_files += 1
        if os.path.isdir(os.path.join(dst, 'unified')):
            ok.append(d)
        else:
            missing.append(d)
    print(json.dumps({'docs': len(docs), 'with_unified': len(ok),
                      'missing': missing, 'files': n_files, 'dst': DST},
                     ensure_ascii=False))


if __name__ == '__main__':
    main()
