# -*- coding: utf-8 -*-
"""期刊 FP 归因: 38 个 FP 的来源/名称形态, 与 gold present 同形态的对照(只读)。"""
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
MEET = re.compile(u"講演概要集|発表要旨集|要旨集|予稿集|発表論文集|大会論文集|講演要旨|"
                  u"発表データベース|発表概要集|学術年会|大会研究発表|全国研究発表大会|講演論文集|大会講演")


def zroot(z):
    return os.path.join(ROOT, "out" if z == "A" else os.path.join("zones", "zone_b", "out"))


def val(m, k):
    v = m.get(k)
    return v.get("value") if isinstance(v, dict) else v


def main():
    g = json.load(io.open(os.path.join(ROOT, "coordination/eval/eval16_gold.json"), encoding="utf-8"))
    from collections import Counter
    c = Counter()
    for d in g["docs"]:
        mp = os.path.join(zroot(d["zone"]), d["doc"], "metadata.json")
        if not os.path.isfile(mp):
            continue
        m = json.load(io.open(mp, encoding="utf-8"))
        j = val(m, "journal")
        if not j:
            continue
        src = ((m.get("journal") or {}).get("confidence") or {}).get("source") \
            if isinstance(m.get("journal"), dict) else None
        pres = "P" if (d.get("presence") or {}).get("期刊") == "present" else "A"
        c[(pres, src, bool(MEET.search(j)))] += 1
    for k in sorted(c):
        print("%s %-22s %-6s %d" % (k[0], k[1], "MEET" if k[2] else "-", c[k]))
    print("\nA/jstage_code/MEET = 本任务要清的 FP；P/jstage_code/MEET = 同形态却被判正确的篇")


if __name__ == "__main__":
    main()
