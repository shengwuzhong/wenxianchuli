# -*- coding: utf-8 -*-
"""机构清洗候选 v2: 以「最后一个机构头词之后的东西都是尾巴」为主规则, 逐条量收益。"""
import io
import json
import os
import re
import sys

ROOT = r"D:\处理工具\2\multidoc-ocr-compare-main"
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
from eval_16class import fold, load_pred, elements  # noqa: E402

HEAD = (u"大学院|大学|研究科|研究院|研究所|研究センター|研究部門|学部|学科|学系|学域|学校|"
        u"高等専門学校|高専|専攻|課程|センター|機構|株式会社|有限会社|会社|事業所|事業部|"
        u"工場|病院|クリニック|医院|財団|法人|協会|学会|研究所|研究室|研究施設|施設|実験所|"
        u"部門|部|課|室|局|庁|省|署|校|園|館|所|院|グループ|ユニット|チーム|ラボ|"
        u"University|College|Institute|Laborator|Department|Dept\\.?|School|Faculty|Center|Centre|"
        u"Hospital|Corporation|Corp\\.?|Inc\\.?|Ltd\\.?|Co\\.?|Agency|Organization|Foundation|Academy")
HEAD_RE = re.compile(u"(?:%s)" % HEAD)
ADDR = re.compile(u"〒|〓|\\d{3}[-－]\\d{4}|丁目|番地|\\d+[-－]\\d+[-－]\\d+")
DEGREE = re.compile(u"修士|博士|学士|工修|理修|農修|医博|工博|正会員|学生会員|非会員|会員")


def cut_tail_by_head(s):
    """最后一个机构头词之后如果还有内容, 砍掉。"""
    last = None
    for m in HEAD_RE.finditer(s):
        last = m
    if not last:
        return s
    tail = s[last.end():]
    if not tail.strip(" 　,，、・.。"):
        return s
    # 尾段只是标点/括号注 → 保留到 head 为止
    return s[:last.end()].strip(" 　,，、・.。")


def cut_at_addr(s):
    m = ADDR.search(s)
    if m:
        return s[:m.start()].strip(" 　,，、・.。（(")
    return s


def cut_at_bilingual(s):
    m = re.search(u"[一-鿿々〆ァ-ヶー]\\s*[（(]?\\s*[A-Z][A-Za-z]", s)
    if m:
        # 只在拉丁段足够长(≥12 字母)时当同义英译
        rest = s[m.start():]
        if len(re.findall(u"[A-Za-z]", rest)) >= 12:
            return s[:m.start()].strip(" 　,，、・.。（(")
    return s


def clean(s, rules):
    if not s:
        return s
    cjk = bool(re.search(u"[一-鿿々〆ァ-ヶー]", s))
    out = s
    if "addr" in rules:
        out = cut_at_addr(out)
    if "bilingual" in rules:
        out = cut_at_bilingual(out)
    if "head" in rules:
        out = cut_tail_by_head(out)
    if "degree" in rules:
        out = cut_at_addr(DEGREE.sub("", out))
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
    for rules in ((), ("addr",), ("bilingual",), ("head",), ("addr", "bilingual"),
                  ("addr", "bilingual", "head"), ("addr", "bilingual", "head", "degree")):
        ok = f2o = f2f = 0
        for doc, gv, pv in rows:
            nv = [x for x in (clean(x, rules) for x in pv) if x]
            before = sorted(fold(x) for x in gv) == sorted(fold(x) for x in pv)
            after = sorted(fold(x) for x in gv) == sorted(fold(x) for x in nv)
            ok += after
            f2o += (not before and after)
            f2f += (before and not after)
        print("%-34s ok=%3d (%.1f%%)  +%3d / -%3d" % ("+".join(rules) or "(none)", ok, 100.0 * ok / n, f2o, f2f))


if __name__ == "__main__":
    main()
