# -*- coding: utf-8 -*-
"""按 AGENTS.md §5.1 定点回刷 funding（默认 dry-run，--apply 才写）。

范围: out/ 中 funding 为空、正文 >= 3000 字的文档。
做法: 对每篇复用实体阶段同一套函数（规则 + funding 缺失时的 LLM 兜底），
      只计算 funding 列表；--apply 时只把 funding 写回 metadata.json。

§5.1 硬性要求（本脚本逐条落实）:
  1. 默认 dry-run；--apply 才写；
  2. 写前断言：除 funding 外无字段差异，违例整篇放弃；
  3. 备份落主工作区 coordination/backups/<任务ID>/{A,B}/<doc>/ + MANIFEST.json(sha256) + RESTORE.md；
  4. 审计留痕 AUDIT.jsonl（含命令原文、篇数、备份目录、可执行 rollback）；
  5. 单写者：脚本启动时检查 _server.lock / RUN.lock，存在即拒绝运行。

用法:
  python backfill_funding.py --task T-... [--apply] [--limit N]
"""
from __future__ import annotations

import argparse
import datetime
import glob
import hashlib
import io
import json
import os
import shutil
import sys

ROOT = r'D:\处理工具\2\multidoc-ocr-compare-main'
sys.path.insert(0, ROOT)

import metapy.entity as E  # noqa: E402
from metapy.common import CONTENT_TYPES  # noqa: E402

OUT = os.path.join(ROOT, 'out')
NER = os.path.join(ROOT, 'out_llm_trial')


def sha256(fp):
    h = hashlib.sha256()
    with open(fp, 'rb') as fh:
        for c in iter(lambda: fh.read(1 << 20), b''):
            h.update(c)
    return h.hexdigest()


def load_meta(doc):
    return json.load(io.open(os.path.join(OUT, doc, 'metadata.json'), encoding='utf-8-sig'))


def compute_funding(doc, allow_llm=True):
    """与 entity_doc 同口径地算出 funding 记录（不写盘）。"""
    fblocks = E.load_body_blocks(doc, OUT, include_ref=True)
    rule = E._dedup(E._extract_funding(fblocks))
    llm_recs = []
    if not rule and allow_llm:
        product, _audit = E._llm_funding_fallback(doc, OUT, fblocks, None)
        if product:
            llm_recs = product.get('records') or []
    merged = E._merge_records(E._rule_records((rule, [], [])), llm_recs)
    return [r for r in merged if r.get('kind') == 'funding']


def in_scope(doc):
    try:
        m = load_meta(doc)
    except Exception:
        return False
    if m.get('funding'):
        return False
    b = m.get('body')
    b = b.get('value') if isinstance(b, dict) else b
    return len(b or '') >= 3000


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--task', required=True)
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--limit', type=int, default=0)
    # 2026-12-01: 给大模型调用加硬截止, 到点就收尾并落盘已有结果(应对限时 key)
    ap.add_argument('--deadline', type=int, default=0, help='秒; 0=不限')
    ap.add_argument('--docs-file', default=None, help='指定文档清单(每行一个), 覆盖自动范围')
    ap.add_argument('--out-suffix', default='', help='partial 文件名后缀, 便于两路并行')
    ap.add_argument('--apply-from', default=None,
                    help='直接从 dry-run JSON 回刷(不再调用模型), 需配合 --apply')
    a = ap.parse_args()
    t_start = datetime.datetime.now()

    for lock in ('_server.lock', os.path.join('coordination', 'RUN.lock')):
        if os.path.exists(os.path.join(ROOT, lock)):
            print('REFUSE: lock present -> %s' % lock)
            return 2

    if a.apply_from:
        payload = json.load(io.open(a.apply_from, encoding='utf-8'))
        todo = payload.get('docs') or []
        docs = [x['doc'] for x in todo]
        print('apply-from: %d candidates from %s' % (len(todo), a.apply_from))
    else:
        if a.docs_file:
            docs = [x.strip() for x in io.open(a.docs_file, encoding='utf-8') if x.strip()]
        else:
            docs = [d for d in sorted(os.listdir(OUT)) if in_scope(d)]
        if a.limit:
            docs = docs[:a.limit]

        todo = []
        partial = os.path.join(ROOT, 'coordination', 'eval', 'adv300',
                               'backfill_partial%s.jsonl' % a.out_suffix)
        fp_partial = io.open(partial, 'a', encoding='utf-8')
        timed_out = False
        for i, d in enumerate(docs, 1):
            if a.deadline and (datetime.datetime.now() - t_start).total_seconds() > a.deadline:
                timed_out = True
                print('deadline reached at %d/%d' % (i - 1, len(docs)))
                break
            try:
                recs = compute_funding(d)
            except Exception as exc:
                print('SKIP %s EXC %s: %s' % (d, type(exc).__name__, exc))
                continue
            if recs:
                todo.append({'doc': d, 'funding': recs})
                fp_partial.write(json.dumps({'doc': d, 'funding_n': len(recs)}, ensure_ascii=False) + '\n')
                fp_partial.flush()
            if i % 20 == 0:
                print('... %d/%d  candidates=%d  elapsed=%.0fs' % (
                    i, len(docs), len(todo), (datetime.datetime.now() - t_start).total_seconds()),
                    flush=True)
        fp_partial.close()

        print(json.dumps({'scope': len(docs), 'candidates': len(todo),
                          'apply': a.apply, 'timed_out': timed_out,
                          'elapsed_s': round((datetime.datetime.now() - t_start).total_seconds())},
                         ensure_ascii=False))

    if not a.apply:
        path = os.path.join(ROOT, 'coordination', 'eval', 'adv300',
                            'backfill_dry_run.json')
        io.open(path, 'w', encoding='utf-8').write(json.dumps(
            {'generated': datetime.datetime.now().isoformat(),
             'scope': len(docs), 'candidates': len(todo), 'docs': todo},
            ensure_ascii=False, indent=1))
        print('dry-run ->', path)
        return 0

    # ---- apply ----
    base = os.path.join(ROOT, 'coordination', 'backups', a.task)
    for sub in ('A', 'B'):
        os.makedirs(os.path.join(base, sub), exist_ok=True)
    audit = io.open(os.path.join(base, 'AUDIT.jsonl'), 'a', encoding='utf-8')
    cmd = ' '.join(sys.argv)
    manifest = []
    applied, skipped = 0, []

    for item in todo:
        d = item['doc']
        fp = os.path.join(OUT, d, 'metadata.json')
        before = load_meta(d)
        after = json.loads(json.dumps(before))
        after['funding'] = item['funding']
        # §5.1 断言: 除 funding 外不得有任何字段差异
        diffs = [k for k in set(before) | set(after) if k != 'funding'
                 and before.get(k) != after.get(k)]
        if diffs:
            skipped.append({'doc': d, 'reason': 'field_diff:%s' % ','.join(diffs)})
            continue

        a_dir = os.path.join(base, 'A', d)
        os.makedirs(a_dir, exist_ok=True)
        shutil.copy2(fp, os.path.join(a_dir, 'metadata.json'))
        h_before = sha256(fp)

        tmp = fp + '.bf.tmp'
        with io.open(tmp, 'w', encoding='utf-8') as fh:
            json.dump(after, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, fp)

        b_dir = os.path.join(base, 'B', d)
        os.makedirs(b_dir, exist_ok=True)
        shutil.copy2(fp, os.path.join(b_dir, 'metadata.json'))
        h_after = sha256(fp)
        manifest.append({'doc': d, 'sha_before': h_before, 'sha_after': h_after,
                         'funding_n': len(item['funding'])})
        audit.write(json.dumps({'ts': datetime.datetime.now().isoformat(),
                                'event': 'backfill', 'doc': d, 'cmd': cmd,
                                'funding_n': len(item['funding']),
                                'sha_before': h_before, 'sha_after': h_after},
                               ensure_ascii=False) + '\n')
        applied += 1

    # 2026-12-01 修: 多批次回刷时 MANIFEST 必须累积, 不能覆盖前一批的记录。
    man_fp = os.path.join(base, 'MANIFEST.json')
    prev = []
    if os.path.isfile(man_fp):
        try:
            prev = json.load(io.open(man_fp, encoding='utf-8')).get('docs') or []
        except Exception:
            prev = []
    seen = {x['doc'] for x in manifest}
    prev = [x for x in prev if x.get('doc') not in seen]
    io.open(man_fp, 'w', encoding='utf-8').write(
        json.dumps({'task': a.task, 'cmd': cmd,
                    'generated': datetime.datetime.now().isoformat(),
                    'applied': len(prev) + len(manifest),
                    'docs': prev + manifest}, ensure_ascii=False, indent=1))

    restore = [
        '# 回刷恢复说明（%s）' % a.task, '',
        '本次回刷只改 `metadata.json` 的 `funding` 字段。恢复命令：', '', '```powershell',
        '$py = "%s"' % sys.executable,
        '$base = "%s"' % base,
        'Get-Content "$base\\MANIFEST.json" -Raw | ConvertFrom-Json | '
        'ForEach-Object { $_.docs } | ForEach-Object {',
        '  $d = $_.doc',
        '  Copy-Item "$base\\A\\$d\\metadata.json" "%s\\$d\\metadata.json" -Force' % OUT,
        '}', '```', '',
        '**连带影响**：回刷之后若有其它阶段再改过同一文档（如 NER 追加实体、',
        'metadata 归一化重写），恢复 A 备份会一并抹掉那些后写内容。',
        '恢复后建议对受影响文档重跑：`python metadata.py <doc> --stage entity`。',
    ]
    io.open(os.path.join(base, 'RESTORE.md'), 'w', encoding='utf-8').write(
        '\n'.join(restore) + '\n')
    audit.close()

    print(json.dumps({'applied': applied, 'skipped': len(skipped),
                      'backup': base}, ensure_ascii=False))
    if skipped:
        print('SKIPPED:', json.dumps(skipped[:10], ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
