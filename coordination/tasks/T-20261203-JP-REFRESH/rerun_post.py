# -*- coding: utf-8 -*-
"""只重跑后处理链（不重抽 OCR）：normalize（全库/按清单）+ 指定篇 cspan。

用法:
    python rerun_post.py --stage normalize --gold-only
    python rerun_post.py --stage normalize --all
    python rerun_post.py --stage cspan --docs a,b,c
"""
import argparse
import io
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)
import stages                                    # noqa: E402

ZONES = {'A': os.path.join(ROOT, 'out'), 'B': os.path.join(ROOT, 'zones', 'zone_b', 'out')}


def docs_all():
    out = []
    for z, base in ZONES.items():
        if not os.path.isdir(base):
            continue
        for d in sorted(os.listdir(base)):
            if os.path.isfile(os.path.join(base, d, 'metadata.json')):
                out.append((z, d))
    return out


def docs_gold():
    fp = os.path.join(ROOT, 'coordination', 'eval', 'eval16_gold.json')
    g = json.load(io.open(fp, encoding='utf-8'))
    return [(d.get('zone') or 'A', d['doc']) for d in g.get('docs') or []]


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--stage', default='normalize')
    ap.add_argument('--gold-only', action='store_true')
    ap.add_argument('--all', action='store_true')
    ap.add_argument('--docs', default='')
    a = ap.parse_args(argv)

    if a.docs:
        want = [x.strip() for x in a.docs.split(',') if x.strip()]
        pairs = [(('A' if os.path.isdir(os.path.join(ZONES['A'], d)) else 'B'), d) for d in want]
    elif a.gold_only:
        pairs = docs_gold()
    else:
        pairs = docs_all()

    t0 = time.time()
    ok = bad = 0
    fails = []
    for i, (z, d) in enumerate(pairs, 1):
        base = ZONES[z]
        try:
            r = stages.run(d, [a.stage], out_root=base, log=lambda s: None)
            if r.get('ok'):
                ok += 1
            else:
                bad += 1
                fails.append((d, r.get('error') or 'not ok'))
        except Exception as e:
            bad += 1
            fails.append((d, '%s: %s' % (type(e).__name__, e)))
        if i % 50 == 0:
            el = time.time() - t0
            print('[%d/%d] ok=%d bad=%d  %.0fs  预计剩余 %.0fs' % (
                i, len(pairs), ok, bad, el, el / i * (len(pairs) - i)), flush=True)
    print('[done] stage=%s 共 %d  ok=%d bad=%d  墙钟 %.0fs' % (a.stage, len(pairs), ok, bad, time.time() - t0))
    for d, e in fails[:20]:
        print('   FAIL', d, e)
    return 0 if not bad else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
