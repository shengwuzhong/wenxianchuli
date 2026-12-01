#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-20261130-JP-PAGES 定性: 24 篇「pages 像年份区间」逐篇溯源。

只读。判据:
  * 该值是否由 `pages_derived`(页码-物理页 offset 推断)得来 —— 看 metadata_audit.json;
  * 原文里是否存在 `pp. a-b` / `a—b` 这类**印刷页区间**证据 —— 有就是真页码, 指标误判;
  * offset 是否等于四位数年份 —— 是则说明 `_pageno_of` 把年号当成了印刷页号。

用法:
    python coordination/tasks/T-20261130-JP-PAGES/diag_pages.py
"""
from __future__ import print_function

import io
import json
import os
import re
import sys

ROOT = "D:/处理工具/2/multidoc-ocr-compare-main"
WT = os.path.join(ROOT, ".worktrees", "workbuddy")
sys.path.insert(0, WT)
sys.path.insert(0, os.path.join(WT, "tools"))

from jname_diag import build_source  # noqa: E402

YEAR_SPAN = re.compile(r"^(19|20)\d{2}\s*[\-\u2013]\s*(19|20)\d{2}$")
ZR = (("A", "out"), ("B", os.path.join("zones", "zone_b", "out")))
# 印刷页区间的形态: pp. 2038 to 2043 / 2031—2036 / 1991-1999 紧跟刊名或卷期
PRINTED = re.compile(u"(?:pp?\\.\\s*)?(\\d{1,4})\\s*(?:to|[-–—~〜])\\s*(\\d{1,4})")


def main():
    rows = []
    for z, rel in ZR:
        base = os.path.join(ROOT, rel)
        for name in sorted(os.listdir(base)):
            mp = os.path.join(base, name, "metadata.json")
            if not os.path.isfile(mp):
                continue
            meta = json.load(io.open(mp, encoding="utf-8"))
            pg = meta.get("pages")
            v = (pg.get("value") if isinstance(pg, dict) else pg) or ""
            if not (v and YEAR_SPAN.match(str(v).replace(" ", ""))):
                continue
            ap = os.path.join(base, name, "metadata_audit.json")
            audit = json.load(io.open(ap, encoding="utf-8")) if os.path.isfile(ap) else {}
            der = (audit.get("issue") or {}).get("pages_derived") or {}
            src, _np = build_source(os.path.join(base, name))
            a, b = str(v).replace(" ", "").split("-")
            printed = ""
            for r in src:
                s = r[2] or ""
                if a in s and b in s:
                    m = PRINTED.search(s)
                    if m and m.group(1) == a and m.group(2) == b:
                        printed = s[:60]
                        break
            rows.append({"zone": z, "doc": name, "pages": v,
                         "year": (meta.get("year") or {}).get("value"),
                         "derived": bool(der), "first": der.get("first"),
                         "last": der.get("last"), "support": der.get("support"),
                         "printed": printed,
                         "degenerate": str(a) == str(b)})

    print(u"| # | 文档 | pages | year | 来源 | first/last/support | 起止相同 | 原文印刷区间 | 判定 |")
    print(u"|---|------|-------|------|------|--------------------|----------|--------------|------|")
    for i, r in enumerate(rows, 1):
        if r["printed"]:
            verdict = u"真页码(指标误判)"
        elif r["degenerate"]:
            verdict = u"假区间(单页 offset)"
        else:
            verdict = u"疑似年份(offset=年号)"
        print(u"| %d | %s | %s | %s | %s | %s/%s/%s | %s | %s | %s |"
              % (i, r["doc"], r["pages"], r["year"],
                 "derive" if r["derived"] else "regex",
                 r["first"], r["last"], r["support"],
                 u"是" if r["degenerate"] else u"否",
                 r["printed"].replace("|", "\\|") or u"—", verdict))
    n_printed = sum(1 for r in rows if r["printed"])
    print(u"\n合计 %d 篇: 真页码 %d, 假区间 %d, 疑似年号 %d"
          % (len(rows), n_printed,
             sum(1 for r in rows if not r["printed"] and r["degenerate"]),
             sum(1 for r in rows if not r["printed"] and not r["degenerate"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
