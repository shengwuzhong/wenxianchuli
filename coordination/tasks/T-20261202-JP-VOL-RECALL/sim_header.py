# -*- coding: utf-8 -*-
"""T-20261202-JP-VOL-RECALL：新增页眉形态（卷(期), 页码 / 年;卷(期):页 / 卷，页~页(年)…）的 P/R 模拟。

只对「结构行」(kind != text) 或看起来像刊头的行生效，pred 已有值不覆盖。
"""
import io
import json
import os
import re
import sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)

from metapy import issue as I  # noqa: E402

PP = r"(?:\d{1,4}|[A-Z]\d{1,3})"
MONTHS = ["January","February","March","April","May","June","July","August","September","October","November","December"]
# 每个模式: (名字, 正则, 卷组, 期组)
PATS = [
    ("V(I),pp", re.compile(r"(?<![\d.])(\d{1,3})\s*\(\s*(\d{1,3})\s*\)\s*[,，]\s*" + PP + r"\s*[-–~～]\s*" + PP), 1, 2),
    ("year;V(I):pp", re.compile(r"(?:19|20)\d{2}\s*;\s*(\d{1,3})\s*\(\s*(\d{1,3})\s*\)\s*:\s*\d"), 1, 2),
    ("V(I),year", re.compile(r"(?<![\d.])(\d{1,3})\s*\(\s*(\d{1,3})\s*\)\s*[,，]\s*(?:19|20)\d{2}"), 1, 2),
    ("year,V,pp", re.compile(r"(?:19|20)\d{2}\s*[,，]\s*(\d{1,3})\s*[,，]\s*" + PP + r"\s*[-–~～]\s*" + PP), 1, None),
    ("V,pp~pp(year)", re.compile(r"(?<![\d.])(\d{1,3})\s*[，,]\s*" + PP + r"\s*[～~\-–]\s*" + PP + r"\s*[（(]\s*(?:19|20)\d{2}"), 1, None),
    ("Volume N", re.compile(r"(?i)\bVolume\s*(\d{1,4})"), 1, None),
    ("Number N", re.compile(r"(?i)\bNumber\s*(\d{1,4})"), None, 1),
    ("Vol,Month", re.compile(r"(?i)\bVol\.?\s*\d{1,4}\s*[,，]\s*(January|February|March|April|May|June|July|August|September|October|November|December)"), None, 1),
    ("kanji pair", re.compile(u"第?\\s*(\\d{1,4})\\s*[巻卷]\\s*第?\\s*(\\d{1,4})\\s*号"), 1, 2),
    ("N月号", re.compile(u"(\\d{1,2})\\s*月号"), None, 1),
]


def val(m, k):
    v = m.get(k)
    return v.get("value") if isinstance(v, dict) else v


def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"),
                             encoding="utf-8"))
    rows = []
    for d in gold.get("docs") or []:
        zone, doc = d.get("zone"), d.get("doc")
        base = os.path.join(ROOT, "out" if zone == "A" else os.path.join("zones", "zone_b", "out"))
        mp = os.path.join(base, doc, "metadata.json")
        if not os.path.isfile(mp):
            continue
        m = json.load(io.open(mp, encoding="utf-8"))
        pages, pdata, source, _pv = I.collect_source(os.path.join(base, doc), m)
        vol_votes, iss_votes = Counter(), Counter()
        for row in source:
            s = row[2]
            kind = row[3] if len(row) > 3 else ""
            if len(I._fold(s)) > 130:
                continue
            hdr = kind != "text" or I._looks_like_hdr(s)
            for name, rx, gv, gi in PATS:
                if not hdr:
                    continue
                for mm in rx.finditer(s):
                    if gv:
                        v = int(mm.group(gv))
                        if 1 <= v <= 999:
                            vol_votes[v] += 1
                    if gi:
                        g = mm.group(gi)
                        if g.isdigit():
                            v = int(g)
                        else:
                            v = MONTHS.index(g) + 1 if g in MONTHS else 0
                        if 1 <= v <= 999:
                            iss_votes[v] += 1
        rows.append({"doc": doc, "zone": zone,
                     "old_vol": val(m, "volume"), "old_iss": val(m, "issue"),
                     "new_vol": vol_votes.most_common(1)[0][0] if vol_votes else None,
                     "new_iss": iss_votes.most_common(1)[0][0] if iss_votes else None,
                     "gold_vol": str(d.get("volume_normalized") or d.get("volume") or "").strip(),
                     "gold_iss": str(d.get("issue_normalized") or d.get("issue") or "").strip(),
                     "pres": d.get("presence") or {}})
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sim_header.json")
    with io.open(out, "w", encoding="utf-8") as fh:
        json.dump(rows, fh, ensure_ascii=False, indent=1)
    for kind, ok_key, nk, gk in (("volume", "old_vol", "new_vol", "gold_vol"),
                                 ("issue", "old_iss", "new_iss", "gold_iss")):
        pk = "卷" if kind == "volume" else "期"
        tp = fp = fn = ao = ab = 0
        for r in rows:
            old = r[ok_key]
            pred = old if old is not None else r[nk]
            g = r[gk]
            pos = r["pres"].get(pk) == "present" and bool(g)
            if pos and pred is not None:
                tp += 1
                if old is None:
                    ao += 1
            elif pos:
                fn += 1
            elif pred is not None:
                fp += 1
                if old is None:
                    ab += 1
        P = tp / (tp + fp) if tp + fp else 0
        R = tp / (tp + fn) if tp + fn else 0
        print("%s: P=%.1f R=%.1f (tp %d fp %d fn %d) 新增正确 %d 新增错误 %d" % (
            kind, 100 * P, 100 * R, tp, fp, fn, ao, ab))
        for r in rows:
            if r[ok_key] is None and r[nk] is not None and (r["pres"].get(pk) != "present"):
                print("   FP?", r["doc"], nk, r[nk], "gold", r[gk], r["pres"].get(pk))


if __name__ == "__main__":
    main()
