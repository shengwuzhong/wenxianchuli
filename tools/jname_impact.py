# -*- coding: utf-8 -*-
"""全库刊名影响面: 用当前 issue 代码重算每篇 journal, 与落盘值逐篇对比。

只读, 不写语料。输出变化清单与统计, 用于判断规则改动的收益/误伤。
按 J-STAGE 官名给出方向判定(变好/变差/中性)。
"""
from __future__ import print_function

import argparse
import csv
import io
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

from jname_diag import recalc, _val, _fold      # noqa: E402

DICT = os.path.join(ROOT, "metapy", "data", "jstage_journals.json")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=os.path.dirname(ROOT))
    ap.add_argument("--csv", required=True)
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    with io.open(DICT, encoding="utf-8") as f:
        dict_ = json.load(f)

    jobs = []
    for rel, zid in (("out", "A"), (os.path.join("zones", "zone_b", "out"), "B")):
        base = os.path.join(args.root, rel)
        if not os.path.isdir(base):
            continue
        for d in sorted(os.listdir(base)):
            if os.path.isfile(os.path.join(base, d, "metadata.json")) \
                    and os.path.isdir(os.path.join(base, d, "unified")):
                jobs.append((zid, rel, d))
    if args.limit:
        jobs = jobs[:args.limit]
    print("待算 %d 篇" % len(jobs), flush=True)

    rows = []
    t0 = time.time()
    for i, (zid, rel, d) in enumerate(jobs, 1):
        try:
            r = recalc(d, os.path.join(args.root, rel))
        except Exception as e:
            rows.append({"zone": zid, "doc": d, "code": "", "old": "", "now": "",
                         "off": "", "delta": "error:%s" % e})
            continue
        if not r:
            continue
        off = (dict_.get(r["code"]) or {}).get("ja")
        old, now = r["old"], r["now"]
        if _fold(old) == _fold(now):
            delta = ""
        elif now and off and _fold(now) == _fold(off):
            delta = "变好:对齐官名"
        elif not now:
            delta = "变空(判否)" if old else ""
        elif old and off and _fold(old) == _fold(off):
            delta = "变差:原值对"
        elif old and off and _fold(now) != _fold(off):
            delta = "变差:仍不对"
        elif not old:
            delta = "从空变有值"
        else:
            delta = "变化:中性"
        if delta:
            rows.append({"zone": zid, "doc": d, "code": r["code"],
                         "old": old or "", "now": now or "",
                         "off": off or "", "delta": delta})
        if i % 200 == 0:
            print("  %d/%d 变化 %d  %.0fs" % (i, len(jobs), len(rows),
                                              time.time() - t0), flush=True)

    with io.open(args.csv, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["zone", "doc", "code", "old", "now",
                                          "off", "delta"])
        w.writeheader()
        for r in rows:
            w.writerow(r)

    import collections
    c = collections.Counter(r["delta"] for r in rows)
    print("\n变化 %d 篇 / 总 %d 篇" % (len(rows), len(jobs)))
    for k, v in c.most_common():
        print("  %-16s %d" % (k, v))
    print("\n明细 -> %s" % args.csv)


if __name__ == "__main__":
    main()
