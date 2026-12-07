# -*- coding: utf-8 -*-
"""P1 回填后的本地校验（不联网）。

检查三件事：
  1. 内容字段零差异 —— 除 authors/affiliations/pages 外，正文/标题/摘要/刊名/卷期/参考文献等
     必须与备份逐字节一致；quality_flags 只允许"减少"（missing 类被填掉是预期）。
  2. sidecar 完整 —— 每篇有 official_fill.json，含 url/official/applied/anchor。
  3. 来源标记 —— 新填的 authors 条目必须带 source=jstage_article。

    python verify_p1.py            # 全量校验
    python verify_p1.py --limit 50
"""
import argparse
import glob
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
BK = os.path.join(ROOT, "coordination", "backups", "T-20261204-JP-OFFICIAL-FILL")
ZONES = (("A", os.path.join(ROOT, "out")), ("B", os.path.join(ROOT, "zones", "zone_b", "out")))
# 内容字段：这些变了就是真问题（quality_flags / *_normalized 属派生，单独看）
CONTENT = ("title", "title_en", "abstract", "abstract_en", "journal", "journal_en",
           "year", "volume", "issue", "references", "citation_spans", "footnote_refs",
           "keywords_auto", "keywords_en", "body", "document_type", "funding",
           "software", "datasets")


def diff(o1, o2, path=""):
    out = []
    if isinstance(o1, dict) and isinstance(o2, dict):
        for k in sorted(set(o1) | set(o2)):
            if k not in o1:
                out.append((path + "/" + k, "added"))
            elif k not in o2:
                out.append((path + "/" + k, "removed"))
            else:
                out += diff(o1[k], o2[k], path + "/" + k)
    elif isinstance(o1, list) and isinstance(o2, list):
        if len(o1) != len(o2):
            out.append((path, "len %d->%d" % (len(o1), len(o2))))
        else:
            for i, (a, b) in enumerate(zip(o1, o2)):
                out += diff(a, b, path + "[%d]" % i)
    elif o1 != o2:
        out.append((path, "value"))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    files = []
    for zone, base in ZONES:
        files += [(zone, base, fp) for fp in glob.glob(os.path.join(base, "*", "official_fill.json"))]
    if args.limit:
        files = files[:args.limit]
    print("有 official_fill.json 的篇: %d" % len(files))

    bad_content = {}
    no_sidecar_url = 0
    no_source = 0
    flags_up = {}
    ok = 0
    for zone, base, fp in files:
        doc = os.path.basename(os.path.dirname(fp))
        bk = os.path.join(BK, zone, doc, "metadata.json")
        cur = os.path.join(base, doc, "metadata.json")
        if not (os.path.isfile(bk) and os.path.isfile(cur)):
            bad_content[doc] = ["缺备份或当前文件"]
            continue
        b = json.load(io.open(bk, encoding="utf-8"))
        a = json.load(io.open(cur, encoding="utf-8"))
        probs = []
        for f in CONTENT:
            d = diff(b.get(f), a.get(f), "/" + f)
            if d:
                probs.append("%s:%d处" % (f, len(d)))
        fb = set(b.get("quality_flags") or [])
        fa = set(a.get("quality_flags") or [])
        up = fa - fb
        if up:
            flags_up[doc] = sorted(up)
        try:
            side = json.load(io.open(fp, encoding="utf-8"))
            if not (side.get("url") and side.get("official") and side.get("applied")):
                no_sidecar_url += 1
        except Exception:
            no_sidecar_url += 1
        for au in (a.get("authors") or []):
            if isinstance(au, dict) and au.get("source") != "jstage_article":
                no_source += 1
                break
        if probs:
            bad_content[doc] = probs
        else:
            ok += 1

    print("内容字段零差异: %d / %d" % (ok, len(files)))
    if bad_content:
        print("有内容差异的篇 (%d):" % len(bad_content))
        for d, p in list(bad_content.items())[:15]:
            print("   ", d, p)
    print("sidecar 结构不全: %d ｜ 缺 source 标记的篇: %d" % (no_sidecar_url, no_source))
    print("quality_flags 新增的篇: %d" % len(flags_up))
    for d, v in list(flags_up.items())[:8]:
        print("   ", d, v)
    return 0 if not bad_content else 2


if __name__ == "__main__":
    sys.exit(main())
