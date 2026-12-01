# -*- coding: utf-8 -*-
"""对比 300 篇在「旧 prompt / 新 prompt」下的 LLM 产出。

用法: python compare_v1_v2.py <v1_root> <v2_root>
两个 root 都是 llm_neg*/ner_lite 这一层（glob 会递归找 ner_lite.json）。
"""
import glob
import io
import json
import os
import sys

ROOT = r'D:\处理工具\2\multidoc-ocr-compare-main'
SET = os.path.join(ROOT, 'coordination', 'eval', 'adv300', 'adv300.json')


def index(base):
    return {os.path.basename(os.path.dirname(f)): f
            for f in glob.glob(os.path.join(base, '**', 'ner_lite.json'), recursive=True)}


def load(fp):
    try:
        return json.load(io.open(fp, encoding='utf-8-sig'))
    except Exception:
        return {}


def recs(fp):
    j = load(fp)
    out = []
    for r in j.get('records') or []:
        sl = None
        for loc in (r.get('locations') or [])[:1]:
            for s in (loc.get('segments') or [])[:1]:
                sl = s.get('slice')
        out.append((r.get('kind'), r.get('name_model') or '', sl))
    return out


def main():
    v1, v2 = sys.argv[1], sys.argv[2]
    i1, i2 = index(v1), index(v2)
    data = json.load(io.open(SET, encoding='utf-8'))
    summary = {'docs': len(data['docs']), 'v1_indexed': len(i1), 'v2_indexed': len(i2)}
    changed, gained, lost = [], [], []
    for e in data['docs']:
        d = e['doc']
        a = recs(i1[d]) if d in i1 else []
        b = recs(i2[d]) if d in i2 else []
        if a == b:
            continue
        changed.append(d)
        fa = {(k, n) for k, n, _ in a if k == 'funding'}
        fb = {(k, n) for k, n, _ in b if k == 'funding'}
        if fb - fa:
            gained.append({'doc': d, 'added': sorted(fb - fa)})
        if fa - fb:
            lost.append({'doc': d, 'removed': sorted(fa - fb)})
    summary.update({'docs_changed': len(changed), 'funding_gained': len(gained),
                    'funding_lost': len(lost)})
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    print('--- funding 新增（前 12）---')
    for x in gained[:12]:
        print('  %-34s %s' % (x['doc'][:34], [n[:50] for _, n in x['added']]))
    print('--- funding 消失（前 12）---')
    for x in lost[:12]:
        print('  %-34s %s' % (x['doc'][:34], [n[:50] for _, n in x['removed']]))
    io.open(os.path.join(ROOT, 'coordination', 'eval', 'adv300', 'v1_v2_compare.json'),
            'w', encoding='utf-8').write(json.dumps(
                {'summary': summary, 'gained': gained, 'lost': lost,
                 'changed_docs': changed}, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
