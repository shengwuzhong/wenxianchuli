# -*- coding: utf-8 -*-
"""列出所有失败文档的 extra / missing（折叠前原文），供人工判桶。"""
import io, json, os, re, sys
ROOT = r"D:\处理工具\2\multidoc-ocr-compare-main"
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
from eval_16class import fold, load_pred

gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"), encoding="utf-8"))
out = []
for d in gold.get("docs") or []:
    if (d.get("presence") or {}).get("作者") != "present":
        continue
    m, dd = load_pred(d.get("zone"), d.get("doc"))
    if m is None:
        continue
    pv = [(x.get("name") if isinstance(x, dict) else x) for x in (m.get("authors") or [])]
    pv = [x for x in pv if (x or "").strip()]
    if not pv:
        continue
    gv = d.get("authors_normalized") or d.get("authors") or []
    gs = [fold(x) for x in gv if fold(x)]
    ps = [fold(x) for x in pv if fold(x)]
    if sorted(gs) == sorted(ps):
        continue
    gset, pset = set(gs), set(ps)
    ex = [x for x in pv if fold(x) not in gset]
    mi = [x for x in gv if fold(x) not in pset]
    out.append((d["doc"], len(gv), len(pv), ex, mi))

print("失败 %d 篇" % len(out))
for doc, ng, np_, ex, mi in out:
    tag = "JUNK" if not mi else ("MISS" if not ex else "BOTH")
    print("%-40s %s g=%d p=%d ex=%s mi=%s" % (doc, tag, ng, np_, ex[:6], mi[:6]))
