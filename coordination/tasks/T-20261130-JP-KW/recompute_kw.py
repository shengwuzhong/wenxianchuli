#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-20261130-JP-KW 定量: 用**当前代码**重算 keywords, 与落盘值对照（只读）。

回答两个问题:
  1) 落盘 keywords 为空的 1717 篇里, 有多少是「当前规则能抽出来」的(存量漂移)?
  2) 剩下真的抽不出来的, 卡在哪(标记不在行首 / 只有英文标记 / 独占一行 / 标记变体)。

复刻 issue.issue_doc 的关键词循环(同块续行、页序首个 ja/en 组), 只读前 3 页
—— 关键词行几乎都在这 3 页(实证: 全库 KW 行 99% 在 page 0~1)。

用法:
    python coordination/tasks/T-20261130-JP-KW/recompute_kw.py [--csv out.csv]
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

from metapy import issue          # noqa: E402
from metapy.common import KW_LINE  # noqa: E402

MARK = re.compile(u"(?:キー\\s*ワード|キー\\s*ワーズ|キイ\\s*ワード|鍵\\s*語|"
                  u"Key\\s*words?|Keywords?|KEY\\s*WORDS?|索引用語|索引語|"
                  u"키\\s*워드|중심\\s*어|핵심\\s*어|주요\\s*어|주제\\s*어)", re.I)
ZR = (("A", "out"), ("B", os.path.join("zones", "zone_b", "out")))
MAXP = 3


def recompute(base, doc):
    """返回 (ja_items, en_items) —— 与 issue_doc 同序、同 early-stop。"""
    udir = os.path.join(base, doc, "unified")
    if not os.path.isdir(udir):
        return [], []
    pages = sorted(int(m.group(1)) for m in
                   (re.match(r"page_(\d+)\.json$", f) for f in os.listdir(udir)) if m)
    kws, kws_en = [], []
    for p in pages[:MAXP]:
        if kws and kws_en:
            break
        try:
            j = json.load(io.open(os.path.join(udir, "page_%d.json" % p), encoding="utf-8"))
        except Exception:
            continue
        blocks = [u for u in j["unified"] if (u["main_text"] or "").strip()]
        blocks.sort(key=lambda u: (u["box"][1], u["box"][0]))
        plines = [ln.strip() for u in blocks
                  for ln in (u["main_text"] or "").split("\n") if ln.strip()]
        for i, ln in enumerate(plines):
            if kws and kws_en:
                break
            got = issue._kw_parse(ln, plines, i)
            if not got:
                continue
            en, items, _raw = got
            if not items:
                continue
            if en:
                if not kws_en:
                    kws_en = items
            elif not kws:
                kws = items
    return kws, kws_en


def why_not(base, doc):
    """抽不出来时给个原因标签。"""
    udir = os.path.join(base, doc, "unified")
    hit_head = hit_any = False
    for p in range(MAXP):
        fp = os.path.join(udir, "page_%d.json" % p)
        if not os.path.isfile(fp):
            continue
        j = json.load(io.open(fp, encoding="utf-8"))
        for u in j["unified"]:
            for ln in (u["main_text"] or "").split("\n"):
                ln = ln.strip()
                if not ln or not MARK.search(ln) or len(ln) > 120:
                    continue
                hit_any = True
                if KW_LINE.match(ln) or issue.KW_EXT.match(ln):
                    hit_head = True
    if not hit_any:
        return u"原文无标记"
    if hit_head:
        return u"行首标记但解析失败"
    return u"标记不在行首"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default="")
    args = ap.parse_args(argv)

    rows = []
    for z, rel in ZR:
        base = os.path.join(ROOT, rel)
        for name in sorted(os.listdir(base)):
            mp = os.path.join(base, name, "metadata.json")
            if not os.path.isfile(mp):
                continue
            try:
                meta = json.load(io.open(mp, encoding="utf-8"))
            except Exception:
                continue
            old = meta.get("keywords") or []
            ja, en = recompute(base, name)
            reason = ""
            if not ja and not en:
                reason = why_not(base, name)
            rows.append({"zone": z, "doc": name, "old": len(old),
                         "new_ja": len(ja), "new_en": len(en), "reason": reason})

    n = len(rows)
    old_non = sum(1 for r in rows if r["old"])
    new_non = sum(1 for r in rows if r["new_ja"] or r["new_en"])
    print(u"全库 %d 篇: keywords 非空 落盘 %d (%.2f%%) -> 重算 %d (%.2f%%)"
          % (n, old_non, 100.0 * old_non / n, new_non, 100.0 * new_non / n))
    fill = [r for r in rows if not r["old"] and (r["new_ja"] or r["new_en"])]
    print(u"  其中「落盘空、重算能抽」 %d 篇（纯存量漂移, 无需改规则）" % len(fill))
    print(u"  其中「落盘非空、重算变空」 %d 篇" % sum(1 for r in rows if r["old"] and not (r["new_ja"] or r["new_en"])))
    cnt = collections.Counter(r["reason"] for r in rows if not (r["new_ja"] or r["new_en"]))
    print(u"\n仍抽不出来的 %d 篇, 原因分布:" % sum(cnt.values()))
    for k, v in cnt.most_common():
        print(u"  %-16s %d" % (k, v))

    if args.csv:
        with io.open(args.csv, "w", encoding="utf-8-sig", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=["zone", "doc", "old", "new_ja", "new_en", "reason"])
            w.writeheader()
            for r in rows:
                w.writerow(r)
        print(u"[csv] %s" % args.csv)
    return 0


if __name__ == "__main__":
    sys.exit(main())
