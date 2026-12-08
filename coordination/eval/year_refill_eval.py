# -*- coding: utf-8 -*-
"""出版年定点补全评估：只在存量为空时，从页眉/题名区文本补年份。"""
import io
import json
import os
import re
import sys

ROOT = os.path.abspath(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
import direct_accuracy as da  # noqa: E402

_YEAR = re.compile(u"(?<![0-9])((?:19|20)\\d{2})(?![0-9])")


def candidate_year(dd):
    fp = os.path.join(dd, "unified", "page_0.json")
    if not os.path.isfile(fp):
        return None
    try:
        j = json.load(io.open(fp, encoding="utf-8"))
    except Exception:
        return None
    page_h = float(j.get("h") or 1.0) or 1.0
    cands = []
    for b in (j.get("unified") or []):
        t = (b.get("main_text") or "").strip()
        if not t:
            continue
        try:
            y0 = float((b.get("box") or [0, 0, 0, 0])[1])
        except Exception:
            y0 = 0.0
        typ = b.get("type")
        if typ == "Page-header":
            cands.extend(_YEAR.findall(t))
        elif y0 / page_h <= 0.45:
            cands.extend(_YEAR.findall(t))
    if not cands:
        return None
    # 取出现次数最多的年份（页眉/题名区里重复出现的最可能是出版年）
    from collections import Counter
    c = Counter(cands)
    y = c.most_common(1)[0][0]
    return y if 1900 <= int(y) <= 2030 else None


def evaluate():
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"), encoding="utf-8"))
    b = a = n = filled = 0
    gained, lost = [], []
    for d in gold.get("docs") or []:
        if (d.get("presence") or {}).get("出版年") != "present":
            continue
        gv = d.get("year")
        if not da.els(gv):
            continue
        dd = os.path.join(da.ROOTS[d["zone"]], d["doc"])
        fp = os.path.join(dd, "metadata.json")
        if not os.path.isfile(fp):
            continue
        meta = json.load(io.open(fp, encoding="utf-8"))
        old = da.val(meta, "year")
        new = old
        if not (str(old or "").strip()):
            y = candidate_year(dd)
            if y:
                new = y
                filled += 1
        n += 1
        bo, ao = da.same("出版年", gv, old), da.same("出版年", gv, new)
        b += bo
        a += ao
        if not bo and ao:
            gained.append(d["doc"])
        elif bo and not ao:
            lost.append(d["doc"])
    print("出版年补全: 分母 %d | 正确 %d -> %d | 补 %d 篇" % (n, b, a, filled))
    print("  由错变对 %d: %s" % (len(gained), ", ".join(gained[:8])))
    print("  由对变错 %d: %s" % (len(lost), ", ".join(lost[:8])))


if __name__ == "__main__":
    evaluate()
