# -*- coding: utf-8 -*-
"""机构清洗候选 v4: 只做「作者名/职称/联络前缀」这类高精度剥离, 不碰地址与英译。"""
import io
import json
import os
import re
import sys

ROOT = r"D:\处理工具\2\multidoc-ocr-compare-main"
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
from eval_16class import fold, load_pred, elements  # noqa: E402

TITLE = (u"教授|准教授|講師|助教|教頭|校長|院長|副院長|部長|課長|室長|主任研究員|研究員|"
         u"技師|医師|工学修士|農学修士|理学修士|工学博士|農学博士|理学博士|博士|修士|学士|"
         u"工修|理修|農修|正会員|学生会員|非会員|会員")
TITLE_TAIL = re.compile(u"\\s*(?:%s)(?:\\s*[（(][^（()）]{0,30}[)）])?[。．.]?$" % TITLE)
LEAD_NOISE = re.compile(u"^(?:著者連絡先|連絡先|論文別刷請求先|別刷請求先|Corresponding author)\\s*[:：]?\\s*")


def _nm(s):
    return re.sub(u"[\\s\u3000]", "", s or "")


def strip_title_tail(s):
    for _ in range(3):
        s2 = TITLE_TAIL.sub("", s).strip(" 　,，、;；")
        if s2 == s:
            break
        s = s2
    return s


def strip_author(s, names):
    """前/后剥作者名: 尾 token 与作者名后缀相同时剥, 头 token 同前。"""
    toks = s.split()
    changed = False
    while len(toks) > 1:
        last = _nm(toks[-1])
        if any(n and (n == last or (len(last) >= 2 and n.endswith(last))) for n in names):
            toks.pop()
            changed = True
            continue
        break
    while toks:
        first = _nm(toks[0])
        if any(n and (n == first or (len(first) >= 2 and n.startswith(first))) for n in names):
            toks.pop(0)
            changed = True
            continue
        break
    if not toks:
        return s
    return " ".join(toks) if changed else s


def strip_lead_noise(s):
    s2 = LEAD_NOISE.sub("", s).strip()
    # '著者連絡先：森田純二，木村内科・呼吸器科医院' 形态: 前缀是「标签 + 人名 + 逗号」
    m = re.match(u"^(?:著者連絡先|連絡先|別刷請求先)\\s*[:：]?\\s*[^,，]{1,12}[,，]\\s*", s2)
    if m:
        s2 = s2[m.end():]
    return s2


def clean(s, names, rules=("author", "title", "lead")):
    if not s:
        return s
    out = s
    if "lead" in rules:
        out = strip_lead_noise(out)
    if "title" in rules:
        out = strip_title_tail(out)
    if "author" in rules:
        out = strip_author(out, names)
        out = strip_title_tail(out)
    return out.strip(" 　,，、;；.。")


def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"), encoding="utf-8"))
    rows = []
    for d in gold.get("docs") or []:
        if (d.get("presence") or {}).get("机构") != "present":
            continue
        m, _ = load_pred(d.get("zone"), d.get("doc"))
        if m is None:
            continue
        pv = elements(m.get("affiliations"), True)
        if not pv:
            continue
        gv = elements(d.get("affiliations_normalized") or d.get("affiliations"), True)
        names = [_nm(a.get("name")) for a in (m.get("authors") or [])]
        rows.append((d["doc"], gv, pv, names))
    n = len(rows)
    for rules in ((), ("author",), ("title",), ("lead",), ("author", "title"), ("author", "title", "lead")):
        ok = 0
        gain, loss = [], []
        for doc, gv, pv, names in rows:
            nv = [x for x in (clean(x, names, rules) for x in pv) if x]
            before = sorted(fold(x) for x in gv) == sorted(fold(x) for x in pv)
            after = sorted(fold(x) for x in gv) == sorted(fold(x) for x in nv)
            ok += after
            gain += [doc] if (after and not before) else []
            loss += [doc] if (before and not after) else []
        print("%-26s ok=%3d (%.1f%%)  +%3d / -%3d" % ("+".join(rules) or "(none)", ok, 100.0 * ok / n, len(gain), len(loss)))
        if rules == ("author", "title", "lead"):
            print("   loss:", loss[:12])


if __name__ == "__main__":
    main()
