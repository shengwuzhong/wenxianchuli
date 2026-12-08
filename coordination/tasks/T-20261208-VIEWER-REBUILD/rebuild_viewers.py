# -*- coding: utf-8 -*-
"""T-20261208-VIEWER-REBUILD —— 重建过期的 1:3 对照查看器。

背景（2026-12-08）：`viewer_compare.html` 只在 viewer 阶段重建，而它吃构建当时的
metadata。字段级回刷（journal 100 篇、机构清洗 427 篇）与多次 metadata 重写都不会
触发 viewer 重建 —— 实测 1883/2143 篇的 html 比 metadata 旧，页面上看不到新字段。

本脚本只做一件事：对「html 早于 metadata」的文档重跑 viewer 阶段；不碰 OCR、
不改 metadata、不重建 index。

用法：
    python rebuild_viewers.py                 # dry-run，只列清单
    python rebuild_viewers.py --apply         # 执行
    python rebuild_viewers.py --apply --limit 20
    python rebuild_viewers.py --include-missing   # 连「有 merged 但没有 html」一起建
"""
from __future__ import annotations

import argparse
import datetime
import io
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
sys.path.insert(0, ROOT)

OUT = os.path.join(ROOT, 'out')
STALE_SEC = 60


def stale_docs(out_root=None, include_missing=False):
    out_root = out_root or OUT
    rows = []
    for doc in sorted(os.listdir(out_root)):
        dd = os.path.join(out_root, doc)
        mp = os.path.join(dd, 'metadata.json')
        hp = os.path.join(dd, 'viewer_compare.html')
        if not os.path.isfile(mp):
            continue
        if not os.path.isdir(os.path.join(dd, 'merged')):
            continue
        if not os.path.isfile(hp):
            if include_missing:
                rows.append((doc, 'missing', 0))
            continue
        delta = os.path.getmtime(mp) - os.path.getmtime(hp)
        if delta > STALE_SEC:
            rows.append((doc, 'stale', int(delta)))
    rows.sort(key=lambda x: -x[2])
    return rows


def locks():
    found = []
    for p in (os.path.join(ROOT, '_server.lock'),
              os.path.join(ROOT, 'coordination', 'RUN.lock'),
              os.path.join(ROOT, 'coordination', 'WRITER.lock')):
        if os.path.exists(p):
            found.append(os.path.relpath(p, ROOT))
    return found


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--include-missing', action='store_true')
    ap.add_argument('--report', default=os.path.join(HERE, 'viewer_rebuild_report.json'))
    ap.add_argument('--allow-locked', action='store_true')
    a = ap.parse_args()

    rows = stale_docs(include_missing=a.include_missing)
    if a.limit:
        rows = rows[:a.limit]
    print(json.dumps({'stale': len(rows),
                      'oldest': [{'doc': d, 'state': s, 'delta_s': x} for d, s, x in rows[:5]]},
                     ensure_ascii=False))
    if not a.apply:
        return 0

    locked = locks()
    if locked and not a.allow_locked:
        print(json.dumps({'refused': 'lock-present', 'locks': locked}, ensure_ascii=False))
        return 3

    import stages
    t0 = time.time()
    ok, failed = [], []
    for i, (doc, state, _delta) in enumerate(rows, 1):
        try:
            res = stages.run(doc, ['viewer'], out_root=OUT, log=lambda s: None)
            r = (res.get('results') or {}).get('viewer') or {}
            if r.get('ok'):
                ok.append(doc)
            else:
                failed.append({'doc': doc, 'reason': r.get('msg') or res.get('error') or 'unknown'})
        except Exception as exc:
            failed.append({'doc': doc, 'reason': '%s: %s' % (type(exc).__name__, str(exc)[:120])})
        if i % 50 == 0:
            print('... %d/%d ok=%d failed=%d %.0fs' % (
                i, len(rows), len(ok), len(failed), time.time() - t0), flush=True)

    report = {'generated': datetime.datetime.now().isoformat(timespec='seconds'),
              'total': len(rows), 'ok': len(ok), 'failed': len(failed),
              'elapsed_s': round(time.time() - t0, 1),
              'failures': failed[:100]}
    io.open(a.report, 'w', encoding='utf-8').write(json.dumps(report, ensure_ascii=False, indent=1))
    print(json.dumps({k: report[k] for k in ('total', 'ok', 'failed', 'elapsed_s')}, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
