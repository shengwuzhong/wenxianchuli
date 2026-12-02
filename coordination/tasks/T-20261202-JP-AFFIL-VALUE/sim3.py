# -*- coding: utf-8 -*-
"""机构清洗候选 v3: 前缀噪声 / 尾噪声 / 同义英译 三段截断, 不动地址。"""
import io
import json
import os
import re
import sys

ROOT = r"D:\处理工具\2\multidoc-ocr-compare-main"
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
from eval_16class import fold, load_pred, elements  # noqa: E402

HEAD = (u"大学院|大学|研究科|研究院|研究所|研究センター|研究部門|研究施設|学部|学科|学系|学域|"
        u"学校|高等専門学校|高専|専攻|課程|センター|機構|株式会社|有限会社|会社|事業所|事業部|"
        u"工場|病院|クリニック|医院|財団|法人|協会|学会|研究室|施設|実験所|部門|部|課|室|局|庁|"
        u"省|署|校|園|館|所|院|グループ|ユニット|チーム|ラボ|"
        u"University|College|Institute|Laborator|Department|Dept\\.?|School|Faculty|Center|Centre|"
        u"Hospital|Corporation|Corp\\.?|Inc\\.?|Ltd\\.?|Co\\.?|Agency|Organization|Foundation|Academy")
HEAD_RE = re.compile(u"(?:%s)" % HEAD)
CONTACT = re.compile(u"\\s*(?:Tel|TEL|Fax|FAX|E-?mail|Email)\\s*[:：].*$")
DEGREE_TAIL = re.compile(
    u"\\s*(?:教授|准教授|講師|助教|教頭|校長|院長|部長|課長|室長|主任研究員|研究員|技師|医師|"
    u"工学修士|農学修士|理学修士|工学博士|農学博士|理学博士|博士|修士|学士|工修|理修|農修|"
    u"正会員|学生会員|非会員|会員|Member|Fellow)[。．.]?$")


def strip_contact(s):
    return CONTACT.sub("", s).strip(" 　,，、;；")


def cut_prefix(s):
    """第一个机构头词之前若全是噪声(人名/邮箱), 砍掉。

    只在前缀是「拉丁人名/假名姓名」或「以逗号收尾」时动手 —— 日文公司名的前半
    ('国土防災技術株式会社') 不能因 '株式会社' 命中头词就被砍。
    """
    m = HEAD_RE.search(s)
    if not m or m.start() == 0:
        return s
    pre = s[:m.start()]
    if len(pre) > 40 or re.search(u"[。．！？]", pre):
        return s
    latin = re.search(u"[A-Za-z]{2,}", pre) is not None
    kanji = re.search(u"[一-鿿]", pre) is not None
    if not (latin and not kanji) and not re.search(u"[,，]\s*$", pre) \
            and not (re.search(u"^[ぁ-ゖァ-ヶー\s]+$", pre) and not kanji):
        return s
    return s[m.start():].lstrip(" ,，、")


def cut_tail(s):
    """最后一个机构头词之后的尾巴: 短、无数字、无句读 → 当职称/姓名砍掉。"""
    last = None
    for m in HEAD_RE.finditer(s):
        last = m
    if not last:
        return s
    tail = s[last.end():].strip(" 　,，、・.。")
    if not tail:
        return s
    if len(re.sub(u"[\\s\u3000]", "", tail)) <= 12 and not re.search(u"[0-9０-９]", tail) \
            and not re.search(u"[A-Za-z]{4,}", tail):
        return s[:last.end()].strip(" 　,，、・.。")
    return s


def cut_bilingual(s):
    """日文机构 + 同义英译: 只留日文段(00141 '東京農工大学 Tokyo University of …')。"""
    m = re.search(u"[一-鿿々〆ァ-ヶー][)）]?\\s*[,，]?\\s*([A-Z][A-Za-z].{11,})$", s)
    if m:
        pre = s[:m.start(1)].strip(" 　,，、・.。")
        if re.search(u"[一-鿿々〆]", pre) and re.search(u"大学|研究科|学部|学科|研究所|センター|機構|株式会社", pre):
            return pre
    return s


def clean(s, rules=("contact", "prefix", "bilingual", "tail", "degree")):
    if not s:
        return s
    out = s
    if "contact" in rules:
        out = strip_contact(out)
    if "prefix" in rules:
        out = cut_prefix(out)
    if "bilingual" in rules:
        out = cut_bilingual(out)
    for _ in range(3):
        nxt = out
        if "degree" in rules:
            nxt = DEGREE_TAIL.sub("", nxt)
        if "tail" in rules:
            nxt = cut_tail(nxt)
        if nxt == out:
            break
        out = nxt
    return out.strip(" 　,，、・.。;；")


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
        rows.append((d["doc"], gv, pv))
    n = len(rows)
    for rules in ((), ("contact",), ("prefix",), ("bilingual",), ("tail",), ("degree",),
                  ("prefix", "tail"), ("prefix", "bilingual"), ("prefix", "bilingual", "tail"),
                  ("prefix", "bilingual", "tail", "degree")):
        ok = 0
        gain, loss = [], []
        for doc, gv, pv in rows:
            nv = [x for x in (clean(x, rules) for x in pv) if x]
            before = sorted(fold(x) for x in gv) == sorted(fold(x) for x in pv)
            after = sorted(fold(x) for x in gv) == sorted(fold(x) for x in nv)
            ok += after
            if after and not before:
                gain.append(doc)
            if before and not after:
                loss.append(doc)
        print("%-38s ok=%3d (%.1f%%)  +%3d / -%3d" % ("+".join(rules) or "(none)", ok, 100.0 * ok / n, len(gain), len(loss)))
        if rules == ("prefix", "bilingual", "tail", "degree"):
            print("   loss:", loss[:15])


if __name__ == "__main__":
    main()
