# -*- coding: utf-8 -*-
"""隔离跑 ner_lite（LLM 提名），产物落 out_agent，不碰 out_llm_trial。

用法: python run_llm_ner.py <doc>...
前提: 环境变量 KCI_ZJLAB_KEY 或 KCI_LLM_KEY 已设置（不落盘）。
"""
import io
import json
import os
import sys
import time

ROOT = r'D:\处理工具\2\multidoc-ocr-compare-main'
sys.path.insert(0, ROOT)

import ner_lite  # noqa: E402

REAL_OUT = os.path.join(ROOT, 'out')
ISO_NER = os.path.join(ROOT, 'out_agent', 'deepseek', 'llm_neg', 'ner_lite')


def main(argv):
    if not (os.environ.get('KCI_ZJLAB_KEY') or os.environ.get('KCI_LLM_KEY')):
        print('ERROR: no LLM key in environment', file=sys.stderr)
        return 2
    cfg = json.load(io.open(os.path.join(ROOT, 'channels.json'), encoding='utf-8')).get('llm') or {}
    model = ner_lite.make_model(cfg)
    print('model =', type(model).__name__, 'label =', getattr(model, 'label', '?'))

    docs = argv or []
    if not docs:
        print('usage: run_llm_ner.py <doc>...', file=sys.stderr)
        return 1

    for doc in docs:
        t0 = time.time()
        try:
            product, audit = ner_lite.run_doc(
                doc, model, out_root=REAL_OUT, echo=lambda s: None,
                include_ref=(os.environ.get('KCI_NER_INREF') == '1'))
        except Exception as exc:
            print('%s EXC %s: %s' % (doc, type(exc).__name__, exc))
            continue
        ner_lite.write_outputs(doc, product, audit, dst=ISO_NER)
        recs = product.get('records') or []
        kinds = {}
        for r in recs:
            kinds[r.get('kind')] = kinds.get(r.get('kind'), 0) + 1
        print('%s  %.1fs  counts=%s  records=%d  kinds=%s' % (
            doc, time.time() - t0, json.dumps(audit['counts'], ensure_ascii=False),
            len(recs), json.dumps(kinds, ensure_ascii=False)))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
