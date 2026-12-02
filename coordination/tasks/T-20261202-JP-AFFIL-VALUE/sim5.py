# -*- coding: utf-8 -*-
"""机构清洗候选 v5: 组合「无头词剔除 + 作者名剥除 + 职称剥除 + 同义英译截断」。"""
import io
import json
import os
import re
import sys

ROOT = r"D:\处理工具\2\multidoc-ocr-compare-main"
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
from eval_16class import fold, load_pred, elements  # noqa: E402

HEAD = re.compile(
    u"大学|大学院|研究科|研究院|研究所|研究センター|研究部門|研究施設|学部|学科|学系|学域|学校|"
    u"高等専門学校|高専|専攻|課程|センター|機構|株式会社|有限会社|会社|事業所|事業部|工場|"
    u"病院|クリニック|医院|財団|法人|協会|学会|研究室|施設|実験所|部門|部|課|室|局|庁|省|署|"
    u"校|園|館|所|院|グループ|ユニット|チーム|ラボ|大[理工程医]|大$|"
    u"ミュージアム|美術館|図書館|博物館|資料館|事務所|ジャパン|銀行|新聞社|放送|鉄道|電機|製作所|工業|"
    u"University|College|Institute|Laborator|Department|Dept|Faculty|School|Center|Centre|"
    u"Hospital|Corporation|Corp|Inc|Ltd|Co\\.|Agency|Organization|Foundation|Academy|"
    u"JASRI|RIKEN|NIMS|AIST|JAXA|NICT|SPring", re.I)
TITLE = (u"教授|准教授|講師|助教|教頭|校長|院長|副院長|部長|課長|室長|主任研究員|研究員|技師|医師|"
         u"工学修士|農学修士|理学修士|工学博士|農学博士|理学博士|博士|修士|学士|工修|理修|農修|"
         u"正会員|学生会員|非会員|会員|Member|Fellow")
TITLE_TAIL = re.compile(u"\\s*(?:%s)(?:\\s*[（(][^（()）]{0,30}[)）])?[。．.,，]?$" % TITLE)
# 纯人名条目: 'A, B' / 'A、B' 且每段都是 2-4 段拉丁名或 1-2 段 CJK 名
LAT_NAME_ROW = re.compile(u"^(?:[A-Z][A-Za-z'\\-]+(?:\\s+[A-Z][A-Za-z'\\-]+)?)(?:\\s*[,，、]\\s*"
                          u"[A-Z][A-Za-z'\\-]+(?:\\s+[A-Z][A-Za-z'\\-]+)?)+$")


def _nm(s):
    return re.sub(u"[\\s\u3000]", "", s or "")


def drop_no_head(x):
    return bool(HEAD.search(x)) and not LAT_NAME_ROW.match(x.strip())


def strip_title(s):
    for _ in range(3):
        s2 = TITLE_TAIL.sub("", s).strip(" 　,，、;；")
        if s2 == s:
            break
        s = s2
    return s


def strip_author(s, names):
    toks = s.split()
    changed = False
    while len(toks) > 1:
        last = _nm(toks[-1])
        if any(n and (n == last or (len(last) >= 2 and n.endswith(last))) for n in names):
            toks.pop(); changed = True; continue
        break
    while toks:
        first = _nm(toks[0])
        if any(n and (n == first or (len(first) >= 2 and n.startswith(first))) for n in names):
            toks.pop(0); changed = True; continue
        break
    return " ".join(toks) if (changed and toks) else s


def cut_bilingual(s):
    m = re.search(u"[一-鿿々〆ァ-ヶー][)）]?\\s*[,，]?\\s*([A-Z][A-Za-z].{11,})$", s)
    if m:
        pre = s[:m.start(1)].strip(" 　,，、・.。")
        if re.search(u"[一-鿿々〆]", pre):
            return pre
    return s


def clean(s, names, rules):
    if not s:
        return s
    if "head" in rules and not drop_no_head(s):
        return ""
    out = s
    if "bilingual" in rules:
        out = cut_bilingual(out)
    if "author" in rules:
        out = strip_author(out, names)
    if "title" in rules:
        out = strip_title(out)
    if "author" in rules:
        out = strip_author(out, names)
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
    for rules in ((), ("head",), ("bilingual",), ("author",), ("title",),
                  ("head", "bilingual"), ("head", "author"), ("head", "bilingual", "author"),
                  ("head", "bilingual", "author", "title")):
        ok = 0
        gain, loss = [], []
        for doc, gv, pv, names in rows:
            nv = [x for x in (clean(x, names, rules) for x in pv) if x]
            b = sorted(fold(x) for x in gv) == sorted(fold(x) for x in pv)
            a = sorted(fold(x) for x in gv) == sorted(fold(x) for x in nv) and bool(nv)
            ok += a
            gain += [doc] if (a and not b) else []
            loss += [doc] if (b and not a) else []
        print("%-32s ok=%3d (%.1f%%)  +%3d / -%3d" % ("+".join(rules) or "(none)", ok, 100.0 * ok / n, len(gain), len(loss)))
        if rules == ("head", "bilingual", "author", "title"):
            print("   loss:", loss[:10])


if __name__ == "__main__":
    main()
