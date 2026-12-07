# -*- coding: utf-8 -*-
"""T-20261207-JP-JOURNAL-FILL —— journal 为空文档的带校验定点回刷。

背景：12-03 全库刷新的 `issue` 曾抽出正确刊名（日志与 `_post` 快照可证），但后续
字段回刷任务「读旧快照、整份写回」把它清回 None。本脚本只重跑 `issue`，对候选做
严格校验后，按 §5.1 定点回刷 `journal` 一个字段。

用法：
    python backfill_journal.py                 # dry-run（默认），只写报告
    python backfill_journal.py --sample 50     # 随机抽 50 篇试跑
    python backfill_journal.py --apply         # 只写 journal；断言其余字段零差异

校验（任一不过即拒）：
    1. 折叠长度 2–50；
    2. 不含 ページ/受付/受理/掲載/発行/ISBN/ISSN/DOI/http；
    3. 不是纯通用词（大会/学会/論文集/講演会/研究会/予稿集/特集/資料/報告）；
    4. 不以介词/助词结尾（の/of/and/the/in/for/on/at/de/la/le）；
    5. 与题名不同（防把标题当刊名）；
    6. 证据：候选前 6 字（折叠）必须出现在该篇 page_0..2 的 unified 文本里。
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import io
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
sys.path.insert(0, ROOT)

OUT = os.path.join(ROOT, 'out')
FIELD = 'journal'
_P = re.compile(r"[\s\u3000,，.。;；:：・·\-—–~〜!！?？\"'“”‘’()（）\[\]【】〈〉《》「」『』/／|]+")
_GENERIC = {u'大会', u'学会', u'論文集', u'講演会', u'研究会', u'予稿集', u'特集', u'資料', u'報告'}
_TAIL = re.compile(r"(?:の|of|and|the|in|for|on|at|de|la|le)$", re.I)
_BAD = re.compile(u"ページ|受付|受理|掲載|発行|ISBN|ISSN|DOI|http", re.I)


def fold(s):
    return _P.sub('', unicodedata.normalize('NFKC', str(s or ''))).casefold()


def sha256(fp):
    h = hashlib.sha256()
    with open(fp, 'rb') as fh:
        for c in iter(lambda: fh.read(1 << 20), b''):
            h.update(c)
    return h.hexdigest()


def load_meta(base, doc):
    return json.load(io.open(os.path.join(base, doc, 'metadata.json'), encoding='utf-8-sig'))


def journal_value(meta):
    v = (meta or {}).get(FIELD)
    return v.get('value') if isinstance(v, dict) else v


def page_text(base, doc, pages=(0, 1, 2)):
    txt = []
    for p in pages:
        fp = os.path.join(base, doc, 'unified', 'page_%d.json' % p)
        if not os.path.isfile(fp):
            continue
        try:
            j = json.load(io.open(fp, encoding='utf-8'))
        except Exception:
            continue
        for u in (j.get('unified') or []):
            t = u.get('main_text') or ''
            if t:
                txt.append(t)
    return fold('\n'.join(txt))


def validate(value, meta, text):
    if not value:
        return False, 'empty'
    value = re.sub(u"^[\\s{｛【\\[（(,，、・]+", "", str(value))
    value = re.sub(u"[\\s}｝】\\]）),，、・\\[［【（(｛{]+$", "", value)
    value = re.sub(r"\s{2,}", " ", value).strip()
    # 尾部孤立卷号（'年会論文集 31'）；'第50集'/'第9巻' 这类带量词的不动
    if re.search(r"\s\d{1,4}$", value) and not re.search(u"[集号巻版編]$", value):
        value = re.sub(r"\s\d{1,4}$", "", value).strip()
    if not value:
        return False, 'empty-after-trim'
    if re.search(u"[{｛}｝]", value):
        return False, 'brace'
    f = fold(value)
    if not (2 <= len(f) <= 50):
        return False, 'length'
    if _BAD.search(value):
        return False, 'noise'
    if value.strip() in _GENERIC:
        return False, 'generic'
    if _TAIL.search(value.strip()):
        return False, 'tail-particle'
    t = meta.get('title')
    t = (t.get('value') if isinstance(t, dict) else t) or ''
    if t and fold(t) == f:
        return False, 'same-as-title'
    if f[:6] not in text:
        return False, 'no-evidence-in-page'
    return True, value


def isolated_issue(doc, tmp_root):
    """在临时工作区重跑 issue，返回 (journal_value, reason)。"""
    dd = os.path.join(tmp_root, doc)
    shutil.rmtree(dd, ignore_errors=True)
    os.makedirs(dd, exist_ok=True)
    src = os.path.join(OUT, doc)
    for sub in ('unified', 'merged', 'pages', 'raw'):
        s = os.path.join(src, sub)
        if os.path.isdir(s):
            os.system('mklink /J "%s" "%s" >nul' % (os.path.join(dd, sub), s))
    shutil.copy2(os.path.join(src, 'metadata.json'), os.path.join(dd, 'metadata.json'))
    import stages
    res = stages.run(doc, ['issue'], out_root=tmp_root, log=lambda s: None)
    if not (res.get('results', {}).get('issue', {}) or {}).get('ok'):
        return None, 'stage-failed'
    try:
        m = json.load(io.open(os.path.join(dd, 'metadata.json'), encoding='utf-8-sig'))
    except Exception:
        return None, 'unreadable'
    v = journal_value(m)
    return v, ''


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--sample', type=int, default=0)
    ap.add_argument('--out-report', default=os.path.join(HERE, 'journal_fill_dry_run.json'))
    a = ap.parse_args()

    docs = [d for d in sorted(os.listdir(OUT))
            if os.path.isfile(os.path.join(OUT, d, 'metadata.json'))]
    empty = [d for d in docs if not journal_value(load_meta(OUT, d))]
    if a.sample:
        random.seed(7)
        empty = random.sample(empty, min(a.sample, len(empty)))
    if a.limit:
        empty = empty[:a.limit]
    print('空刊名 =', len(empty), flush=True)

    tmp_root = os.path.join(tempfile.gettempdir(), 'journal_fill_iso')
    os.makedirs(tmp_root, exist_ok=True)
    accepted, rejected = [], {}
    t0 = datetime.datetime.now()
    for i, doc in enumerate(empty, 1):
        try:
            val, why = isolated_issue(doc, tmp_root)
        except Exception as exc:
            val, why = None, '%s:%s' % (type(exc).__name__, str(exc)[:60])
        if not val:
            rejected[why or 'no-value'] = rejected.get(why or 'no-value', 0) + 1
        else:
            meta = load_meta(OUT, doc)
            ok, why = validate(val, meta, page_text(OUT, doc))
            if ok:
                accepted.append({'doc': doc, 'value': why})   # why = 清洗后的值
            else:
                rejected[why] = rejected.get(why, 0) + 1
        if i % 50 == 0:
            print('... %d/%d  接受=%d  耗时=%.0fs' % (
                i, len(empty), len(accepted),
                (datetime.datetime.now() - t0).total_seconds()), flush=True)

    print(json.dumps({'scanned': len(empty), 'accepted': len(accepted),
                      'rejected': rejected, 'apply': a.apply}, ensure_ascii=False))

    if not a.apply:
        io.open(a.out_report, 'w', encoding='utf-8').write(json.dumps(
            {'generated': datetime.datetime.now().isoformat(),
             'scanned': len(empty), 'rejected': rejected, 'docs': accepted},
            ensure_ascii=False, indent=1))
        print('dry-run ->', a.out_report)
        return 0

    task = 'T-20261207-JP-JOURNAL-FILL'
    base = os.path.join(ROOT, 'coordination', 'backups', task)
    for sub in ('A', 'B'):
        os.makedirs(os.path.join(base, sub), exist_ok=True)
    audit = io.open(os.path.join(base, 'AUDIT.jsonl'), 'a', encoding='utf-8')
    cmd = ' '.join(sys.argv)
    manifest, skipped = [], []
    for item in accepted:
        doc = item['doc']
        fp = os.path.join(OUT, doc, 'metadata.json')
        before = load_meta(OUT, doc)
        after = json.loads(json.dumps(before))
        old = before.get(FIELD)
        if isinstance(old, dict):
            newj = dict(old)
            newj['value'] = item['value']
            newj.setdefault('confidence', {})
            if isinstance(newj['confidence'], dict):
                newj['confidence'].setdefault('level', 'mid')
                newj['confidence']['source'] = 'regex'
        else:
            newj = {'value': item['value'], 'confidence': {'level': 'mid', 'source': 'regex'}}
        after[FIELD] = newj
        diffs = [k for k in set(before) | set(after) if k != FIELD and before.get(k) != after.get(k)]
        if diffs:
            skipped.append({'doc': doc, 'reason': ','.join(diffs)})
            continue
        a_dir = os.path.join(base, 'A', doc)
        os.makedirs(a_dir, exist_ok=True)
        shutil.copy2(fp, os.path.join(a_dir, 'metadata.json'))
        h0 = sha256(fp)
        tmp = fp + '.jf.tmp'
        with io.open(tmp, 'w', encoding='utf-8') as fh:
            json.dump(after, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, fp)
        b_dir = os.path.join(base, 'B', doc)
        os.makedirs(b_dir, exist_ok=True)
        shutil.copy2(fp, os.path.join(b_dir, 'metadata.json'))
        manifest.append({'doc': doc, 'sha_before': h0, 'sha_after': sha256(fp),
                         'journal': item['value']})
        audit.write(json.dumps({'ts': datetime.datetime.now().isoformat(), 'event': 'backfill',
                                'field': FIELD, 'doc': doc, 'value': item['value'],
                                'cmd': cmd}, ensure_ascii=False) + '\n')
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
        {'task': task, 'field': FIELD, 'cmd': cmd,
         'generated': datetime.datetime.now().isoformat(),
         'applied': len(prev) + len(manifest), 'docs': prev + manifest},
        ensure_ascii=False, indent=1))
    io.open(os.path.join(base, 'RESTORE.md'), 'w', encoding='utf-8').write(
        '# 恢复（%s / %s）\n\n```powershell\n$base = "%s"\n'
        'Get-Content "$base\\MANIFEST.json" -Raw | ConvertFrom-Json | ForEach-Object { $_.docs } '
        '| ForEach-Object {\n  Copy-Item "$base\\A\\$($_.doc)\\metadata.json" '
        '"%s\\$($_.doc)\\metadata.json" -Force\n}\n```\n\n'
        '**连带影响**：若恢复后重跑 issue，刊名会按当前规则重算。\n' % (task, FIELD, base, OUT))
    print(json.dumps({'applied': len(manifest), 'skipped': skipped[:5], 'backup': base},
                     ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
