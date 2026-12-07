# -*- coding: utf-8 -*-
"""T-20261207-REF-ZERO-19: 文献区块级 dump（只读）。

每篇打印：ref 区来源（in_ref / 标题兜底 / 无）、区内块数、每块的 uid/type/字数/首 90 字，
用于人工判定「条目在块内被内联拼接」还是「区内根本没条目」。
"""
import csv
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, ROOT)

RE_HEAD = re.compile(u"^(?:参\\s*考\\s*文\\s*[献獻]|引\\s*用\\s*文\\s*[献獻]|文\\s*[献獻]|"
                     u"References?|REFERENCES|Bibliography|Literatures?)\\s*[:：]?\\s*$")
CONTENT = ("Text", "Footnote", "List-item", "Section-header")


def load(doc, zone):
    base = os.path.join(ROOT, "out") if zone == "A" else os.path.join(ROOT, "zones", "zone_b", "out")
    udir = os.path.join(base, doc, "unified")
    pages = sorted(int(m.group(1)) for m in (re.match(r"page_(\d+)\.json$", n) for n in os.listdir(udir)) if m)
    return {p: json.load(io.open(os.path.join(udir, "page_%d.json" % p), encoding="utf-8")) for p in pages}, pages


def region(pdata, pages):
    ref = [p for p in pages if pdata[p].get("in_ref")]
    if ref:
        return ref, "in_ref"
    last = None
    for p in pages:
        for u in pdata[p]["unified"]:
            if u["type"] not in ("Section-header", "Page-header", "Text"):
                continue
            first = re.sub(u"^[#>*\\-\\s　]+", "", (u["main_text"] or "").split("\n")[0]).strip()
            if RE_HEAD.match(first):
                last = p
    if last is not None:
        return list(range(last, max(pages) + 1)), "标题兜底"
    return [], "无"


def main():
    targets = list(csv.DictReader(io.open(os.path.join(ROOT, "coordination", "eval", "tasks_inputs",
                                                       "refs_zero_targets.csv"), encoding="utf-8-sig")))
    only = sys.argv[1:] or None
    for r in targets:
        doc, zone = r["doc"].strip(), r["zone"].strip()
        if only and doc not in only:
            continue
        pdata, pages = load(doc, zone)
        reg, src = region(pdata, pages)
        print("#### %s [%s] pages=%d ref区=%s (%s)" % (doc, zone, len(pages), reg, src))
        n = 0
        for p in reg:
            for u in pdata[p]["unified"]:
                if u["type"] not in CONTENT:
                    continue
                t = (u["main_text"] or "").strip()
                if not t:
                    continue
                n += 1
                print("   p%-2d %-7s %-15s %5d字 nl=%-2d %s" % (
                    p + 1, u["uid"], u["type"], len(t), t.count("\n"),
                    t.replace("\n", " ⏎ ")[:100]))
        if n == 0:
            print("   (区内无正文块)")
        print()


if __name__ == "__main__":
    main()
