# -*- coding: utf-8 -*-
"""机构值级规则模拟: 把候选清洗逐条作用在存量 affiliations 上, 报值级/翻转/正负收益。"""
import io
import json
import os
import re
import sys

ROOT = r"D:\处理工具\2\multidoc-ocr-compare-main"
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
from eval_16class import fold, load_pred, elements  # noqa: E402

ADDR_TAIL = [
    re.compile(u"\\s*[（(]\\s*〒[^（()）]{0,120}[)）]\\s*$"),
    re.compile(u"\\s*〒\\s*\\d{3}[-－]?\\d{4}.*$"),
    re.compile(u"\\s*[（(]?〓\\s*\\d{3}[-－]?\\d{4}.*$"),
    re.compile(u"[，,]\\s*[^，,]{0,12}?[市町村区][^，,]{0,20}?\\d{3}[-－]\\d{2,4}\\s*$"),
    re.compile(u"\\s*\\d{3}[-－]\\d{4}\\s*$"),
]
CONTACT = re.compile(u"\\s*(?:Tel|TEL|Fax|FAX|E-?mail|Email)\\s*[:：].*$")
ROLE_TAIL = re.compile(
    u"\\s+(?:教頭|校長|教授|准教授|講師|助教|主任研究員|研究員|技師|医師|部長|課長|室長|"
    u"工学修士|農学修士|理学修士|博士（[^）]{1,10}）|修士（[^）]{1,10}）|学生会員|正会員|非会員|"
    u"Member|Fellow)(?:\\s*[、,，].*)?$")


def strip_contact(s):
    return CONTACT.sub("", s).strip(" ,，、;；")


def strip_addr(s):
    for pat in ADDR_TAIL:
        s2 = pat.sub("", s).strip(" ,，、;；")
        if s2 != s:
            s = s2
    return s


def strip_role_tail(s):
    s2 = ROLE_TAIL.sub("", s).strip(" ,，、;；")
    return s2


def strip_author_tail(s, names):
    toks = s.split()
    while len(toks) > 1:
        last = re.sub(u"[\\s\u3000]", "", toks[-1])
        if any(n and (n == last or (len(last) >= 2 and n.endswith(last))) for n in names):
            toks.pop()
            continue
        break
    return " ".join(toks)


def strip_author_head(s, names):
    for n in names:
        if not n:
            continue
        m = re.match(u"^%s\\s*[,，、]\\s*" % re.escape(n), s)
        if m:
            return s[m.end():]
    # 通用: 'Atsushi Yoshida, ' 形(拉丁姓名 + 逗号)
    return re.sub(u"^[A-Z][a-z]+\\s+[A-Z][A-Za-z'\\-]+\\s*[,，]\\s*", "", s)


def strip_bilingual(s):
    """日文机构后面跟同义英文时, 只有日文是本体(00141 '東京農工大学 Tokyo University of …')。"""
    m = re.match(u"^([^A-Za-z]*[一-鿿々〆ァ-ヶー][^A-Za-z]*?)\\s+([A-Z][A-Za-z].*)$", s)
    if m and re.search(u"[一-鿿々〆]", m.group(1)) and len(m.group(2)) >= 12:
        return m.group(1).strip(" ,，、;；")
    # 反向: 英文在前, 日文在后('Faculty of …, 東京農工大学')
    m2 = re.match(u"^([A-Za-z][^一-鿿々〆ァ-ヶ]*?)\\s*[,，]\\s*([^A-Za-z]*[一-鿿々〆ァ-ヶ].*)$", s)
    if m2 and len(m2.group(2)) >= 4 and len(m2.group(1)) >= 12:
        return m2.group(2).strip(" ,，、;；")
    return s


def clean(s, names, rules):
    out = s
    if "contact" in rules:
        out = strip_contact(out)
    if "role" in rules:
        out = strip_role_tail(out)
    if "author" in rules:
        out = strip_author_head(out, names)
        out = strip_author_tail(out, names)
    if "addr" in rules:
        out = strip_addr(out)
    if "bilingual" in rules:
        out = strip_bilingual(out)
    return out.strip(" ,，、;；.。")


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
        names = [re.sub(u"[\\s\u3000]", "", a.get("name") or "") for a in (m.get("authors") or [])]
        rows.append((d["doc"], gv, pv, names))

    n = len(rows)
    for rules in ((), ("contact",), ("role",), ("author",), ("addr",), ("bilingual",),
                  ("contact", "role", "author"), ("contact", "role", "author", "bilingual"),
                  ("contact", "role", "author", "addr", "bilingual")):
        ok = f2f = f2o = 0
        for doc, gv, pv, names in rows:
            nv = [clean(x, names, rules) for x in pv]
            nv = [x for x in nv if x]
            before = sorted(fold(x) for x in gv) == sorted(fold(x) for x in pv)
            after = sorted(fold(x) for x in gv) == sorted(fold(x) for x in nv)
            ok += after
            if before and not after:
                f2f += 1
            if not before and after:
                f2o += 1
        print("%-58s ok=%3d (%.1f%%)  +%3d / -%3d" % ("+".join(rules) or "(none)", ok,
                                                     100.0 * ok / n, f2o, f2f))


if __name__ == "__main__":
    main()
