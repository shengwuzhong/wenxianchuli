# -*- coding: utf-8 -*-
"""机构字段的失败信号台账（借鉴上游 adaptation_signals 的信号池机制）。

不改变抽取结果，只把「哪些文档、哪种形态在失败」沉淀成可核销的信号：
  build   —— 扫描 out/ 的分类并写台账（下次重建时不再出现的信号自动消失 = 核销）
  show    —— 按信号类型聚合，给人看
  resolve —— 把已修复/已确认不需要处理的文档显式核销

台账文件：coordination/eval/affiliation_signals/affiliation_signals.json
报告文件：coordination/eval/affiliation_signals/LEDGER.md

用法:
  python affiliation_signals.py build [--out out]
  python affiliation_signals.py show
  python affiliation_signals.py resolve --doc <doc> [--kind <kind>] [--note ...]
"""
from __future__ import annotations

import argparse
import datetime
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))          # .../coordination/eval/affiliation_signals
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))  # 仓库根
BASE = os.path.join(ROOT, 'coordination', 'eval', 'affiliation_signals')
LEDGER = os.path.join(BASE, 'affiliation_signals.json')
REPORT = os.path.join(BASE, 'LEDGER.md')

LATIN = re.compile(r"[A-Za-z]")
KANA = re.compile(r"[\u3040-\u30ff]")
CJK = re.compile(r"[\u4e00-\u9fff]")
MARK = re.compile(r"[○〇◎●*†‡※]|会員|非会員|学生会員|正会員")
ADDR = re.compile(r"[〠〒]|\d{3}[-–—]\d{4}")
TITLEWORD = re.compile(r"博士|教授|准教授|助教|講師|研究員|修士")
PERSON_PAREN = re.compile(r"^[^（(]{1,12}[（(][^）)]{2,}")   # 「林 誠（名古屋大学」
CITE = re.compile(r"(19|20)\d{2}|p\.\s*\d+|pp\.\s*\d+|vol\.|no\.\s*\d+|doi", re.I)
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")

# kind -> (中文名, 建议修法, 优先级)
KINDS = {
    'empty_recovered':    (u'可恢复（已有候选）', u'人工确认后写入', 0),
    'empty_fused_org':    (u'机构与作者/摘要粘连', u'按标注位切分', 1),
    'empty_no_org_text':  (u'题名页无机构词', u'原文无机构或 OCR 未保留，非抽取缺陷', 2),
    'empty_with_authors': (u'有作者但机构为空', u'补机构区候选源（作者行括号、脚注）', 3),
    'latin_duplicate':    (u'纯拉丁条目（英文重复）', u'与日文条目归一后去重，仅保留原文语种', 4),
    'latin_only':         (u'整篇只有拉丁机构', u'多为英文论文；确认后不处理', 9),
    'author_leak':        (u'条目含作者行/人名', u'剥离「人名（机构」前缀，只留机构', 2),
    'citation_leak':      (u'条目像参考文献/邮箱', u'排除引用特征与 email', 3),
    'address_noise':      (u'含地址/邮编', u'截断到机构名为止', 4),
    'member_marker':      (u'含会员标记/星标', u'剥离开头标记', 5),
    'unbalanced_paren':   (u'括号不闭合（截断）', u'补全或按「（」前截断', 6),
    'too_long':           (u'条目过长（>90 字）', u'按分号/顿号拆分', 7),
    'title_noise':        (u'含职称/学位残片', u'剥离职称后缀', 8),
}


def _items(meta):
    out = []
    for x in (meta.get('affiliations') or []):
        if isinstance(x, dict):
            x = x.get('value') or x.get('name') or x.get('normalized') or ''
        if isinstance(x, str) and x.strip():
            out.append(x.strip())
    return out


def classify(doc, meta):
    affs = _items(meta)
    authors = meta.get('authors') or []
    signals = []

    def add(kind, item=None):
        """每类信号每篇只留一条，证据最多 3 个（便于聚合与人工复核）。"""
        for s in signals:
            if s['kind'] == kind:
                if item and len(s.setdefault('evidence', [])) < 3:
                    s['evidence'].append(item[:120])
                return
        sig = {'kind': kind, 'field': 'affiliations'}
        if item:
            sig['evidence'] = [item[:120]]
        signals.append(sig)

    if not affs and authors:
        # 2026-12-02: 拆开「真的没有」和「有但抽不出」，避免把源缺失记成抽取失败。
        #   empty_no_org_text  —— 题名页根本没有机构词（多为原文无机构 / OCR 未保留）
        #   empty_fused_org    —— 题名页有机构词但与作者/摘要粘连，规则可恢复
        #   empty_recovered    —— 恢复器已给出候选，待人工确认
        try:
            from affil_recover import recover, org_on_title_page  # noqa: E402
            rec = recover(doc)
            if rec:
                add('empty_recovered', rec[0])
                return signals
            if org_on_title_page(doc):
                add('empty_fused_org')
            else:
                add('empty_no_org_text')
        except Exception:
            add('empty_with_authors')
        return signals

    jp = [a for a in affs if KANA.search(a) or CJK.search(a)]
    has_jp = bool(jp)

    for a in affs:
        if LATIN.search(a) and not (KANA.search(a) or CJK.search(a)):
            # 有日文条目时的纯拉丁条目 = 英文重复；整篇只有拉丁则为英文论文，单列
            add('latin_duplicate' if has_jp else 'latin_only', a)
            continue
        if EMAIL.search(a) or (CITE.search(a) and len(a) > 60):
            add('citation_leak', a)
            continue
        if PERSON_PAREN.match(a):
            add('author_leak', a)
        if ADDR.search(a):
            add('address_noise', a)
        if MARK.match(a) or MARK.search(a[:12]):
            add('member_marker', a)
        if a.count(u'（') + a.count('(') != a.count(u'）') + a.count(')'):
            add('unbalanced_paren', a)
        if len(a) > 90:
            add('too_long', a)
        if TITLEWORD.search(a) and len(a) > 12:
            add('title_noise', a)
    return signals


def load_ledger():
    if os.path.isfile(LEDGER):
        try:
            return json.load(io.open(LEDGER, encoding='utf-8'))
        except Exception:
            pass
    return {'schema': 1, 'docs': {}}


def cmd_build(a):
    out = os.path.abspath(a.out)
    docs = {}
    for d in sorted(os.listdir(out)):
        fp = os.path.join(out, d, 'metadata.json')
        if not os.path.isfile(fp):
            continue
        try:
            meta = json.load(io.open(fp, encoding='utf-8-sig'))
        except Exception:
            continue
        sigs = classify(d, meta)
        if sigs:
            docs[d] = {'signals': sigs,
                       'affil_n': len(_items(meta)),
                       'author_n': len(meta.get('authors') or [])}
    old = load_ledger()
    resolved = old.get('resolved') or {}
    # 自动核销：本次不再出现的文档/信号从台账消失
    for d in list(docs):
        keep = [s for s in docs[d]['signals']
                if s['kind'] not in (resolved.get(d) or [])]
        if keep:
            docs[d]['signals'] = keep
        else:
            docs.pop(d)
    led = {'schema': 1,
           'generated': datetime.datetime.now().isoformat(),
           'out_root': out,
           'doc_count': len(docs),
           'resolved': resolved,
           'docs': docs}
    os.makedirs(BASE, exist_ok=True)
    io.open(LEDGER, 'w', encoding='utf-8').write(json.dumps(led, ensure_ascii=False, indent=1))
    write_report(led)
    print(json.dumps({'docs_with_signals': len(docs),
                      'signal_total': sum(len(v['signals']) for v in docs.values()),
                      'ledger': LEDGER}, ensure_ascii=False))


def write_report(led):
    by_kind = {}
    for d, v in (led.get('docs') or {}).items():
        for s in v['signals']:
            by_kind.setdefault(s['kind'], []).append((d, s.get('evidence')))
    lines = [u'# 机构字段失败台账', '',
             u'- 生成：%s' % led.get('generated'),
             u'- 数据源：`%s`' % led.get('out_root'),
             u'- 有信号的文档：**%d**；信号总数：**%d**' % (
                 led.get('doc_count', 0), sum(len(x) for x in by_kind.values())),
             '', u'| 信号 | 文档数 | 建议修法 |', u'| --- | --- | --- |']
    for k in sorted(by_kind, key=lambda x: KINDS.get(x, ('', '', 99))[2]):
        name, fix, _ = KINDS.get(k, (k, '-', 99))
        lines.append(u'| `%s` %s | %d | %s |' % (k, name, len(by_kind[k]), fix))
    for k in sorted(by_kind, key=lambda x: KINDS.get(x, ('', '', 99))[2]):
        name, fix, _ = KINDS.get(k, (k, '-', 99))
        lines += ['', u'## %s（%s）' % (name, k), '', u'修法：%s' % fix, '',
                  u'| 文档 | 证据 |', u'| --- | --- |']
        for d, ev in by_kind[k][:15]:
            if isinstance(ev, list):
                ev = ' / '.join(str(x) for x in ev[:2])
            lines.append(u'| `%s` | %s |' % (d, (ev or '').replace('|', '/')[:90]))
    io.open(REPORT, 'w', encoding='utf-8').write('\n'.join(lines) + '\n')


def cmd_show(a):
    led = load_ledger()
    by_kind = {}
    for d, v in (led.get('docs') or {}).items():
        for s in v['signals']:
            by_kind.setdefault(s['kind'], []).append((d, (s.get('evidence') or [None])[0]))
    print(u'台账： %d 篇 / %d 条信号（%s）' % (
        led.get('doc_count', 0), sum(len(v) for v in by_kind.values()),
        led.get('generated')))
    for k in sorted(by_kind, key=lambda x: KINDS.get(x, ('', '', 99))[2]):
        name, fix, _ = KINDS.get(k, (k, '-', 99))
        print(u'  %-20s %-16s %4d 篇   %s' % (k, name, len(by_kind[k]), fix))


def cmd_resolve(a):
    led = load_ledger()
    res = led.setdefault('resolved', {})
    kinds = [a.kind] if a.kind else None
    if kinds:
        res.setdefault(a.doc, [])
        for k in kinds:
            if k not in res[a.doc]:
                res[a.doc].append(k)
    else:
        docs = led.get('docs') or {}
        kinds = [s['kind'] for s in (docs.get(a.doc) or {}).get('signals', [])]
        res[a.doc] = kinds
    io.open(LEDGER, 'w', encoding='utf-8').write(json.dumps(led, ensure_ascii=False, indent=1))
    print(json.dumps({'doc': a.doc, 'resolved': res.get(a.doc), 'note': a.note},
                     ensure_ascii=False))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    b = sub.add_parser('build'); b.add_argument('--out', default=os.path.join(ROOT, 'out'))
    b.set_defaults(func=cmd_build)
    s = sub.add_parser('show'); s.set_defaults(func=cmd_show)
    r = sub.add_parser('resolve')
    r.add_argument('--doc', required=True); r.add_argument('--kind', default=None)
    r.add_argument('--note', default=None); r.set_defaults(func=cmd_resolve)
    a = ap.parse_args()
    return a.func(a)


if __name__ == '__main__':
    sys.exit(main())
