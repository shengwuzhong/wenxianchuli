#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-20261130-JP-VOL 诊断: 解剖"把期当卷"的 132 篇。

每篇输出: 目录名卷/期、metadata 现值、首页里所有含 巻/号/Vol 的行。
只读, 不写 out/。
"""
from __future__ import print_function

import io
import json
import os
import re
import sys

ROOT = "D:/处理工具/2/multidoc-ocr-compare-main"
PID = re.compile(r"^(\d+)_([A-Za-z][A-Za-z0-9\.\-]{2,})_(\d+)_(\d+)_")
VA = re.compile(u"(\\d{1,3})\\s*[巻卷]")
NO = re.compile(u"(\\d{1,3})\\s*号")
VOLN = re.compile(r"Vol\.?\s*(\d{1,3})", re.I)


def val(m, k):
    v = m.get(k)
    return (v.get("value") if isinstance(v, dict) else v) or ""


def pages(rel, doc, n=3):
    out = []
    for i in range(n):
        p = os.path.join(ROOT, rel, doc, "unified", "page_%d.json" % i)
        if os.path.isfile(p):
            out.append((i, io.open(p, encoding="utf-8").read()))
    return out


def header_lines(text, limit=6):
    """从 page json 里挑出像刊头的文本行。"""
    hits = []
    for m in re.finditer(r'"text"\s*:\s*"((?:[^"\\]|\\.)*)"', text):
        t = m.group(1)
        try:
            t = t.encode("utf-8").decode("unicode_escape").encode("latin-1").decode("utf-8")
        except Exception:
            pass
        if VA.search(t) or NO.search(t) or VOLN.search(t):
            t = re.sub(r"\s+", " ", t).strip()
            if t and t not in hits:
                hits.append(t)
        if len(hits) >= limit:
            break
    return hits


def main():
    rows = []
    for rel in ("out", os.path.join("zones", "zone_b", "out")):
        d = os.path.join(ROOT, rel)
        if not os.path.isdir(d):
            continue
        for name in sorted(os.listdir(d)):
            mp = os.path.join(d, name, "metadata.json")
            if not os.path.isfile(mp):
                continue
            pm = PID.match(name)
            if not pm:
                continue
            m = json.load(io.open(mp, encoding="utf-8"))
            v, i = str(val(m, "volume")), str(val(m, "issue"))
            if not v or v == pm.group(3) or v != pm.group(4):
                continue
            rows.append((rel, name, pm.group(2), pm.group(3), pm.group(4), v, i,
                         str(val(m, "journal"))))
    print(u"把期当卷 %d 篇\n" % len(rows))
    for rel, name, code, dvol, diss, v, i, jn in rows:
        print(u"== %s" % name)
        print(u"   目录 vol=%s issue=%s | 现值 volume=%s issue=%s | 刊名=%r" % (dvol, diss, v, i, jn[:26]))
        for pi, txt in pages(rel, name):
            for line in header_lines(txt):
                print(u"   p%d | %s" % (pi, line[:110]))
            if pi >= 1:
                break


if __name__ == "__main__":
    main()
