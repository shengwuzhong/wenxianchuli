#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-20261130-JP-VOL 全库扫描: 用 issue.extract 重算 volume/issue, 与现行 metadata 对比。

只读。用于「同分母前后对比」: 同一份语料, 改前改后各跑一次再 diff。
输出 csv 列: zone,doc,code,dir_vol,dir_issue,cur_vol,cur_issue,new_vol,new_issue

用法:
    python coordination/tasks/T-20261130-JP-VOL/vol_scan.py --csv /tmp/vol_before.csv
"""
from __future__ import print_function

import argparse
import csv
import io
import json
import os
import re
import sys

ROOT = "D:/处理工具/2/multidoc-ocr-compare-main"
sys.path.insert(0, os.path.join(ROOT, ".worktrees", "workbuddy"))
sys.path.insert(0, os.path.join(ROOT, ".worktrees", "workbuddy", "tools"))

import metapy.issue as issue          # noqa: E402
from jname_diag import build_source  # noqa: E402

PID = re.compile(r"^(\d+)_([A-Za-z][A-Za-z0-9\.\-]{2,})_(\d+)_(\d+)_")


def val(m, k):
    v = m.get(k)
    return (v.get("value") if isinstance(v, dict) else v)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=ROOT)
    ap.add_argument("--csv", default="")
    args = ap.parse_args(argv)

    rows = []
    for rel in ("out", os.path.join("zones", "zone_b", "out")):
        d = os.path.join(args.root, rel)
        if not os.path.isdir(d):
            continue
        for name in sorted(os.listdir(d)):
            dd = os.path.join(d, name)
            mp = os.path.join(dd, "metadata.json")
            if not os.path.isfile(mp):
                continue
            try:
                meta = json.load(io.open(mp, encoding="utf-8"))
            except Exception:
                continue
            src, npages = build_source(dd)
            if not src:
                continue
            try:
                res = issue.extract(src, npages, set())
            except Exception as e:
                print("[err] %s: %s: %s" % (name, type(e).__name__, e), file=sys.stderr)
                continue
            pm = PID.match(name)
            rows.append({
                "zone": rel, "doc": name,
                "code": pm.group(2) if pm else "",
                "dir_vol": pm.group(3) if pm else "",
                "dir_issue": pm.group(4) if pm else "",
                "cur_vol": val(meta, "volume") or "",
                "cur_issue": val(meta, "issue") or "",
                "new_vol": (res.get("volume") or {}).get("value") or "",
                "new_issue": (res.get("issue") or {}).get("value") or "",
            })

    n = len(rows)
    parseable = [r for r in rows if r["dir_vol"]]

    def is_vi(r, volk):
        v = str(r[volk] or "")
        return bool(v) and v != r["dir_vol"] and v == r["dir_issue"]

    cur_bad = sum(1 for r in parseable if is_vi(r, "cur_vol"))
    new_bad = sum(1 for r in parseable if is_vi(r, "new_vol"))
    cur_vol_ok = sum(1 for r in rows if str(r["cur_vol"] or "").strip())
    new_vol_ok = sum(1 for r in rows if str(r["new_vol"] or "").strip())
    cur_hit = sum(1 for r in parseable if str(r["cur_vol"] or "") == r["dir_vol"])
    new_hit = sum(1 for r in parseable if str(r["new_vol"] or "") == r["dir_vol"])

    print(u"篇数 %d（可解析 %d）" % (n, len(parseable)))
    print(u"把期当卷: 现 %d (%.2f%%) -> 新 %d (%.2f%%)"
          % (cur_bad, 100.0 * cur_bad / len(parseable), new_bad,
             100.0 * new_bad / len(parseable)))
    print(u"卷非空  : 现 %d (%.2f%%) -> 新 %d (%.2f%%)"
          % (cur_vol_ok, 100.0 * cur_vol_ok / n, new_vol_ok, 100.0 * new_vol_ok / n))
    print(u"卷==目录卷: 现 %d (%.1f%%) -> 新 %d (%.1f%%)"
          % (cur_hit, 100.0 * cur_hit / len(parseable), new_hit,
             100.0 * new_hit / len(parseable)))

    if args.csv:
        with io.open(args.csv, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            for r in rows:
                w.writerow(r)
        print(u"[csv] %s" % args.csv)
    return 0


if __name__ == "__main__":
    sys.exit(main())
