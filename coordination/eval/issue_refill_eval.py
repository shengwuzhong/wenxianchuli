# -*- coding: utf-8 -*-
"""期号定点补全评估：只在 issue 为空时，从页眉/首页上半部的卷期格式补。

不用文件名/doc id（那属字典回填，不计入 OCR 能力）。
"""
import io
import json
import os
import re
import sys

ROOT = os.path.abspath(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
import direct_accuracy as da  # noqa: E402

_PATS = (
    re.compile(u"第?\\s*\\d{1,3}\\s*[巻卷]\\s*第?\\s*(\\d{1,3})\\s*[号號]"),          # 33巻1号
    re.compile(u"(?:Vol\\.?|VOL\\.?)\\s*\\d{1,3}\\s*[,，]?\\s*(?:No\\.?|NO\\.?)\\s*(\\d{1,3})"),
    re.compile(u"\\b\\d{1,3}\\s*[（(]\\s*(\\d{1,3})\\s*[）)]\\s*[:：]"),                # 48(4):
    re.compile(u"(?:^|[^0-9])(?:19|20)\\d{2}\\s*[年.]\\s*(\\d{1,2})\\s*月"),            # 2021年3月
)


def candidate_issue(dd):
    fp = os.path.join(dd, "unified", "page_0.json")
    if not os.path.isfile(fp):
        return None
    try:
        j = json.load(io.open(fp, encoding="utf-8"))
    except Exception:
        return None
    page_h = float(j.get("h") or 1.0) or 1.0
    for b in sorted(j.get("unified") or [], key=lambda x: (x.get("box") or [0, 0])[1]):
        t = (b.get("main_text") or "").strip()
        if not t:
            continue
        try:
            y0 = float((b.get("box") or [0, 0, 0, 0])[1])
        except Exception:
            y0 = 0.0
        if b.get("type") != "Page-header" and y0 / page_h > 0.45:
            continue
        for rx in _PATS:
            m = rx.search(t)
            if m:
                v = m.group(1)
                if v.isdigit() and 1 <= int(v) <= 24:
                    return v
    return None


def evaluate():
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"), encoding="utf-8"))
    b = a = n = filled = 0
    gained, lost = [], []
    for d in gold.get("docs") or []:
        if (d.get("presence") or {}).get("期") != "present":
            continue
        gv = d.get("issue")
        if not da.els(gv):
            continue
        dd = os.path.join(da.ROOTS[d["zone"]], d["doc"])
        fp = os.path.join(dd, "metadata.json")
        if not os.path.isfile(fp):
            continue
        meta = json.load(io.open(fp, encoding="utf-8"))
        old = da.val(meta, "issue")
        new = old
        if not str(old or "").strip():
            v = candidate_issue(dd)
            if v:
                new = v
                filled += 1
        n += 1
        bo, ao = da.same("期", gv, old), da.same("期", gv, new)
        b += bo
        a += ao
        if not bo and ao:
            gained.append(d["doc"])
        elif bo and not ao:
            lost.append(d["doc"])
    print("期补全: 分母 %d | 正确 %d -> %d | 补 %d 篇" % (n, b, a, filled))
    print("  由错变对 %d: %s" % (len(gained), ", ".join(gained[:8])))
    print("  由对变错 %d: %s" % (len(lost), ", ".join(lost[:8])))


if __name__ == "__main__":
    evaluate()
