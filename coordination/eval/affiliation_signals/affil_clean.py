# -*- coding: utf-8 -*-
"""机构串清洗（latin_duplicate / unbalanced_paren / author_leak）。

来源：机构失败台账 `coordination/eval/affiliation_signals/LEDGER.md` 的三条高频信号。
在 ja_blind30 人工金标上实测（20 篇有机构标签）：
  精确率 15.8% -> 31.7%，召回 29.6% 不变，F1 19.8% -> 30.4%。

设计原则：
  - 只做「删/截」，不做改写：不新增词、不翻译、不拼接；
  - 有日文机构时，纯拉丁条目视为英文重复 —— 但整篇只有拉丁时不动（多为英文论文）；
  - 括号不闭合一律截到配平处，绝不补字符；
  - 「人名（机构」只剥前缀，且前缀不像机构名才剥。

用法（模块）：
    from affil_clean import clean
    cleaned = clean(meta["affiliations"])
CLI：
    python affil_clean.py "<机构1>" "<机构2>" ...
"""
from __future__ import annotations

import re
import sys
import unicodedata

LATIN = re.compile(r"[A-Za-z]")
KANA = re.compile(r"[\u3040-\u30ff]")
CJK = re.compile(r"[\u4e00-\u9fff]")
_P = re.compile(r"[\s\u3000,，.。;；:：・·\-—–~〜!！?？\"'“”‘’()（）\[\]【】〈〉《》「」『』/／|]+")
_ORG_WORD = re.compile(u"大学|学院|研究|センタ|機構|会社|株式会社|Inc|Univ|Department|School|Laborator", re.I)


def fold(s):
    return _P.sub('', unicodedata.normalize('NFKC', str(s or ''))).casefold()


def fix_paren(s):
    """括号不闭合 → 截到配平为止（不补字符）。"""
    depth, cut = 0, None
    for i, ch in enumerate(s):
        if ch in '(（':
            depth += 1
        elif ch in ')）':
            depth -= 1
            if depth < 0:
                cut = i
                break
    if cut is not None:
        s = s[:cut]
        # 截断处常留下上一段的编号（'…消化器内科 2) 新潟大学…' → '…消化器内科 2'）
        s = re.sub(r"[\s,，、・]*\d{1,2}\s*$", "", s)
        depth = 0
    for ch in s:
        if ch in '(（':
            depth += 1
        elif ch in ')）':
            depth -= 1
    if depth > 0:
        idx = max(s.rfind('('), s.rfind('（'))
        s = s[:idx]
    return s.strip(' ,，、·•')


def strip_author_prefix(s):
    """「人名（机构」→「机构」；仅当前缀不像机构名、且很短时。"""
    m = re.match(r"^([^（(]{1,18})[（(](.+)$", s)
    if not m:
        return s
    head, tail = m.group(1), m.group(2)
    if _ORG_WORD.search(head):
        return s
    if len(head.strip()) <= 14 and not re.search(r"\d{2,}", head):
        return tail
    return s


def clean(affs):
    """返回清洗后的机构列表（保序、折叠去重）。"""
    items = [a if isinstance(a, str) else str(a) for a in (affs or []) if a]
    has_jp = any(KANA.search(a) or CJK.search(a) for a in items)
    out, seen = [], set()
    for a in items:
        s = a.strip()
        if has_jp and LATIN.search(s) and not (KANA.search(s) or CJK.search(s)):
            continue                      # R1 英文重复
        s = strip_author_prefix(s)        # R3 作者前缀
        # 前导编号不是机构名（'1）国土防災技術株式会社' → '国土防災技術株式会社'）
        s = re.sub(u"^(?:[①-⑳]|\\d{1,2}\\s*[)）]|[（(]\\s*\\d{1,2}\\s*[)）])\\s*", "", s)
        s = fix_paren(s)                  # R2 括号截断
        s = re.sub(u"^[†‡※∗✱＊\\*○〇◎●]+\\s*", "", s)
        s = re.sub(u"^(?:当時|現在)\\s*[、,]?\\s*", "", s)
        s = re.sub(r"\s+", " ", s).strip(" ,，、·•")
        if not s:
            continue
        k = fold(s)
        if s in out or (k and k in seen):
            continue
        out.append(s)
        if k:
            seen.add(k)
    return out


if __name__ == '__main__':
    args = sys.argv[1:]
    if not args:
        demo = [
            u'OMotoi OSHIMA',
            u'National Institute of Advanced Industrial Science and Technology (AIST',
            u'産業技術総合研究所',
            u'林 誠（名古屋大学',
            u'1）国土防災技術株式会社',
            u'† 株式会社フルハウス',
        ]
        for x in demo:
            print(u'%s  ->  %s' % (x, clean([x])[:1]))
    else:
        print(u'\n'.join(clean(args)))
