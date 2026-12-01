# -*- coding: utf-8 -*-
"""按类别拆 300 篇结果：只有 funding 记录才是误报候选（这批文档 funding 本就为空）。"""
import glob
import io
import json
import os
import re

ROOT = r'D:\处理工具\2\multidoc-ocr-compare-main'
SET = os.path.join(ROOT, 'coordination', 'eval', 'adv300', 'adv300.json')
BASE = os.path.join(ROOT, 'out_agent', 'deepseek', 'llm_neg')
NAME_BAD = re.compile(r'学会|会議|大会|賞|シンポジウム|Conference|Symposium|Award|Workshop|'
                      r'Proceedings|講演会|研究会', re.I)


def main():
    data = json.load(io.open(SET, encoding='utf-8'))
    idx = {os.path.basename(os.path.dirname(f)): f
           for f in glob.glob(os.path.join(BASE, '**', 'ner_lite.json'), recursive=True)}
    rows = []
    for e in data['docs']:
        d, stratum = e['doc'], e.get('stratum', 'adversarial')
        fp = idx.get(d)
        if not fp:
            continue
        try:
            j = json.load(io.open(fp, encoding='utf-8-sig'))
        except Exception:
            continue
        for r in j.get('records') or []:
            sl = None
            for loc in (r.get('locations') or [])[:1]:
                for s in (loc.get('segments') or [])[:1]:
                    sl = s.get('slice')
            rows.append({'doc': d, 'stratum': stratum, 'kind': r.get('kind'),
                         'name': r.get('name_model') or '', 'slice': sl})

    out = {'by_kind': {}, 'funding_records': []}
    for stratum in ('adversarial', 'control'):
        for kind in ('funding', 'software', 'dataset', 'datasets'):
            ds = {r['doc'] for r in rows if r['stratum'] == stratum and r['kind'] == kind}
            rs = [r for r in rows if r['stratum'] == stratum and r['kind'] == kind]
            if not rs:
                continue
            key = '%s/%s' % (stratum, kind)
            out['by_kind'][key] = {'docs': len(ds), 'records': len(rs)}
    for r in rows:
        if r['kind'] != 'funding':
            continue
        r['suspect_name'] = bool(NAME_BAD.search(r['name']))
        out['funding_records'].append(r)

    out['funding_docs'] = len({r['doc'] for r in out['funding_records']})
    io.open(os.path.join(ROOT, 'coordination', 'eval', 'adv300', 'adv300_by_kind.json'),
            'w', encoding='utf-8').write(json.dumps(out, ensure_ascii=False, indent=1))
    print(json.dumps({k: v for k, v in out.items() if k != 'funding_records'},
                     ensure_ascii=False, indent=1))
    print('--- funding records (%d) ---' % len(out['funding_records']))
    for r in out['funding_records']:
        print('  %-34s %-48s %s' % (r['doc'][:34], r['name'][:48],
                                    'SUSPECT' if r['suspect_name'] else ''))


if __name__ == '__main__':
    main()
