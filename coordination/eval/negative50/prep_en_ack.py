# -*- coding: utf-8 -*-
"""找出含英文致谢句式的文档，并把 JSON 输入复制进隔离 out。"""
import io
import json
import os
import re
import shutil
import sys

ROOT = r'D:\处理工具\2\multidoc-ocr-compare-main'
OUT = os.path.join(ROOT, 'out')
DST = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'out_agent', 'deepseek', 'neg50')
KEEP = ('.json', '.jsonl', '.txt')

EN = re.compile(r"(?:this\s+work\s+was\s+supported\s+by|(?:partly\s+)?supported\s+by\s+(?:the\s+)?"
                r"(?:Grant|JSPS|NSF|NIH|MEXT|ERC|DFG|CAS)|Grant[- ]in[- ]Aid|JSPS\s+KAKENHI|"
                r"KAKENHI\s+Grant|funded\s+by\s+(?:the\s+)?(?:Grant|NSF|JSPS|NIH))", re.I)


def main():
    docs, filled, empty = [], 0, 0
    for d in sorted(os.listdir(OUT)):
        fp = os.path.join(OUT, d, 'merged.json')
        if not os.path.isfile(fp):
            continue
        try:
            txt = io.open(fp, encoding='utf-8-sig').read()
        except Exception:
            continue
        if not EN.search(txt):
            continue
        mf = os.path.join(OUT, d, 'metadata.json')
        if not os.path.isfile(mf):
            continue
        try:
            m = json.load(io.open(mf, encoding='utf-8-sig'))
        except Exception:
            continue
        (filled := filled + 1) if (m.get('funding') or []) else (empty := empty + 1)
        docs.append(d)

    n = 0
    for d in docs:
        src, dst = os.path.join(OUT, d), os.path.join(DST, d)
        for dirpath, _dirs, files in os.walk(src):
            rel = os.path.relpath(dirpath, src)
            target = os.path.join(dst, rel) if rel != '.' else dst
            os.makedirs(target, exist_ok=True)
            for f in files:
                if f.lower().endswith(KEEP):
                    shutil.copy2(os.path.join(dirpath, f), os.path.join(target, f))
                    n += 1
    print(json.dumps({'en_docs': len(docs), 'funding_filled_before': filled,
                      'funding_empty_before': empty, 'copied_files': n, 'dst': DST,
                      'docs': docs}, ensure_ascii=False))


if __name__ == '__main__':
    main()
