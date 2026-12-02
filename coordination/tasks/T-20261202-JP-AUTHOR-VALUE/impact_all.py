# -*- coding: utf-8 -*-
"""全库影响面: 对 2515 篇存量 metadata 试过滤, 列出被删条目(按理由分组)供人工抽查。"""
import collections
import io
import json
import os
import sys

ROOT = r"D:\处理工具\2\multidoc-ocr-compare-main"
sys.path.insert(0, ROOT)
from metapy.front import filter_author_entries, collect_keyword_set   # noqa: E402
from metapy.common import _fold                                       # noqa: E402

ZONES = (("A", os.path.join(ROOT, "out")), ("B", os.path.join(ROOT, "zones", "zone_b", "out")))


def main():
    n_doc = n_drop = 0
    dropped = collections.Counter()
    per_doc = []
    for zone, base in ZONES:
        if not os.path.isdir(base):
            continue
        for doc in sorted(os.listdir(base)):
            mp = os.path.join(base, doc, "metadata.json")
            if not os.path.isfile(mp):
                continue
            try:
                m = json.load(io.open(mp, encoding="utf-8"))
            except Exception:
                continue
            orig = m.get("authors") or []
            onames = [x.get("name") for x in orig if isinstance(x, dict)]
            if not onames:
                continue
            kept = filter_author_entries(orig, collect_keyword_set(m),
                                         _fold(((m.get("title") or {}) or {}).get("value") or ""))
            nnames = [x.get("name") for x in kept]
            if nnames == onames:
                continue
            n_doc += 1
            gone = [x for x in onames if x not in nnames]
            n_drop += len(gone)
            per_doc.append((zone, doc, onames, nnames))
            for g in gone:
                dropped[g] += 1
    print("受影响文档 %d 篇, 删除条目 %d 条 (共 %d 篇有作者)" % (n_doc, n_drop, 0))
    print("-- 被删条目 Top50 --")
    for k, v in dropped.most_common(50):
        print("  %3d  %s" % (v, k))
    print("-- 随机 25 篇前后对照 --")
    for zone, doc, o, n in per_doc[::max(1, len(per_doc) // 25)][:25]:
        print("  %s %-40s %s -> %s" % (zone, doc[:40], o[:6], n[:6]))


if __name__ == "__main__":
    main()
