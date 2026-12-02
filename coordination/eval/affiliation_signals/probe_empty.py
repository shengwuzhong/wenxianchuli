# -*- coding: utf-8 -*-
"""诊断：empty_with_authors 的 200 篇里，首页/脚注里是否存在可用的机构行。

只读分析，不写 out/。
"""
import glob
import io
import json
import os
import re

ROOT = r'D:\处理工具\2\multidoc-ocr-compare-main'
LEDGER = os.path.join(ROOT, 'coordination', 'eval', 'affiliation_signals', 'affiliation_signals.json')
OUT = os.path.join(ROOT, 'out')

ORG = re.compile(u"大学|大学院|研究科|学部|学科|研究所|研究センター|センター|機構|"
                 u"株式会社|有限会社|会社|病院|財団|法人|学校|高校|短大|専門学校|"
                 u"Univ|University|Institute|College|School|Department|Laborator|Inc\\.|Ltd", re.I)
NOISE = re.compile(u"論文|受付|受理|掲載|発行|印刷|所蔵|編集|巻|号|目次|抄録|学会誌|"
                   u"研究会|大会|講演|要旨集|ISBN|ISSN|DOI|http", re.I)


def blocks_of(doc, page):
    fp = os.path.join(OUT, doc, 'unified', 'page_%d.json' % page)
    if not os.path.isfile(fp):
        return []
    try:
        j = json.load(io.open(fp, encoding='utf-8'))
    except Exception:
        return []
    out = []
    for u in (j.get('unified') or []):
        t = (u.get('main_text') or '').strip()
        if t:
            out.append({'type': u.get('type'), 'text': t, 'box': u.get('box'), 'uid': u.get('uid')})
    return out


def main():
    led = json.load(io.open(LEDGER, encoding='utf-8'))
    docs = [d for d, v in led['docs'].items()
            if any(s['kind'] == 'empty_with_authors' for s in v['signals'])]
    print('empty_with_authors =', len(docs))
    hit, miss = [], []
    for d in docs:
        found = []
        for page in (1, 2):
            for b in blocks_of(d, page):
                t = b['text']
                if ORG.search(t) and not NOISE.search(t) and 6 <= len(t) <= 200:
                    # 排除明显标题行（含大量空格/居中短句）
                    found.append((page, b['type'], t[:90]))
        if found:
            hit.append((d, found[:2]))
        else:
            miss.append(d)
    print('首页/次页找到机构候选行 =', len(hit), '/', len(docs))
    print('没找到 =', len(miss))
    for d, f in hit[:10]:
        print('  %-42s %s' % (d[:42], f[0][2][:70]))
    json.dump({'hit': len(hit), 'miss': len(miss),
               'samples': [{'doc': d, 'cand': f} for d, f in hit[:30]],
               'miss_docs': miss[:40]},
              io.open(os.path.join(ROOT, 'coordination', 'eval', 'affiliation_signals',
                                   'empty_recovery_probe.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)


if __name__ == '__main__':
    main()
