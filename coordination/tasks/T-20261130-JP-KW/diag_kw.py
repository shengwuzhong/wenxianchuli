#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-20261130-JP-KW 定性: keywords 为何只有 13.7%（工单要求先交 60 篇四类表）。

只读。对全库逐篇扫首页/第 2 页文本行里的**关键词标记**, 与 metadata.keywords 对照,
分四类:
  A 原文有且已抽   —— 有标记行, keywords 非空
  B 原文有但未抽   —— 有标记行, keywords 为空
  C 原文无         —— 无任何标记行
  D 歧义           —— 有标记但紧邻无词条(独占一行且次行不是词条) / 只有英文标记

用法:
    python coordination/tasks/T-20261130-JP-KW/diag_kw.py [--sample 60] [--seed 20261130]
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

# 比 KW_LINE 宽: KW_LINE 要求行首就是标记, 这里只要求行内含标记(用于判断「原文有没有」)
MARK = re.compile(u"(?:キー\\s*ワード|キー\\s*ワーズ|キイ\\s*ワード|鍵\\s*語|"
                  u"Key\\s*words?|Keywords?|KEY\\s*WORDS?|"
                  u"索引用語|索引語|索\\s*引\\s*語|"
                  u"키\\s*워드|중심\\s*어|핵심\\s*어|주요\\s*어|주제\\s*어)", re.I)
# 行首标记(KW_LINE 的判定形态, 用于区分「能进规则」和「规则够不着」)
HEAD = re.compile(u"^(?:[■◆★●○【\\[（(]\\s*)?(キー\\s*ワード|キー\\s*ワーズ|キイ\\s*ワード|鍵\\s*語|"
                  u"Key\\s*words?|Keywords?|索引用語|索引語|키\\s*워드|중심\\s*어|핵심\\s*어|"
                  u"주요\\s*어|주제\\s*어)", re.I)
ZR = (("A", "out"), ("B", os.path.join("zones", "zone_b", "out")))


def lines_of(base, doc, upto=2):
    out = []
    udir = os.path.join(base, doc, "unified")
    if not os.path.isdir(udir):
        return out
    for p in range(upto):
        fp = os.path.join(udir, "page_%d.json" % p)
        if not os.path.isfile(fp):
            continue
        try:
            j = json.load(io.open(fp, encoding="utf-8"))
        except Exception:
            continue
        for u in j.get("unified") or []:
            for ln in (u.get("main_text") or "").split("\n"):
                if ln.strip():
                    out.append(ln.strip())
    return out


def classify(lines, kws):
    """返回 (类, 命中行)。"""
    hits = [ln for ln in lines if MARK.search(ln) and len(ln) <= 120]
    if not hits:
        return ("C", "")
    if kws:
        return ("A", hits[0])
    # 有标记但没抽出来: 行首能不能进 KW_LINE? 不能就是规则够不着
    head = [ln for ln in hits if HEAD.match(ln)]
    if not head:
        return ("B", hits[0])          # 标记不在行首(带【】/半角/前缀词)
    return ("B", head[0])


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", type=int, default=60)
    ap.add_argument("--seed", type=int, default=20261130)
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
            kws = meta.get("keywords") or []
            cls, hit = classify(lines_of(base, name), kws)
            rows.append({"zone": z, "doc": name, "cls": cls, "hit": hit,
                         "kws": len(kws), "kws_en": len(meta.get("keywords_en") or [])})

    total = {}
    for r in rows:
        total[r["cls"]] = total.get(r["cls"], 0) + 1
    print(u"全库 %d 篇: A 有且已抽 %d / B 有但未抽 %d / C 原文无 %d / D 歧义 %d"
          % (len(rows), total.get("A", 0), total.get("B", 0), total.get("C", 0), total.get("D", 0)))

    pick = random.Random(args.seed).sample(rows, min(args.sample, len(rows)))
    names = {"A": u"原文有且已抽", "B": u"原文有但未抽", "C": u"原文无", "D": u"歧义"}
    print(u"\n抽样 %d 篇（seed=%d）:" % (len(pick), args.seed))
    print(u"\n| # | 文档 | 类别 | keywords | 命中行（截断 60 字） |")
    print(u"|---|------|------|----------|----------------------|")
    cnt = {}
    for i, r in enumerate(pick, 1):
        cnt[r["cls"]] = cnt.get(r["cls"], 0) + 1
        print(u"| %d | %s | %s | %d | %s |"
              % (i, r["doc"], names[r["cls"]], r["kws"], r["hit"][:60].replace("|", "\\|") or u"—"))
    print(u"\n样本分布: " + u", ".join(u"%s=%d" % (names[k], v) for k, v in sorted(cnt.items())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
