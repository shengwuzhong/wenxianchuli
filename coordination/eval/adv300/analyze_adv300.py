# -*- coding: utf-8 -*-
"""分析 300 篇对抗样本的 LLM 产出，并自动标记高危误报。

判定不了"是不是论文的资助"，但能自动标出三类高危信号：
  1. 记录切片落在 Page-header / Page-footer / Page-number 块里；
  2. 名称形如会议/奖项（学会, 会議, 賞, Conference, Symposium, Award, Workshop）；
  3. 切片过短（< 4 字符）或纯数字。
其余记录列为"需人工确认"。
"""
import glob
import io
import json
import os
import re

ROOT = r'D:\处理工具\2\multidoc-ocr-compare-main'
SET = os.path.join(ROOT, 'coordination', 'eval', 'adv300', 'adv300.json')
BASE = os.path.join(ROOT, 'out_agent', 'deepseek', 'llm_neg')
OUT = os.path.join(ROOT, 'coordination', 'eval', 'adv300', 'adv300_results.json')

NAME_BAD = re.compile(r'学会|会議|大会|賞|シンポジウム|Conference|Symposium|Award|Workshop|'
                      r'Proceedings|講演会|研究会', re.I)
HEADER_CATS = {'Page-header', 'Page-footer', 'Page-number'}


def block_cat(doc, slice_text):
    """在 merged.json 里找包含该切片的块，返回 cat。

    merged.json 结构: page_data[i]["channels"][<channel>] = [block...]，block 含 cat/text。
    """
    fp = os.path.join(ROOT, 'out', doc, 'merged.json')
    if not os.path.isfile(fp):
        return None
    try:
        j = json.load(io.open(fp, encoding='utf-8-sig'))
    except Exception:
        return None
    for page in j.get('page_data') or []:
        for blocks in (page.get('channels') or {}).values():
            if not isinstance(blocks, list):
                continue
            for b in blocks:
                if isinstance(b, dict) and slice_text and slice_text in (b.get('text') or ''):
                    return b.get('cat')
    # 兼容其它结构
    for b in j.get('blocks') or []:
        if slice_text and slice_text in (b.get('text') or ''):
            return b.get('cat')
    return None


def main():
    data = json.load(io.open(SET, encoding='utf-8'))
    docs = data['docs']
    idx = {os.path.basename(os.path.dirname(f)): f
           for f in glob.glob(os.path.join(BASE, '**', 'ner_lite.json'), recursive=True)}

    rows, by_stratum = [], {}
    for entry in docs:
        d, stratum = entry['doc'], entry.get('stratum', 'adversarial')
        st = by_stratum.setdefault(stratum, {'docs': 0, 'docs_with_records': 0,
                                             'records': 0, 'suspects': 0})
        st['docs'] += 1
        fp = idx.get(d)
        if not fp:
            continue
        try:
            j = json.load(io.open(fp, encoding='utf-8-sig'))
        except Exception:
            continue
        recs = j.get('records') or []
        if not recs:
            continue
        st['docs_with_records'] += 1
        for r in recs:
            st['records'] += 1
            sl = None
            for loc in (r.get('locations') or [])[:1]:
                for s in (loc.get('segments') or [])[:1]:
                    sl = s.get('slice')
            name = r.get('name_model') or ''
            cat = block_cat(d, sl) if sl else None
            flags = []
            if cat in HEADER_CATS:
                flags.append('header_block')
            if NAME_BAD.search(name):
                flags.append('conference_or_award')
            if not sl or len(sl) < 4 or re.fullmatch(r'[\d\W_]+', sl or ''):
                flags.append('short_or_numeric')
            if flags:
                st['suspects'] += 1
            rows.append({'doc': d, 'stratum': stratum, 'kind': r.get('kind'),
                         'name': name, 'slice': sl, 'block_cat': cat, 'flags': flags})

    summary = {k: dict(v, fp_rate='%d/%d = %.1f%%' % (
        v['docs_with_records'], v['docs'], 100.0 * v['docs_with_records'] / max(1, v['docs'])))
        for k, v in by_stratum.items()}
    payload = {'summary': summary, 'records': rows}
    io.open(OUT, 'w', encoding='utf-8').write(json.dumps(payload, ensure_ascii=False, indent=1))

    print(json.dumps(summary, ensure_ascii=False, indent=1))
    flagged = [r for r in rows if r['flags']]
    print('records=%d  flagged=%d' % (len(rows), len(flagged)))
    for r in flagged[:20]:
        print('  [%s] %-28s %-52s %s' % (','.join(r['flags']), r['doc'][:28],
                                         (r['name'] or '')[:52], r['block_cat']))


if __name__ == '__main__':
    main()
