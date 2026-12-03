# -*- coding: utf-8 -*-
"""按 AGENTS.md §5.1 定点回刷 affiliations（默认 dry-run，--apply 才写）。

只做「删/截」，见 affil_clean.py。断言：除 affiliations 外无任何字段差异。
备份落 coordination/backups/<任务ID>/{A,B}/<doc>/ + MANIFEST.json + RESTORE.md + AUDIT.jsonl。
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import io
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
sys.path.insert(0, HERE)

from affil_clean import clean  # noqa: E402

OUT = os.path.join(ROOT, 'out')
FIELD = 'affiliations'


def sha256(fp):
    h = hashlib.sha256()
    with open(fp, 'rb') as fh:
        for c in iter(lambda: fh.read(1 << 20), b''):
            h.update(c)
    return h.hexdigest()


def load_meta(doc):
    return json.load(io.open(os.path.join(OUT, doc, 'metadata.json'), encoding='utf-8-sig'))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--task', required=True)
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--limit', type=int, default=0)
    a = ap.parse_args()

    for lock in ('_server.lock', os.path.join('coordination', 'RUN.lock')):
        if os.path.exists(os.path.join(ROOT, lock)):
            print('REFUSE: lock present -> %s' % lock)
            return 2

    docs = [d for d in sorted(os.listdir(OUT))
            if os.path.isfile(os.path.join(OUT, d, 'metadata.json'))]
    if a.limit:
        docs = docs[:a.limit]

    todo, skipped = [], []
    for d in docs:
        try:
            m = load_meta(d)
        except Exception:
            continue
        cur = [x for x in (m.get(FIELD) or []) if isinstance(x, str)]
        if not cur:
            continue
        new = clean(cur)
        if new != cur:
            todo.append({'doc': d, 'value': new})

    print(json.dumps({'scanned': len(docs), 'changed': len(todo), 'apply': a.apply},
                     ensure_ascii=False))
    if not a.apply:
        p = os.path.join(HERE, 'affil_dry_run.json')
        io.open(p, 'w', encoding='utf-8').write(json.dumps(
            {'generated': datetime.datetime.now().isoformat(),
             'scanned': len(docs), 'changed': len(todo), 'docs': todo},
            ensure_ascii=False, indent=1))
        print('dry-run ->', p)
        return 0

    base = os.path.join(ROOT, 'coordination', 'backups', a.task)
    for sub in ('A', 'B'):
        os.makedirs(os.path.join(base, sub), exist_ok=True)
    audit = io.open(os.path.join(base, 'AUDIT.jsonl'), 'a', encoding='utf-8')
    cmd = ' '.join(sys.argv)
    manifest = []
    for item in todo:
        d = item['doc']
        fp = os.path.join(OUT, d, 'metadata.json')
        before = load_meta(d)
        after = json.loads(json.dumps(before))
        after[FIELD] = item['value']
        diffs = [k for k in set(before) | set(after) if k != FIELD and before.get(k) != after.get(k)]
        if diffs:
            skipped.append({'doc': d, 'reason': ','.join(diffs)})
            continue
        a_dir = os.path.join(base, 'A', d)
        os.makedirs(a_dir, exist_ok=True)
        shutil.copy2(fp, os.path.join(a_dir, 'metadata.json'))
        h0 = sha256(fp)
        tmp = fp + '.af.tmp'
        with io.open(tmp, 'w', encoding='utf-8') as fh:
            json.dump(after, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, fp)
        b_dir = os.path.join(base, 'B', d)
        os.makedirs(b_dir, exist_ok=True)
        shutil.copy2(fp, os.path.join(b_dir, 'metadata.json'))
        h1 = sha256(fp)
        manifest.append({'doc': d, 'sha_before': h0, 'sha_after': h1,
                         'affil_before': len(before.get(FIELD) or []),
                         'affil_after': len(item['value'])})
        audit.write(json.dumps({'ts': datetime.datetime.now().isoformat(), 'event': 'backfill',
                                'field': FIELD, 'doc': d, 'cmd': cmd,
                                'sha_before': h0, 'sha_after': h1}, ensure_ascii=False) + '\n')
    audit.close()

    man_fp = os.path.join(base, 'MANIFEST.json')
    prev = []
    if os.path.isfile(man_fp):
        try:
            prev = json.load(io.open(man_fp, encoding='utf-8')).get('docs') or []
        except Exception:
            prev = []
    seen = {x['doc'] for x in manifest}
    prev = [x for x in prev if x.get('doc') not in seen]
    io.open(man_fp, 'w', encoding='utf-8').write(json.dumps(
        {'task': a.task, 'field': FIELD, 'cmd': cmd,
         'generated': datetime.datetime.now().isoformat(),
         'applied': len(prev) + len(manifest), 'docs': prev + manifest},
        ensure_ascii=False, indent=1))

    restore = ['# 回刷恢复（%s / %s）' % (a.task, FIELD), '',
               '```powershell', '$base = "%s"' % base,
               'Get-Content "$base\\MANIFEST.json" -Raw | ConvertFrom-Json | '
               'ForEach-Object { $_.docs } | ForEach-Object {',
               '  Copy-Item "$base\\A\\$($_.doc)\\metadata.json" '
               '"%s\\$($_.doc)\\metadata.json" -Force' % OUT,
               '}', '```', '',
               '**连带影响**：恢复后若再跑 front 阶段，机构会按当前代码重算（覆盖恢复结果）。']
    io.open(os.path.join(base, 'RESTORE.md'), 'w', encoding='utf-8').write('\n'.join(restore) + '\n')

    print(json.dumps({'applied': len(manifest), 'skipped': len(skipped), 'backup': base},
                     ensure_ascii=False))
    if skipped:
        print('SKIPPED:', json.dumps(skipped[:5], ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
