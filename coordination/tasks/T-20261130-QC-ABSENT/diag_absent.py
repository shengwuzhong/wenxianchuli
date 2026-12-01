# -*- coding: utf-8 -*-
"""T-20261130-QC-ABSENT 定性: 非 article 类的卷/期缺失, 哪些真能判 absent_in_source。

工单给的池子: multi_abstract 68 / toc 18 / cover 11 / announcement 8 / magazine 6 / program 1
= 112 篇(实测 112)。但不是这 112 篇都能改判 —— 能不能判 ABSENT 取决于**原文里有没有
卷期形态**。本脚本只读, 逐篇取结构反证并按三档分类:

  ① 原文有卷/期形态        -> 真漏抽, 必须继续记 MISSING(不能靠 document_type 洗白)
  ② 无任何形态 且 文本足够  -> 可判 ABSENT(反证: 类型 + 全文无形态 + 无刊头候选)
  ③ 文本过短(<300 字)      -> 拿不到反证, 记 UNKNOWN(不许写"原文没有")

用法:
    python coordination/tasks/T-20261130-QC-ABSENT/diag_absent.py [--csv x.csv] [--show N]
"""
from __future__ import print_function

import argparse
import collections
import csv
import io
import json
import os
import re
import sys

ROOT = "D:/处理工具/2/multidoc-ocr-compare-main"
WT = os.path.join(ROOT, ".worktrees", "workbuddy")
sys.path.insert(0, WT)

import qc                                                            # noqa: E402

ZR = (("A", "out"), ("B", os.path.join("zones", "zone_b", "out")))
NON_ARTICLE = {"multi_abstract", "toc", "cover", "announcement", "magazine", "program"}
MIN_TEXT = 300          # 少于这个字数, "没印"与"没读出来"分不开

# 卷形态: 「40巻」「第40巻」「Vol.104」「Volume 104」
VOL_FORMS = [
    re.compile(r"(?<![\dA-Za-z])(?:第\s*)?\d{1,4}\s*[巻卷]"),
    re.compile(r"(?i)\bvol(?:ume)?\.?\s*\d{1,4}"),
]
# 期形态: 「第3号」「No.6」「40(3)」
ISS_FORMS = [
    re.compile(r"第\s*\d{1,3}\s*号"),
    re.compile(r"(?i)\bno\.?\s*\d{1,3}"),
    re.compile(r"\d\s*[\(（]\s*\d{1,2}\s*[\)）]"),
]


def load(fp):
    try:
        with io.open(fp, encoding="utf-8-sig") as fh:
            return json.load(fh)
    except Exception:
        return None


def _val(m, k):
    v = m.get(k)
    return v.get("value") if isinstance(v, dict) else v


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default="")
    ap.add_argument("--show", type=int, default=6)
    args = ap.parse_args(argv)

    rows = []
    for z, rel in ZR:
        base = os.path.join(ROOT, rel)
        for d in sorted(os.listdir(base)):
            mp = os.path.join(base, d, "metadata.json")
            if not os.path.isfile(mp):
                continue
            m = load(mp) or {}
            dt = m.get("document_type") or "article"
            v, i = _val(m, "volume"), _val(m, "issue")
            if v not in (None, "") and i not in (None, ""):
                continue
            scan = qc._doc_scan(d, os.path.join(base, d))
            text = scan.get("text") or ""
            p0 = "\n".join(t for _typ, t in (scan.get("p0") or []))
            vf = next((p.pattern for p in VOL_FORMS if p.search(text)), "")
            isf = next((p.pattern for p in ISS_FORMS if p.search(text)), "")
            cand = ((m.get("issue") or {}).get("confidence") or {}).get("journal_candidates") or {}
            if vf or isf:
                cls = u"① 原文有形态(真 MISSING)"
            elif dt in NON_ARTICLE and len(text) >= MIN_TEXT:
                cls = u"② 可判 ABSENT"
            elif len(text) < MIN_TEXT:
                cls = u"③ 文本过短 -> UNKNOWN"
            else:
                cls = u"④ article 类缺卷期(不在本任务范围)"
            rows.append({"zone": z, "doc": d, "type": dt, "vol": v, "iss": i,
                         "len": len(text), "vol_form": vf, "iss_form": isf,
                         "n_cand": len(cand), "cls": cls,
                         "p0_head": p0.split("\n")[0][:60] if p0 else ""})

    cnt = collections.Counter(r["cls"] for r in rows)
    print(u"缺卷或期共 %d 篇（分母 1990）" % len(rows))
    for k in sorted(cnt):
        print(u"  %-34s %4d 篇" % (k, cnt[k]))
    na = [r for r in rows if r["type"] in NON_ARTICLE]
    print(u"\n非 article 类缺卷或期: %d 篇（工单池 112）" % len(na))
    c2 = collections.Counter(r["cls"] for r in na)
    for k in sorted(c2):
        print(u"  %-34s %4d 篇  %5.1f%%" % (k, c2[k], 100.0 * c2[k] / max(1, len(na))))
    # ABSENT 反证自检: 有形态的绝不许落进 ②
    leak = [r for r in rows if r["cls"] == u"② 可判 ABSENT" and (r["vol_form"] or r["iss_form"])]
    print(u"\n自检: ② 里混进有形态的 %d 篇（必须为 0）" % len(leak))

    for tag in (u"① 原文有形态(真 MISSING)", u"② 可判 ABSENT", u"③ 文本过短 -> UNKNOWN"):
        sub = [r for r in rows if r["cls"] == tag]
        print(u"\n--- %s（%d 篇, 前 %d）---" % (tag, len(sub), args.show))
        for r in sub[:args.show]:
            print(u"  %-46s %-14s len=%-6d vol=%-4s iss=%-3s 首行=%r"
                  % (r["doc"][:46], r["type"], r["len"], r["vol"], r["iss"], r["p0_head"][:34]))

    if args.csv:
        with io.open(args.csv, "w", encoding="utf-8-sig", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["zone", "doc", "type", "vol", "iss", "text_len", "vol_form",
                        "iss_form", "n_journal_candidates", "cls", "p0_head"])
            for r in rows:
                w.writerow([r["zone"], r["doc"], r["type"], r["vol"], r["iss"], r["len"],
                            r["vol_form"], r["iss_form"], r["n_cand"], r["cls"], r["p0_head"]])
        print(u"\n[csv] %s" % args.csv)
    return 0


if __name__ == "__main__":
    sys.exit(main())
