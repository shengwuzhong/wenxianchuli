#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-20261130-JP-CITE 定性: 「引文句+脚注双空」944 篇的四类归因（60 篇样本）。

只读。判据全部来自正文原文（不猜）:
  A 有引文形态未抽 —— 正文里能匹配到 [1] / 1) / (1) / 上标 ^{1} / 「文献1」等标记
  B 有参考文献无标记 —— references 非空, 但正文没有任何引文标记(日文「引用文献」型刊常见)
  C 原文无引文 —— references 为空 且 正文无标记(解説/抄録/予稿)
  D 歧义 —— 正文有数字括号但全是公式/年份/页码, 或无正文

用法:
    python coordination/tasks/T-20261130-JP-CITE/diag_cite.py [--sample 60] [--seed 20261130]
"""
from __future__ import print_function

import argparse
import collections
import io
import json
import os
import random
import re
import sys

ROOT = "D:/处理工具/2/multidoc-ocr-compare-main"
ZR = (("A", "out"), ("B", os.path.join("zones", "zone_b", "out")))

# 正文引文标记: 方括号编号 / 上标 LaTeX / 「文献N」/ 句点后编号
CITE = re.compile(r"\[\s*\d{1,3}\s*\]|\^\{\s*\d{1,3}\s*\}|文献\s*\d{1,3}|"
                  r"(?<![\d.])\d{1,3}\s*\)(?=[\s、,，.。])")
# 噪声: 年份/页码/百分数, 单独出现不算引文
NOISE = re.compile(r"(19|20)\d{2}")


def body_of(base, doc):
    fp = os.path.join(base, doc, "metadata.json")
    try:
        m = json.load(io.open(fp, encoding="utf-8"))
    except Exception:
        return None
    return m


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", type=int, default=60)
    ap.add_argument("--seed", type=int, default=20261130)
    args = ap.parse_args(argv)

    pool = []
    for z, rel in ZR:
        base = os.path.join(ROOT, rel)
        for name in sorted(os.listdir(base)):
            mp = os.path.join(base, name, "metadata.json")
            if not os.path.isfile(mp):
                continue
            try:
                m = json.load(io.open(mp, encoding="utf-8"))
            except Exception:
                continue
            if (m.get("citation_spans") or []) or (m.get("footnote_refs") or []):
                continue
            pool.append((z, rel, name, m))
    pick = random.Random(args.seed).sample(pool, min(args.sample, len(pool)))
    print(u"池 %d 篇（引文句+脚注双空）, 抽 %d 篇（seed=%d）" % (len(pool), len(pick), args.seed))

    rows = []
    for z, rel, doc, m in pick:
        body = m.get("body") or ""
        refs = m.get("references") or []
        hits = [h for h in CITE.finditer(body)]
        real = [h.group(0) for h in hits if not NOISE.match(h.group(0))]
        if not body.strip():
            cls = u"D 歧义(无正文)"
        elif real:
            cls = u"A 有引文形态未抽"
        elif refs:
            cls = u"B 有参考文献无正文标记"
        elif hits:
            cls = u"D 歧义(只命中年份/页码)"
        else:
            cls = u"C 原文无引文"
        rows.append({"zone": z, "doc": doc, "cls": cls, "body": len(body),
                     "refs": len(refs), "hit": (real[0] if real else (hits[0].group(0) if hits else ""))})

    cnt = collections.Counter(r["cls"] for r in rows)
    print(u"\n| # | 文档 | 类别 | 正文字数 | 参考文献 | 首个引文形态 |")
    print(u"|---|------|------|---------|---------|--------------|")
    for i, r in enumerate(rows, 1):
        print(u"| %d | %s | %s | %d | %d | %s |"
              % (i, r["doc"], r["cls"], r["body"], r["refs"], r["hit"] or u"—"))
    print(u"\n样本分布: " + u", ".join(u"%s=%d" % (k, cnt[k]) for k in sorted(cnt)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
