# -*- coding: utf-8 -*-
"""写出 writing 桶的逐元素对照（gold vs pred 最近元素），判是不是异体字/读音问题。"""
import io, json, os, re, sys, difflib
ROOT = r"D:\处理工具\2\multidoc-ocr-compare-main"
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
from eval_16class import fold

rows = json.load(io.open(os.path.join(ROOT, "coordination", "tasks",
                                      "T-20261202-JP-AUTHOR-VALUE", "bucket.json"), encoding="utf-8"))
for r in rows:
    if r["ok"]:
        continue
    g = [(x, fold(x)) for x in r["gold"] if fold(x)]
    p = [(x, fold(x)) for x in r["pred"] if fold(x)]
    print("##", r["doc"])
    for gx, gf in g:
        best = max(((px, pf, difflib.SequenceMatcher(None, gf, pf).ratio()) for px, pf in p),
                   key=lambda t: t[2], default=(None, None, 0))
        if best[1] != gf:
            print("   g=%-28s p=%-28s sim=%.2f" % (gx, best[0], best[2]))
