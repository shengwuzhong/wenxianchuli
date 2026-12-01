# -*- coding: utf-8 -*-
"""v1/v2 对比（名称归一化后）+ v2 误报体检。"""
import glob
import io
import json
import os
import re
import unicodedata

ROOT = r'D:\处理工具\2\multidoc-ocr-compare-main'
SET = os.path.join(ROOT, 'coordination', 'eval', 'adv300', 'adv300.json')
V1 = os.path.join(ROOT, 'out_agent', 'deepseek', 'llm_neg', 'ner_lite')
V2 = os.path.join(ROOT, 'out_agent', 'deepseek', 'llm_neg_v2', 'ner_lite')
NAME_BAD = re.compile(r'学会|会議|大会|賞|シンポジウム|Conference|Symposium|Award|Workshop|'
                      r'Proceedings|講演会|研究会', re.I)
_P = re.compile(r"[\s\u3000,，.。;；:：・·\-—–~〜!！?？\"'“”‘’()（）\[\]【】〈〉《》「」『』/／|]+")


def fold(s):
    return _P.sub('', unicodedata.normalize('NFKC', s or '')).casefold()


def idx(base):
    return {os.path.basename(os.path.dirname(f)): f
            for f in glob.glob(os.path.join(base, '**', 'ner_lite.json'), recursive=True)}


def recs(fp):
    try:
        j = json.load(io.open(fp, encoding='utf-8-sig'))
    except Exception:
        return []
    out = []
    for r in j.get('records') or []:
        sl = None
        for loc in (r.get('locations') or [])[:1]:
            for s in (loc.get('segments') or [])[:1]:
                sl = s.get('slice')
        out.append({'kind': r.get('kind'), 'name': r.get('name_model') or '', 'slice': sl})
    return out


def main():
    data = json.load(io.open(SET, encoding='utf-8'))
    i1, i2 = idx(V1), idx(V2)
    real_gain, real_loss, name_only = [], [], 0
    v2_by_kind, v2_funding, v2_suspect = {}, [], []
    for e in data['docs']:
        d, stratum = e['doc'], e.get('stratum')
        a = recs(i1[d]) if d in i1 else []
        b = recs(i2[d]) if d in i2 else []
        fa = {fold(r['name']) for r in a if r['kind'] == 'funding'}
        fb = {fold(r['name']) for r in b if r['kind'] == 'funding'}
        gained, lost = fb - fa, fa - fb
        if gained or lost:
            if not gained and not lost:
                name_only += 1
            else:
                # 名称相似度足够高视为改名而非增删
                same = any(g in l or l in g for g in gained for l in lost)
                if same:
                    name_only += 1
                else:
                    if gained:
                        real_gain.append({'doc': d, 'added': sorted(gained)})
                    if lost:
                        real_loss.append({'doc': d, 'removed': sorted(lost)})
        for r in b:
            v2_by_kind.setdefault(r['kind'], 0)
            v2_by_kind[r['kind']] += 1
        for r in b:
            if r['kind'] == 'funding':
                v2_funding.append({'doc': d, 'stratum': stratum, 'name': r['name'],
                                   'slice': r['slice']})
                if NAME_BAD.search(r['name']):
                    v2_suspect.append({'doc': d, 'name': r['name'], 'slice': r['slice']})
    out = {
        'v2_records_by_kind': v2_by_kind,
        'funding_docs': len({x['doc'] for x in v2_funding}),
        'name_only_changes': name_only,
        'real_funding_gained_docs': len(real_gain),
        'real_funding_lost_docs': len(real_loss),
        'real_gained': real_gain[:15],
        'real_lost': real_loss[:15],
        'suspect_named_funding': v2_suspect,
        'case_00515': [x for x in v2_funding if x['doc'].startswith('00515')],
    }
    io.open(os.path.join(ROOT, 'coordination', 'eval', 'adv300', 'v2_summary.json'),
            'w', encoding='utf-8').write(json.dumps(out, ensure_ascii=False, indent=1))
    print(json.dumps({k: v for k, v in out.items()
                      if k not in ('real_gained', 'real_lost')}, ensure_ascii=False, indent=1))
    print('--- 真实新增（前 10）---')
    for x in real_gain[:10]:
        print('  ', x['doc'], x['added'])
    print('--- 真实丢失（前 10）---')
    for x in real_loss[:10]:
        print('  ', x['doc'], x['removed'])


if __name__ == '__main__':
    main()
