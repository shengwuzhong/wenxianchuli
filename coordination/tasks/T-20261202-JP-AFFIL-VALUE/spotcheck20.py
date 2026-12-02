# -*- coding: utf-8 -*-
"""20 篇人工抽检(机构): 原值 / 现值 / 被删或被截的原文出处行。"""
import io
import json
import os
import re
import sys

ROOT = r"D:\处理工具\2\multidoc-ocr-compare-main"
sys.path.insert(0, ROOT)
from metapy.common import _fold   # noqa: E402

BK = os.path.join(ROOT, "coordination", "backups", "T-20261202-JP-AFFIL-VALUE", "MANIFEST.json")
ZONES = {"A": os.path.join(ROOT, "out"), "B": os.path.join(ROOT, "zones", "zone_b", "out")}


def main():
    man = json.load(io.open(BK, encoding="utf-8"))
    docs = man["files"]
    step = max(1, len(docs) // 20)
    pick = docs[::step][:20]
    md = ["# 机构回刷 20 篇人工抽检（T-20261202-JP-AFFIL-VALUE）", ""]
    for i, x in enumerate(pick, 1):
        zone, doc = x["zone"], x["doc"]
        bdir = os.path.join(ROOT, "coordination", "backups", "T-20261202-JP-AFFIL-VALUE", zone, doc)
        old = json.load(io.open(os.path.join(bdir, "metadata.json"), encoding="utf-8"))
        cur = json.load(io.open(os.path.join(ZONES[zone], doc, "metadata.json"), encoding="utf-8"))
        before = [a if isinstance(a, str) else str(a) for a in (old.get("affiliations") or [])]
        after = [a if isinstance(a, str) else str(a) for a in (cur.get("affiliations") or [])]
        gone = [a for a in before if a not in after]
        # 截断的: after 里新出现的串, 且它是某个**已被删除**的 before 串的前缀
        trunc = []
        for b in after:
            if b in before:
                continue
            for a in gone:
                if _fold(b) and _fold(a).startswith(_fold(b)) and _fold(a) != _fold(b):
                    trunc.append((a, b))
                    break
        p0 = os.path.join(ZONES[zone], doc, "unified", "page_0.json")
        lines = []
        if os.path.isfile(p0):
            j = json.load(io.open(p0, encoding="utf-8"))
            for u in j.get("unified") or []:
                lines.extend(l.strip() for l in (u.get("main_text") or "").split("\n"))
        md.append("## %d. %s `%s`" % (i, doc, zone))
        for a in gone:
            hit = [l for l in lines if _fold(a) and _fold(a)[:20] in _fold(l)]
            md.append("- 删 `%s`  ← 原文：`%s`" % (a[:90], (hit[0][:90] if hit else "(首页无同串行)")))
        for a, b in trunc:
            md.append("- 截 `%s` → `%s`" % (a[:90], b[:90]))
        if not gone and not trunc:
            md.append("- （仅去重/无可见变化）")
        md.append("")
    p = os.path.join(ROOT, "coordination", "tasks", "T-20261202-JP-AFFIL-VALUE", "spotcheck20.md")
    io.open(p, "w", encoding="utf-8", newline="\n").write("\n".join(md))
    print("→", p, len(pick), "篇")


if __name__ == "__main__":
    main()
