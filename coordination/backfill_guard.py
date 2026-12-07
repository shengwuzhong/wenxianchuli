# -*- coding: utf-8 -*-
"""字段回刷护栏（coordination/backfill_guard.py）。

背景：2026-12-07 查「刊名为空」时发现，多个字段回刷任务各自读入一份旧 metadata 快照，
改完自己那个字段就**整份写回**；基底里没有的字段会被一起写成 null。结果同一篇的
journal 在 12-02 的备份里反复横跳（有值 → None → 有值 → None），12-03 刷新抽对的刊名
在 12-04 又被清掉。

本模块提供三样东西：

1. `apply_field(doc, field, value, task)` —— 唯一推荐的写入口：
   读当前文件 → 只改目标字段 → **断言其余字段零差异**（有差异就抛 `FieldLeakError`，
   整篇放弃）→ A/B 备份 + 审计 + MANIFEST 合并 + RESTORE。
2. 批量：`apply_many(items, field, task)`，items = [{"doc":…, "value":…}]。
3. `loss_audit()` —— 扫 `coordination/backups/*/{A,B}`，找出「A 有值、B 变空」的字段，
   按任务统计，用来定位历史上谁清掉了字段。

CLI：
    python coordination/backfill_guard.py apply --doc X --field journal --value "…" --task T-…
    python coordination/backfill_guard.py apply --from-json batch.json --field journal --task T-… [--apply]
    python coordination/backfill_guard.py verify --task T-…
    python coordination/backfill_guard.py loss-audit [--out-json report.json]

默认 dry-run，`--apply` 才写；与 AGENTS.md §5.1 一致。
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
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, 'out')
BACKUPS = os.path.join(ROOT, 'coordination', 'backups')


class FieldLeakError(RuntimeError):
    """目标字段之外的字段发生了变化 —— 整篇放弃，不写盘。"""


def _read_json(fp):
    return json.load(io.open(fp, encoding='utf-8-sig'))


def _sha256(fp):
    h = hashlib.sha256()
    with open(fp, 'rb') as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def _atomic_write(fp, obj):
    tmp = fp + '.guard.tmp'
    with io.open(tmp, 'w', encoding='utf-8') as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, fp)


def diff_fields(before, after):
    """返回发生变化的顶层字段（排序）。"""
    return sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))


def assert_only_field(before, after, field):
    """断言只有 field 变化；否则抛 FieldLeakError。"""
    leaks = [k for k in diff_fields(before, after) if k != field]
    if leaks:
        raise FieldLeakError('检测到目标字段之外的改动: %s' % ', '.join(leaks))
    return True


def locks_present(out_root=None):
    found = []
    for p in (os.path.join(ROOT, '_server.lock'),
              os.path.join(ROOT, 'coordination', 'RUN.lock'),
              os.path.join(ROOT, 'coordination', 'WRITER.lock'),
              os.path.join(out_root or OUT, '_guard.lock')):
        if os.path.exists(p):
            found.append(os.path.relpath(p, ROOT))
    return found


def apply_field(doc, field, value, task, out_root=None, apply=False,
                backup_root=None, note=None):
    """只写一个字段。返回 {doc, status, ...}；apply=False 时只做检查。

    status: unchanged | would-apply | applied | refused(FieldLeakError) | missing
    """
    out_root = out_root or OUT
    fp = os.path.join(out_root, doc, 'metadata.json')
    if not os.path.isfile(fp):
        return {'doc': doc, 'status': 'missing'}
    before = _read_json(fp)
    if before.get(field) == value:
        return {'doc': doc, 'status': 'unchanged'}
    after = json.loads(json.dumps(before))
    after[field] = value
    try:
        assert_only_field(before, after, field)
    except FieldLeakError as exc:
        return {'doc': doc, 'status': 'refused', 'reason': str(exc)}

    if not apply:
        return {'doc': doc, 'status': 'would-apply', 'old': before.get(field), 'new': value}

    base = backup_root or os.path.join(BACKUPS, task)
    for sub in ('A', 'B'):
        os.makedirs(os.path.join(base, sub, doc), exist_ok=True)
    shutil.copy2(fp, os.path.join(base, 'A', doc, 'metadata.json'))
    h0 = _sha256(fp)
    _atomic_write(fp, after)
    shutil.copy2(fp, os.path.join(base, 'B', doc, 'metadata.json'))
    h1 = _sha256(fp)

    ts = datetime.datetime.now().isoformat(timespec='seconds')
    with io.open(os.path.join(base, 'AUDIT.jsonl'), 'a', encoding='utf-8') as fh:
        fh.write(json.dumps({'ts': ts, 'event': 'apply', 'task': task, 'field': field,
                             'doc': doc, 'sha_before': h0, 'sha_after': h1,
                             'note': note or ''}, ensure_ascii=False) + '\n')

    man_fp = os.path.join(base, 'MANIFEST.json')
    prev = []
    if os.path.isfile(man_fp):
        try:
            prev = _read_json(man_fp).get('docs') or []
        except Exception:
            prev = []
    prev = [x for x in prev if x.get('doc') != doc]
    prev.append({'doc': doc, 'field': field, 'sha_before': h0, 'sha_after': h1})
    io.open(man_fp, 'w', encoding='utf-8').write(json.dumps(
        {'task': task, 'generated': ts, 'applied': len(prev), 'docs': prev},
        ensure_ascii=False, indent=1))
    restore = os.path.join(base, 'RESTORE.md')
    if not os.path.isfile(restore):
        io.open(restore, 'w', encoding='utf-8').write(
            '# 恢复（%s）\n\n```powershell\n$base = "%s"\n'
            'Get-Content "$base\\MANIFEST.json" -Raw | ConvertFrom-Json | ForEach-Object { $_.docs } '
            '| ForEach-Object {\n  Copy-Item "$base\\A\\$($_.doc)\\metadata.json" '
            '"%s\\$($_.doc)\\metadata.json" -Force\n}\n```\n\n'
            '**连带影响**：恢复后若重跑对应阶段，该字段会按当前规则重算。\n' % (task, base, out_root))
    return {'doc': doc, 'status': 'applied', 'sha_before': h0, 'sha_after': h1}


def apply_many(items, field, task, out_root=None, apply=False, backup_root=None):
    results = [apply_field(it['doc'], field, it.get('value'), task,
                           out_root=out_root, apply=apply,
                           backup_root=backup_root, note=it.get('note'))
               for it in items]
    summary = {}
    for r in results:
        summary[r['status']] = summary.get(r['status'], 0) + 1
    return {'field': field, 'total': len(results), 'summary': summary, 'results': results}


def loss_audit(backups_root=None, out_root=None, include_out=False):
    """扫 backups/*/{A,B}，统计「A 有值、B 变空」的字段丢失。

    默认只比 A/B 成对的快照（同一次任务写前/写后），没有 B 的任务跳过——
    否则会用「A vs 当前 out」把后来别的任务的变化误算到它头上（include_out=True 可开）。
    """
    backups_root = backups_root or BACKUPS
    out_root = out_root or OUT
    by_task = {}
    details = []
    no_b = 0
    if not os.path.isdir(backups_root):
        return {'tasks': 0, 'losses': 0, 'no_b_tasks': 0, 'by_task': {}, 'details': []}
    for task in sorted(os.listdir(backups_root)):
        tdir = os.path.join(backups_root, task)
        if not os.path.isdir(tdir):
            continue
        a_dir = os.path.join(tdir, 'A')
        if not os.path.isdir(a_dir):
            continue
        paired = 0
        for doc in sorted(os.listdir(a_dir)):
            afp = os.path.join(a_dir, doc, 'metadata.json')
            bfp = os.path.join(tdir, 'B', doc, 'metadata.json')
            if not os.path.isfile(bfp):
                if not include_out:
                    continue
                bfp = os.path.join(out_root, doc, 'metadata.json')
            if not (os.path.isfile(afp) and os.path.isfile(bfp)):
                continue
            paired += 1
            try:
                a, b = _read_json(afp), _read_json(bfp)
            except Exception:
                continue
            for k in set(a) | set(b):
                va, vb = a.get(k), b.get(k)
                if va in (None, '', [], {}) or vb not in (None, '', [], {}):
                    continue
                by_task.setdefault(task, {})
                by_task[task][k] = by_task[task].get(k, 0) + 1
                if len(details) < 200:
                    details.append({'task': task, 'doc': doc, 'field': k,
                                    'before': str(va)[:80], 'after': vb})
        if not paired:
            no_b += 1
    return {'tasks': len(by_task),
            'losses': sum(sum(v.values()) for v in by_task.values()),
            'no_b_tasks': no_b, 'by_task': by_task, 'details': details}


def timeline_audit(backups_root=None, out_root=None, max_docs=None):
    """按时间线找字段丢失：同一篇的多个任务快照排序，找「有值 → 空」的转场。

    比 loss_audit 更适合历史数据——不要求 A/B 成对，只要同一篇在不同任务里留下过快照。
    返回 {losses, by_transition: {"A->B": {field: n}}, details}。
    """
    backups_root = backups_root or BACKUPS
    out_root = out_root or OUT
    snaps = {}
    if os.path.isdir(backups_root):
        for task in sorted(os.listdir(backups_root)):
            tdir = os.path.join(backups_root, task)
            if not os.path.isdir(tdir):
                continue
            for sub in ('A', 'B'):
                sdir = os.path.join(tdir, sub)
                if not os.path.isdir(sdir):
                    continue
                for doc in os.listdir(sdir):
                    fp = os.path.join(sdir, doc, 'metadata.json')
                    if not os.path.isfile(fp):
                        continue
                    try:
                        snaps.setdefault(doc, []).append(
                            (os.path.getmtime(fp), '%s/%s' % (task, sub), _read_json(fp)))
                    except Exception:
                        continue
    # 当前状态也算一个快照（放最后，便于看「现在还是空的」）
    if os.path.isdir(out_root):
        for doc in os.listdir(out_root):
            fp = os.path.join(out_root, doc, 'metadata.json')
            if not os.path.isfile(fp):
                continue
            try:
                snaps.setdefault(doc, []).append(
                    (os.path.getmtime(fp) + 1e6, 'current', _read_json(fp)))
            except Exception:
                continue
    by_transition = {}
    details = []
    for doc, lst in snaps.items():
        lst.sort(key=lambda x: x[0])
        for (t0, n0, m0), (t1, n1, m1) in zip(lst, lst[1:]):
            for k in set(m0) | set(m1):
                v0, v1 = m0.get(k), m1.get(k)
                if v0 in (None, '', [], {}) or v1 not in (None, '', [], {}):
                    continue
                key = '%s -> %s' % (n0, n1)
                by_transition.setdefault(key, {})
                by_transition[key][k] = by_transition[key].get(k, 0) + 1
                if len(details) < 300:
                    details.append({'doc': doc, 'field': k, 'from': n0, 'to': n1,
                                    'before': str(v0)[:60]})
    return {'docs': len(snaps),
            'losses': sum(sum(v.values()) for v in by_transition.values()),
            'by_transition': by_transition, 'details': details}


def verify_manifest(task, backup_root=None):
    base = backup_root or os.path.join(BACKUPS, task)
    man_fp = os.path.join(base, 'MANIFEST.json')
    if not os.path.isfile(man_fp):
        return {'ok': False, 'reason': 'MANIFEST 不存在'}
    man = _read_json(man_fp)
    bad = []
    for x in man.get('docs') or []:
        b = os.path.join(base, 'B', x['doc'], 'metadata.json')
        if x.get('sha_after') and os.path.isfile(b) and _sha256(b) != x['sha_after']:
            bad.append(x['doc'])
    return {'ok': not bad, 'checked': len(man.get('docs') or []), 'mismatch': bad}


def _main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)

    a = sub.add_parser('apply')
    a.add_argument('--doc')
    a.add_argument('--field', required=True)
    a.add_argument('--value')
    a.add_argument('--value-json')
    a.add_argument('--from-json')
    a.add_argument('--task', required=True)
    a.add_argument('--apply', action='store_true')
    a.add_argument('--allow-locked', action='store_true')
    a.add_argument('--out', default=None)

    v = sub.add_parser('verify')
    v.add_argument('--task', required=True)

    l = sub.add_parser('loss-audit')
    l.add_argument('--out-json', default=None)
    l.add_argument('--include-out', action='store_true',
                   help='没有 B 快照时退回与当前 out 比较（会把后来任务的变化算进来）')

    tl = sub.add_parser('timeline-audit')
    tl.add_argument('--out-json', default=None)

    n = ap.parse_args(argv)

    if n.cmd == 'verify':
        print(json.dumps(verify_manifest(n.task), ensure_ascii=False))
        return 0
    if n.cmd == 'loss-audit':
        rep = loss_audit(include_out=n.include_out)
        print(json.dumps({k: rep[k] for k in ('tasks', 'losses', 'no_b_tasks')}, ensure_ascii=False))
        for t, fs in sorted(rep['by_task'].items()):
            print('  %-40s %s' % (t, ', '.join('%s:%d' % (k, v) for k, v in sorted(fs.items()))))
        if n.out_json:
            io.open(n.out_json, 'w', encoding='utf-8').write(
                json.dumps(rep, ensure_ascii=False, indent=1))
        return 0

    if n.cmd == 'timeline-audit':
        rep = timeline_audit()
        print(json.dumps({'docs': rep['docs'], 'losses': rep['losses']}, ensure_ascii=False))
        for k, fs in sorted(rep['by_transition'].items(),
                            key=lambda x: -sum(x[1].values()))[:12]:
            print('  %-58s %s' % (k, ', '.join('%s:%d' % (f, c) for f, c in
                                               sorted(fs.items(), key=lambda y: -y[1])[:6])))
        if n.out_json:
            io.open(n.out_json, 'w', encoding='utf-8').write(
                json.dumps(rep, ensure_ascii=False, indent=1))
        return 0

    if n.from_json:
        items = _read_json(n.from_json).get('docs') or _read_json(n.from_json) or []
        res = apply_many(items, n.field, n.task, out_root=n.out, apply=n.apply)
        print(json.dumps({'field': n.field, 'total': res['total'],
                          'summary': res['summary']}, ensure_ascii=False))
        bad = [r for r in res['results'] if r['status'] == 'refused']
        for r in bad[:5]:
            print('  REFUSED %s: %s' % (r['doc'], r.get('reason')))
        return 0

    if not (n.doc and (n.value is not None or n.value_json is not None)):
        ap.error('apply 需要 --doc 与 --value/--value-json（或 --from-json）')
    if not n.allow_locked:
        locked = locks_present(n.out)
        if locked:
            print(json.dumps({'refused': 'lock-present', 'locks': locked}, ensure_ascii=False))
            return 3
    value = json.loads(n.value_json) if n.value_json is not None else n.value
    res = apply_field(n.doc, n.field, value, n.task, out_root=n.out, apply=n.apply)
    print(json.dumps(res, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(_main())
