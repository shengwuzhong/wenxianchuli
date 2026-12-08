# -*- coding: utf-8 -*-
"""A1 迁移矩阵（只读）：现行「非正规」规则 vs A1 规则（pres 四态 + 日文分段词表）。

不修改 qc.py。A1 规则在脚本内按 c8fb875 的语义重新实现一遍，用于在改代码前
量化「会从 nonregular 迁到 bad / 从 bad 迁到 nonregular」的规模。

用法：
    python nonregular_migration.py [--limit N] [--out-json report.json]
"""
from __future__ import annotations

import argparse
import datetime
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, ROOT)

import qc  # noqa: E402

OUT = os.path.join(ROOT, 'out')
NER = qc.NER_ROOT

# ---- A1 的分段词表（照搬 c8fb875:423-444）----
REF_S = (u"参\\s*考\\s*文\\s*献|引\\s*用\\s*文\\s*献|^\\s*文\\s*献\\s*$|"
         u"^\\s*文\\s*献\\s*[:：]|^\\s*references?\\s*$|\\bbibliography\\b|"
         u"參考文獻|참고\\s*문헌")
KW_S = (u"^[\\s　]*(?:【|\\[)?\\s*(?:key\\s*[・\\-]?\\s*words?"
        u"|キー\\s*[・\\-]?\\s*ワード|キーワード|著者キーワード|"
        u"关键词|關鍵詞|주제어|핵심어)"
        u"\\s*(?:】|\\])?\\s*[:：]?")
ABS_S = (u"^[\\s　]*(?:【|\\[)?\\s*(?:要\\s*旨|概\\s*要|抄\\s*録|梗\\s*概)"
         u"\\s*(?:】|\\])?\\s*[:：]?|"
         u"^\\s*abstract\\s*[:：]?\\s*$|^\\s*summary\\s*[:：]?\\s*$|"
         u"^\\s*摘要\\s*[:：]?|^\\s*초록\\s*[:：]?|^\\s*요약\\s*[:：]?")
SECTION = re.compile(u"(?:%s)|(?:%s)|(?:%s)" % (REF_S, KW_S, ABS_S), re.I | re.M)


def miss_of(dd, pres):
    """与 qc.py:592-602 同序：必抽项 missing + 正文 + 引文句/脚注。"""
    miss = [zh for key, zh in qc.QC_REQUIRED if pres.get(key) == qc.MISSING]
    try:
        if qc._book_review(dd):
            for zh in ("关键词", "摘要"):
                if zh in miss:
                    miss.remove(zh)
    except Exception:
        pass
    if pres.get("body") == qc.MISSING:
        miss.append("正文")
    if pres.get("citation_spans") == qc.MISSING:
        miss.append("引文句/脚注")
    return miss


def legacy_nonregular(dd, m):
    """旧规则（2026-12-08 前，已从 qc.py 移除）：有作者、无引证结构、无韩/英分段标签。

    A2 之后 qc.py 不再有 nonregular 级别，这里保留历史规则的本地实现以复现迁移矩阵。
    """
    if not m.get("authors") or m.get("references") or m.get("footnote_refs") \
            or m.get("citation_spans") or not qc.body_ok(os.path.basename(dd), dd):
        return False
    texts = []
    udir = os.path.join(dd, "unified")
    for name in ("page_0.json", "merged.json"):
        fp = os.path.join(dd, name) if name == "merged.json" else os.path.join(udir, name)
        if not os.path.isfile(fp):
            return False
    for name in os.listdir(udir):
        if not re.match(r"page_\d+\.json$", name):
            continue
        try:
            with io.open(os.path.join(udir, name), encoding="utf-8") as fh:
                j = json.load(fh)
        except Exception:
            return False
        for u in j.get("unified") or []:
            t = u.get("main_text") or ""
            texts.append(t)
            if u.get("type") == "Footnote" and re.match(r"^\s*\d{1,3}\s*[.)]", t):
                return False
    fp = os.path.join(dd, "merged.json")
    try:
        with io.open(fp, encoding="utf-8") as fh:
            mj = json.load(fh)
        for pg in mj.get("page_data") or []:
            for blocks in (pg.get("channels") or {}).values():
                texts.extend(b.get("text") or "" for b in blocks)
    except Exception:
        return False
    cur_re = re.compile(r"요\s*약|초\s*록|Abstract|Keywords?|주제\s*어|핵심\s*어|"
                        r"참고\s*문헌|References|Bibliography", re.I)
    return not any(cur_re.search(t) for t in texts)


def a1_fallback(dd, m):
    """A1 的 fallback 分支：旧「无引证结构」判据 + 日文分段词表。"""
    if not m.get("authors") or m.get("references") or m.get("footnote_refs") \
            or m.get("citation_spans") or not qc.body_ok(os.path.basename(dd), dd):
        return False
    texts = []
    udir = os.path.join(dd, "unified")
    for name in ("page_0.json", "merged.json"):
        fp = os.path.join(dd, name) if name == "merged.json" else os.path.join(udir, name)
        if not os.path.isfile(fp):
            return False
    for name in os.listdir(udir):
        if not re.match(r"page_\d+\.json$", name):
            continue
        try:
            with io.open(os.path.join(udir, name), encoding="utf-8") as fh:
                j = json.load(fh)
        except Exception:
            return False
        for u in j.get("unified") or []:
            t = u.get("main_text") or ""
            texts.append(t)
            if u.get("type") == "Footnote" and re.match(r"^\s*\d{1,3}\s*[.)]", t):
                return False
    fp = os.path.join(dd, "merged.json")
    try:
        with io.open(fp, encoding="utf-8") as fh:
            mj = json.load(fh)
        for pg in mj.get("page_data") or []:
            for blocks in (pg.get("channels") or {}).values():
                texts.extend(b.get("text") or "" for b in blocks)
    except Exception:
        return False
    return not any(SECTION.search(t) for t in texts)


def a1_level(dd, m, pres):
    miss = miss_of(dd, pres)
    if not miss:
        return ""
    for k in ("references", "citation_spans", "abstract", "keywords"):
        if pres.get(k) == qc.MISSING:
            return "bad"
    return "nonregular" if a1_fallback(dd, m) else "bad"


def cur_level(dd, m, pres):
    miss = miss_of(dd, pres)
    if not miss:
        return ""
    return "nonregular" if legacy_nonregular(dd, m) else "bad"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--out-json', default=os.path.join(HERE, 'nonregular_migration.json'))
    a = ap.parse_args()
    docs = [d for d in sorted(os.listdir(OUT))
            if os.path.isfile(os.path.join(OUT, d, 'metadata.json'))]
    if a.limit:
        docs = docs[:a.limit]
    trans = {}
    details = []
    for i, doc in enumerate(docs, 1):
        dd = os.path.join(OUT, doc)
        try:
            m = json.load(io.open(os.path.join(dd, 'metadata.json'), encoding='utf-8-sig'))
        except Exception:
            continue
        try:
            lang = qc.language_of(doc, dd)
            pres = qc.presence_of(doc, dd, m, NER, lang)
            cur = cur_level(dd, m, pres)
            new = a1_level(dd, m, pres)
        except Exception as exc:
            details.append({'doc': doc, 'error': '%s: %s' % (type(exc).__name__, str(exc)[:80])})
            continue
        key = '%s -> %s' % (cur or 'ok', new or 'ok')
        trans[key] = trans.get(key, 0) + 1
        if cur != new:
            details.append({'doc': doc, 'cur': cur or 'ok', 'new': new or 'ok'})
        if i % 200 == 0:
            print('... %d/%d' % (i, len(docs)), flush=True)
    summary = {'scanned': len(docs), 'transitions': trans,
               'changed': len([x for x in details if 'cur' in x])}
    io.open(a.out_json, 'w', encoding='utf-8').write(json.dumps(
        {'generated': datetime.datetime.now().isoformat(timespec='seconds'),
         'summary': summary, 'details': details}, ensure_ascii=False, indent=1))
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == '__main__':
    sys.exit(main())
