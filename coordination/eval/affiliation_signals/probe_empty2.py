# -*- coding: utf-8 -*-
"""诊断 v2：先按题名定位文章首页，再看该页是否有机构行。"""
import io
import json
import os
import re

ROOT = r'D:\处理工具\2\multidoc-ocr-compare-main'
LEDGER = os.path.join(ROOT, 'coordination', 'eval', 'affiliation_signals', 'affiliation_signals.json')
OUT = os.path.join(ROOT, 'out')
ORG = re.compile(u"大学|大学院|研究科|学部|学科|研究所|研究センター|センター|機構|"
                 u"株式会社|有限会社|会社|病院|財団|法人|学校|高校|専門学校|"
                 u"Univ|University|Institute|College|School|Department|Laborator|Inc\\.|Ltd", re.I)
AFFHINT = re.compile(u"所属|所属機関|著者所属|Affiliation|Corresponding|連絡先|E-mail", re.I)


def pages(doc):
    d = os.path.join(OUT, doc, 'unified')
    if not os.path.isdir(d):
        return []
    out = []
    for f in sorted(os.listdir(d)):
        m = re.match(r'page_(\d+)\.json$', f)
        if not m:
            continue
        try:
            j = json.load(io.open(os.path.join(d, f), encoding='utf-8'))
        except Exception:
            continue
        blocks = [(u.get('type'), (u.get('main_text') or '').strip(), u.get('box'))
                  for u in (j.get('unified') or []) if (u.get('main_text') or '').strip()]
        out.append((int(m.group(1)), blocks))
    return out


def main():
    led = json.load(io.open(LEDGER, encoding='utf-8'))
    docs = [d for d, v in led['docs'].items()
            if any(s['kind'] == 'empty_with_authors' for s in v['signals'])]
    stats = {'total': len(docs), 'title_page_found': 0, 'org_on_title_page': 0,
             'affhint': 0, 'samples': [], 'none': []}
    for d in docs:
        try:
            meta = json.load(io.open(os.path.join(OUT, d, 'metadata.json'), encoding='utf-8-sig'))
        except Exception:
            continue
        t = meta.get('title')
        t = (t.get('value') if isinstance(t, dict) else t) or ''
        key = re.sub(r'\s+', '', t)[:16]
        pg = pages(d)
        hit_page = None
        if key:
            for num, blocks in pg:
                if any(key in re.sub(r'\s+', '', b[1]) for b in blocks):
                    hit_page = (num, blocks)
                    break
        if not hit_page:
            stats['none'].append(d)
            continue
        stats['title_page_found'] += 1
        num, blocks = hit_page
        cands = [b for b in blocks if ORG.search(b[1]) and len(b[1]) <= 200]
        if cands:
            stats['org_on_title_page'] += 1
            if len(stats['samples']) < 15:
                stats['samples'].append({'doc': d, 'page': num,
                                         'cands': [c[1][:80] for c in cands[:2]]})
        if any(AFFHINT.search(b[1]) for b in blocks):
            stats['affhint'] += 1
    print(json.dumps({k: v for k, v in stats.items() if k != 'samples'}, ensure_ascii=False))
    for s in stats['samples'][:10]:
        print('  %-40s p%s %s' % (s['doc'][:40], s['page'], s['cands'][0][:64]))
    json.dump(stats, io.open(os.path.join(ROOT, 'coordination', 'eval', 'affiliation_signals',
                                          'empty_probe_v2.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)


if __name__ == '__main__':
    main()
