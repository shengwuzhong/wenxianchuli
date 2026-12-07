# -*- coding: utf-8 -*-
"""生成 V2 计划的 WB 输入清单（确定性）。

refs_zero_targets.csv   references=0 且 gold present 的篇
title_wrong_targets.csv 标题 present 但值错（严格口径）的篇，附 gold/pred 对照
author_affil_targets.csv 作者/机构 present 但值错的篇（各 40）
"""
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
import direct_accuracy as da  # noqa: E402

OUT = os.path.join(ROOT, "coordination", "eval", "tasks_inputs")


def main():
    os.makedirs(OUT, exist_ok=True)
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"), encoding="utf-8"))
    ref0, title_bad, author_bad, affil_bad = [], [], [], []
    for d in gold.get("docs") or []:
        doc, zone = d["doc"], d["zone"]
        fp = os.path.join(da.ROOTS[zone], doc, "metadata.json")
        if not os.path.isfile(fp):
            continue
        meta = json.load(io.open(fp, encoding="utf-8"))
        pres = d.get("presence") or {}
        if pres.get("参考文献") == "present" and not (da.val(meta, "references") or []):
            ref0.append((doc, zone))
        for cls, gfield, pfield, bucket in (
                ("标题", "title", "title", title_bad),
                ("作者", "authors", "authors", author_bad),
                ("机构", "affiliations", "affiliations", affil_bad)):
            if pres.get(cls) != "present":
                continue
            gv, pv = d.get(gfield), da.val(meta, pfield)
            if da.els(pv) and not da.same(cls, gv, pv):
                bucket.append((doc, zone, str(gv)[:120].replace("\n", " ").replace(",", "，"),
                               str(pv)[:120].replace("\n", " ").replace(",", "，")))

    def w(name, header, rows):
        with io.open(os.path.join(OUT, name), "w", encoding="utf-8", newline="\n") as f:
            f.write(header + "\n")
            for r in rows:
                f.write(",".join(str(x) for x in r) + "\n")
        print("  %-34s %d 行" % (name, len(rows)))

    w("refs_zero_targets.csv", "doc,zone", ref0)
    w("title_wrong_targets.csv", "doc,zone,gold,pred", title_bad)
    w("author_affil_targets.csv", "class,doc,zone,gold,pred",
      [("作者",) + r for r in author_bad[:40]] + [("机构",) + r for r in affil_bad[:40]])


if __name__ == "__main__":
    main()
