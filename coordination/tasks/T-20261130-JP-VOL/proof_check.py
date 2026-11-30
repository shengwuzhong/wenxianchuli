#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-20261130-JP-VOL 验收②: 「原文可证」的 73 篇抽 20, 要求错 0。

原文可证 = 首页 unified/page_0.json 的原文里, 按工单 §0.1 的三条严格字面
(`N巻` / `N 巻` / `Vol. N`, N = 目录卷) 能直接读到该卷号。这 73 篇里改前
volume 被写成期号(把期当卷), 改后必须还原成原文印的卷号 —— 即「原文怎么写,
就抽成什么」, 不靠人工判断, 所以是能自动判的硬验收。

用法:
    python coordination/tasks/T-20261130-JP-VOL/proof_check.py [--sample 20] [--seed 20261130]
"""
from __future__ import print_function

import argparse
import io
import json
import os
import random
import re
import sys

ROOT = "D:/处理工具/2/multidoc-ocr-compare-main"
WT = os.path.join(ROOT, ".worktrees", "workbuddy")
sys.path.insert(0, WT)
sys.path.insert(0, os.path.join(WT, "tools"))

import metapy.issue as issue          # noqa: E402
from jname_diag import build_source  # noqa: E402

PID = re.compile(r"^(\d+)_([A-Za-z][A-Za-z0-9\.\-]{2,})_(\d+)_(\d+)_")


def val(m, k):
    v = m.get(k)
    return (v.get("value") if isinstance(v, dict) else v)


def page0_text(root, rel, doc):
    p = os.path.join(root, rel, doc, "unified", "page_0.json")
    if not os.path.isfile(p):
        return ""
    try:
        with io.open(p, encoding="utf-8") as f:
            return f.read()
    except Exception:
        return ""


def proof(text, vol):
    """返回命中的字面(用于表格展示), 无则 None。三条严格字面照工单 §0.1。"""
    if not text or not vol:
        return None
    for lit in (u"%s\u5dfb" % vol, u"%s \u5dfb" % vol, "Vol. %s" % vol):
        if lit in text:
            return lit
    return None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=ROOT)
    ap.add_argument("--sample", type=int, default=20)
    ap.add_argument("--seed", type=int, default=20261130)
    args = ap.parse_args(argv)

    pool = []
    for rel in ("out", os.path.join("zones", "zone_b", "out")):
        d = os.path.join(args.root, rel)
        if not os.path.isdir(d):
            continue
        for name in sorted(os.listdir(d)):
            mp = os.path.join(d, name, "metadata.json")
            if not os.path.isfile(mp):
                continue
            pm = PID.match(name)
            if not pm:
                continue
            dv, di = pm.group(3), pm.group(4)
            try:
                with io.open(mp, encoding="utf-8") as f:
                    meta = json.load(f)
            except Exception:
                continue
            cv = str(val(meta, "volume") or "")
            # 改前是「把期当卷」: 卷写成了期号, 且不等于目录卷
            if not (cv and cv != dv and cv == di):
                continue
            lit = proof(page0_text(args.root, rel, name), dv)
            if lit:
                pool.append({"rel": rel, "doc": name, "dir_vol": dv,
                             "dir_issue": di, "cur_vol": cv, "lit": lit})

    pick = random.Random(args.seed).sample(pool, min(args.sample, len(pool)))
    ok = bad = err = 0
    rows = []
    for r in pick:
        src, npages = build_source(os.path.join(args.root, r["rel"], r["doc"]))
        if not src:
            err += 1
            rows.append((r, u"无产物", u""))
            continue
        try:
            res = issue.extract(src, npages, set())
        except Exception as e:                     # noqa: BLE001
            err += 1
            rows.append((r, u"异常 %s" % type(e).__name__, u""))
            continue
        nv = str((res.get("volume") or {}).get("value") or "")
        if nv == r["dir_vol"]:
            ok += 1
            rows.append((r, u"正确", nv))
        else:
            bad += 1
            rows.append((r, u"错值", nv))

    print(u"原文可证池 %d 篇（改前均为把期当卷）, 抽 %d 篇（seed=%d）"
          % (len(pool), len(pick), args.seed))
    print(u"正确 %d / %d = %.1f%%   错值 %d   无产物 %d"
          % (ok, len(pick), 100.0 * ok / max(1, len(pick)), bad, err))
    print(u"")
    print(u"| # | 文档 | 目录卷 | 期 | 改前卷 | 原文依据 | 改后卷 | 判定 |")
    print(u"|---|------|-------|----|-------|---------|-------|------|")
    for i, (r, verdict, nv) in enumerate(rows, 1):
        print(u"| %d | %s | %s | %s | %s | `%s` | %s | %s |"
              % (i, r["doc"], r["dir_vol"], r["dir_issue"], r["cur_vol"],
                 r["lit"], nv, verdict))
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
