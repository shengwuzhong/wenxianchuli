# -*- coding: utf-8 -*-
"""机构恢复：affiliations 为空时，从「题名页署名区/脚注」补候选。

受限条件（宁缺勿滥）：
  1. 先按题名定位文章首页；
  2. 只取题名块下方 420px 内的块，或 type=Footnote 的块；
  3. 必须含机构词（大学/研究科/株式会社/University/…）；
  4. 排除期刊名/论文集名/受付日/DOI/URL 等噪声；
  5. 结果再过一遍 affil_clean.clean()。

只读评估用；不写 out/。
"""
from __future__ import annotations

import io
import json
import os
import re

from affil_clean import clean, fix_paren, strip_author_prefix

ROOT = r'D:\处理工具\2\multidoc-ocr-compare-main'
OUT = os.path.join(ROOT, 'out')

ORG = re.compile(u"大学|大学院|研究科|学部|学科|研究所|研究センター|センター|機構|"
                 u"株式会社|有限会社|会社|病院|財団|法人|学校|高校|専門学校|"
                 u"Univ|University|Institute|College|School|Department|Laborator|Inc\\.|Ltd", re.I)
JOURNALISH = re.compile(u"^(?:Publ\\.|Journal of|Proc\\.|Proceedings|No\\.\\s*\\d|Vol\\.|ISSN|DOI)|"
                        u"講演論文集|要旨集|大会|学会誌|論文誌|受付|受理|掲載|発行", re.I)
NOISE = re.compile(u"論文|受付|受理|掲載|発行|印刷|所蔵|編集|目次|抄録|ISBN|ISSN|DOI|http|"
                   u"キィワード|キーワード|Abstract|Keywords", re.I)


def _pages(doc):
    d = os.path.join(OUT, doc, 'unified')
    if not os.path.isdir(d):
        return []
    out = []
    for f in sorted(os.listdir(d)):
        m = re.match(r'page_(\d+)\.json$', f)
        if not m:
            continue
        try:
            j = json.load(io.open(os.path.join(d, f), encoding='utf-8'))
        except Exception:
            continue
        blocks = []
        for u in (j.get('unified') or []):
            t = (u.get('main_text') or '').strip()
            if t:
                blocks.append({'type': u.get('type'), 'text': t,
                               'box': u.get('box') or [0, 0, 0, 0]})
        out.append((int(m.group(1)), blocks))
    return out


def recover(doc, out_root=None):
    """返回候选机构列表（未做最终去重则由 clean() 负责）。"""
    global OUT
    if out_root:
        OUT = out_root
    meta_fp = os.path.join(OUT, doc, 'metadata.json')
    if not os.path.isfile(meta_fp):
        return []
    meta = json.load(io.open(meta_fp, encoding='utf-8-sig'))
    if [a for a in (meta.get('affiliations') or []) if a]:
        return []
    t = meta.get('title')
    t = (t.get('value') if isinstance(t, dict) else t) or ''
    key = re.sub(r'\s+', '', t)[:16]
    pg = _pages(doc)
    if not pg:
        return []
    hit = None
    if key:
        for num, blocks in pg:
            if any(key in re.sub(r'\s+', '', b['text']) for b in blocks):
                hit = (num, blocks)
                break
    if not hit:
        return []
    num, blocks = hit
    # 题名块 y 坐标
    ty = None
    for b in blocks:
        if key and key in re.sub(r'\s+', '', b['text']):
            ty = b['box'][1]
            break
    BAD = re.compile(u"抄録|Abstract:|はじめに|背景|目的|方法|結果|考察|図\\s*\\d|Table|Fig\\.", re.I)
    cands = []
    for b in blocks:
        t2 = re.sub(r'\s+', ' ', b['text']).strip()
        if not t2 or len(t2) > 160 or NOISE.search(t2) or BAD.search(t2):
            continue
        if JOURNALISH.search(t2) or (key and key in re.sub(r'\s+', '', t2)):
            continue
        if not ORG.search(t2):
            continue
        if ty is not None and b['type'] != 'Footnote':
            y = b['box'][1]
            if not (ty - 40 <= y <= ty + 420):
                continue
        # 只接受三种形态，避免把正文句子当机构
        marked = re.match(u"^[¹²³⁴⁵⁶⁷⁸⁹⁰\\*※†‡]\\s*", t2)
        short_org = len(t2) <= 40 and not re.search(u"[。．]|です|ます|した|する", t2)
        aff_hint = bool(re.search(u"所属|Affiliation|Corresponding|連絡先", t2, re.I))
        if not (marked or short_org or aff_hint):
            continue
        s = re.sub(u"^[¹²³⁴⁵⁶⁷⁸⁹⁰\\*※†‡①②③④⑤⑥⑦⑧⑨⑩]+\\s*", "", t2)
        s = re.sub(u"^[①-⑳\\d]{1,2}\\s*[.、)）]\\s*", "", s)
        s = strip_author_prefix(s)
        s = fix_paren(s)
        if 4 <= len(s) <= 120:
            cands.append(s)
    return clean(cands)


def org_on_title_page(doc, out_root=None):
    """题名页是否存在任何机构词（判断「源缺失」还是「粘连」）。"""
    global OUT
    if out_root:
        OUT = out_root
    meta_fp = os.path.join(OUT, doc, 'metadata.json')
    if not os.path.isfile(meta_fp):
        return False
    try:
        meta = json.load(io.open(meta_fp, encoding='utf-8-sig'))
    except Exception:
        return False
    t = meta.get('title')
    t = (t.get('value') if isinstance(t, dict) else t) or ''
    key = re.sub(r'\s+', '', t)[:16]
    pg = _pages(doc)
    if not pg:
        return False
    target = None
    if key:
        for num, blocks in pg:
            if any(key in re.sub(r'\s+', '', b['text']) for b in blocks):
                target = blocks
                break
    if target is None and pg:
        target = pg[0][1]
    for b in target or []:
        if ORG.search(b['text']):
            return True
    return False


if __name__ == '__main__':
    import sys
    for d in sys.argv[1:]:
        print(d, '->', json.dumps(recover(d), ensure_ascii=False))
