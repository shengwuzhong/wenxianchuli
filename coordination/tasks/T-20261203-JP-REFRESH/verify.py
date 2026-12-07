# -*- coding: utf-8 -*-
"""T-20261203-JP-REFRESH 刷新后验收。

    python coordination/tasks/T-20261203-JP-REFRESH/verify.py

查四件事:
  ① 全库 metadata*.json 是否都能解析;
  ② 每个 metadata.json 的 generated 是否 >= 刷新开始时间(UTC 与 +0800 混用, 统一转 aware datetime);
  ③ 相对备份 MANIFEST 有多少篇真的变了(sha256), 并抽 20 篇打印前后字段摘要;
  ④ 有没有漏刷(有 metadata 但 generated 旧于开始时间)。
"""
import datetime
import hashlib
import io
import json
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
TASK = os.path.join(ROOT, 'coordination', 'tasks', 'T-20261203-JP-REFRESH')
BK = os.path.join(ROOT, 'coordination', 'backups', 'T-20261203-JP-REFRESH')
ZONES = {'A': os.path.join(ROOT, 'out'), 'B': os.path.join(ROOT, 'zones', 'zone_b', 'out')}


def sha256(fp):
    h = hashlib.sha256()
    with open(fp, 'rb') as f:
        for c in iter(lambda: f.read(1 << 20), b''):
            h.update(c)
    return h.hexdigest()


def parse_dt(s):
    s = str(s).strip()
    if not s:
        return None
    try:
        return datetime.datetime.fromisoformat(s)
    except Exception:
        try:
            return datetime.datetime.fromisoformat(s[:19]).replace(tzinfo=datetime.timezone.utc)
        except Exception:
            return None


def main():
    start = parse_dt(io.open(os.path.join(TASK, 'started_at.txt'), encoding='utf-8').read().strip())
    man = json.load(io.open(os.path.join(BK, 'MANIFEST.json'), encoding='utf-8'))
    bad_json, stale, missing_gen = [], [], []
    changed, same = [], 0
    per_zone = {}
    for z, base in ZONES.items():
        n = 0
        for doc in sorted(os.listdir(base)):
            d = os.path.join(base, doc)
            mp = os.path.join(d, 'metadata.json')
            if not os.path.isfile(mp):
                continue
            n += 1
            for f in sorted(os.listdir(d)):
                if f.startswith('metadata') and f.endswith('.json'):
                    try:
                        json.load(io.open(os.path.join(d, f), encoding='utf-8'))
                    except Exception as e:
                        bad_json.append('%s/%s/%s: %s' % (z, doc, f, str(e)[:60]))
            try:
                m = json.load(io.open(mp, encoding='utf-8'))
            except Exception:
                continue
            g = parse_dt(m.get('generated'))
            if g is None:
                missing_gen.append('%s/%s' % (z, doc))
            elif start and g.astimezone(start.tzinfo) < start:
                stale.append('%s/%s (%s)' % (z, doc, m.get('generated')))
            rec = (man['files'].get(z, {}).get(doc) or {}).get('metadata.json')
            if rec and rec['sha256'] != sha256(mp):
                changed.append('%s/%s' % (z, doc))
            elif rec:
                same += 1
        per_zone[z] = n
    print('文档数:', per_zone, '合计', sum(per_zone.values()))
    print('JSON 解析失败:', len(bad_json))
    for x in bad_json[:5]:
        print('   ', x)
    print('缺 generated:', len(missing_gen), missing_gen[:5])
    print('generated 旧于开始时间(漏刷):', len(stale))
    for x in stale[:10]:
        print('   ', x)
    print('metadata.json 内容有变化: %d 篇 | 未变化: %d 篇' % (len(changed), same))
    random.seed(20261203)
    samp = random.sample(changed, min(20, len(changed))) if changed else []
    print('\n抽检 20 篇(前后字段对照):')
    for s in samp:
        z, doc = s.split('/', 1)
        cur = json.load(io.open(os.path.join(ZONES[z], doc, 'metadata.json'), encoding='utf-8'))
        old_fp = os.path.join(BK, z, doc, 'metadata.json')
        old = json.load(io.open(old_fp, encoding='utf-8')) if os.path.isfile(old_fp) else {}
        def brief(m):
            t = (m.get('title') or {}).get('value') if isinstance(m.get('title'), dict) else m.get('title')
            a = [x.get('name') for x in (m.get('authors') or [])][:3]
            return 'title=%r authors=%s refs=%d' % ((t or '')[:28], a, len(m.get('references') or []))
        print('  %-8s %-42s' % (z, doc))
        print('     旧: %s' % brief(old))
        print('     新: %s   generated=%s' % (brief(cur), cur.get('generated')))
    io.open(os.path.join(TASK, 'verify_result.json'), 'w', encoding='utf-8', newline='\n').write(
        json.dumps({'docs': per_zone, 'bad_json': bad_json, 'missing_generated': missing_gen,
                    'stale': stale, 'changed': len(changed), 'unchanged': same,
                    'sample': samp}, ensure_ascii=False, indent=1))
    print('\nwritten:', os.path.join(TASK, 'verify_result.json'))
    return 0 if not bad_json and not stale else 1


if __name__ == '__main__':
    sys.exit(main())
