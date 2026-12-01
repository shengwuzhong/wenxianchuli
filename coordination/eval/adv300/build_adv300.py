# -*- coding: utf-8 -*-
"""构建 300 篇「funding 抽取为空、但正文提到资助」的对抗样本池。

与 negative50 的 42 篇同口径, 但放宽:
  - 只要 funding 为空即可(不要求 software/datasets 也空);
  - 扫描 merged.json(含页脚/致谢), 而非只有 metadata.body;
  - 触发词更宽, 以保证召回候选。
"""
import io
import json
import os
import re
import sys

ROOT = r'D:\处理工具\2\multidoc-ocr-compare-main'
OUT = os.path.join(ROOT, 'out')

TRIG = re.compile(
    r"科研費|科学研究費|学術振興会|JSPS|KAKENHI|Grant[- ]in[- ]Aid|助成|研究助成|"
    r"研究費|補助金|奨学金|基金|国家自然科学基金|NSFC|"
    r"연구비|연구과제|학술진흥|한국연구재단|"
    r"(?:this\s+work\s+was\s+)?supported\s+(?:in\s+part\s+)?by|funded\s+by|"
    r"Ministry\s+of\s+Education|MEXT|National\s+Science\s+Council|"
    r"Grant\s+No|grant\s+number|課題番号|"
    # 放宽层: 泛化的资助/支持词, 用于把对抗样本扩到 300
    r"支援|助成金|交付金|補助|奨励|研究資金|研究支援|資金|"
    r"\bgrant\b|\bfund(?:ing|ed)?\b|\bsupport(?:ed)?\b|\bfellowship\b|"
    r"\bscholarship\b|\bsponsor(?:ed)?\b|资助|基金|经费", re.I)


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    dst = sys.argv[2] if len(sys.argv) > 2 else os.path.join(
        ROOT, 'coordination', 'eval', 'adv300', 'adv300.json')

    pool = []
    for d in sorted(os.listdir(OUT)):
        mf = os.path.join(OUT, d, 'metadata.json')
        if not os.path.isfile(mf):
            continue
        try:
            m = json.load(io.open(mf, encoding='utf-8-sig'))
        except Exception:
            continue
        if m.get('funding'):
            continue                      # 已抽出资助的不算对抗样本
        b = m.get('body')
        b = b.get('value') if isinstance(b, dict) else b
        if len(b or '') < 3000:
            continue
        mj = os.path.join(OUT, d, 'merged.json')
        if not os.path.isfile(mj):
            continue
        try:
            txt = io.open(mj, encoding='utf-8-sig').read()
        except Exception:
            continue
        mm = TRIG.search(txt)
        if not mm:
            continue
        pool.append({'doc': d, 'hit': mm.group(0),
                     'ctx': txt[max(0, mm.start() - 60):mm.end() + 80].replace('\n', ' ')})

    pool.sort(key=lambda r: r['doc'])

    # 对照层: funding 为空、正文 >=3000、但**没有**任何资助触发词。用于对照误报基线。
    control = []
    seen = {r['doc'] for r in pool}
    for d in sorted(os.listdir(OUT)):
        if d in seen:
            continue
        mf = os.path.join(OUT, d, 'metadata.json')
        mj = os.path.join(OUT, d, 'merged.json')
        if not (os.path.isfile(mf) and os.path.isfile(mj)):
            continue
        try:
            m = json.load(io.open(mf, encoding='utf-8-sig'))
            b = m.get('body')
            b = b.get('value') if isinstance(b, dict) else b
            if m.get('funding') or len(b or '') < 3000:
                continue
            txt = io.open(mj, encoding='utf-8-sig').read()
        except Exception:
            continue
        if TRIG.search(txt):
            continue
        control.append({'doc': d, 'hit': None, 'ctx': None})

    need = max(0, n - len(pool))
    step_c = max(1, len(control) // need) if need else 1
    picks_c = control[::step_c][:need] if need else []
    picks = [dict(r, stratum='adversarial') for r in pool[:n]]
    picks += [dict(r, stratum='control') for r in picks_c]
    pool_desc = {'adversarial': len(pool), 'control': len(control)}

    step = max(1, len(pool) // n)
    if not picks:
        picks = pool[::step][:n]

    os.makedirs(os.path.dirname(dst) or '.', exist_ok=True)
    io.open(dst, 'w', encoding='utf-8').write(json.dumps(
        {'purpose': '300 篇对抗样本: funding 为空但正文提到资助(adversarial) + 无资助线索对照(control)',
         'pool': pool_desc, 'picked': len(picks), 'method': '对抗层全取; 对照层固定步长补齐',
         'docs': picks}, ensure_ascii=False, indent=1))
    print(json.dumps({'pool': pool_desc, 'picked': len(picks), 'dst': dst},
                     ensure_ascii=False))


if __name__ == '__main__':
    main()
