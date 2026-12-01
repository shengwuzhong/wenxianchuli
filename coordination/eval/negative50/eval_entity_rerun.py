# -*- coding: utf-8 -*-
"""重跑后可量化的两个数：负例上的误报率、疑似漏抽的规则覆盖率。"""
import io
import json
import os
import sys

ROOT = r'D:\处理工具\2\multidoc-ocr-compare-main'
NEG = os.path.join(ROOT, 'coordination', 'eval', 'negative50', 'negative50.json')
ISO = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'out_agent', 'deepseek', 'neg50')
FIELDS = ('funding', 'software', 'datasets')


def load(p):
    return json.load(io.open(p, encoding='utf-8-sig'))


def vals(meta, k):
    v = meta.get(k)
    if isinstance(v, dict):
        v = v.get('value')
    if v is None:
        return []
    return v if isinstance(v, list) else [v]


def main():
    neg = load(NEG)
    negs = [d['doc'] for d in neg['docs']]
    sus = [s['doc'] for s in neg.get('suspects_excluded') or []]

    def scan(docs):
        out = {'n': 0, 'per_field': {f: 0 for f in FIELDS}, 'details': []}
        for doc in docs:
            fp = os.path.join(ISO, doc, 'metadata.json')
            if not os.path.isfile(fp):
                continue
            out['n'] += 1
            try:
                m = load(fp)
            except Exception:
                continue
            hit = {f: vals(m, f) for f in FIELDS}
            for f in FIELDS:
                if hit[f]:
                    out['per_field'][f] += 1
            if any(hit.values()):
                out['details'].append({'doc': doc,
                                       **{f: hit[f][:3] for f in FIELDS if hit[f]}})
        return out

    a = scan(negs)
    b = scan(sus)
    res = {
        'negative_set': {'n': a['n'], 'false_positive_docs': len(a['details']),
                         'fp_rate': round(100.0 * len(a['details']) / max(1, a['n']), 1),
                         'per_field': a['per_field'], 'examples': a['details'][:10]},
        'suspect_set': {'n': b['n'], 'recovered_by_rules': len(b['details']),
                        'recovery_rate': round(100.0 * len(b['details']) / max(1, b['n']), 1),
                        'per_field': b['per_field'], 'examples': b['details'][:10]},
    }
    print(json.dumps(res, ensure_ascii=False, indent=1))
    io.open(os.path.join(ROOT, 'coordination', 'eval', 'negative50',
                         'entity_rerun_eval.json'), 'w', encoding='utf-8').write(
        json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
