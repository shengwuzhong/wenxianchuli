# -*- coding: utf-8 -*-
import io, json, os, re, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)
from metapy.issue import scan_keywords, collect_source
def load_pred(zone, doc):
    rel = "out" if zone == "A" else os.path.join("zones", "zone_b", "out")
    fp = os.path.join(ROOT, rel, doc, "metadata.json")
    return (json.load(io.open(fp, encoding="utf-8")), os.path.join(ROOT, rel, doc)) if os.path.isfile(fp) else (None, None)
gold = json.load(io.open(os.path.join(ROOT, "coordination/eval/eval16_gold.json"), encoding="utf-8"))
now_nonempty = 0; docs = []
for d in gold["docs"]:
    if (d.get("presence") or {}).get("关键词") != "present": continue
    m, dd = load_pred(d["zone"], d["doc"])
    if m is None: continue
    kw = m.get("keywords")
    if isinstance(kw, dict): kw = kw.get("value")
    if kw: continue
    pages, pdata, _, _ = collect_source(dd, m)
    g = scan_keywords(pdata, pages)
    docs.append((d["doc"], d["zone"], g[0], g[1]))
    if g[0] or g[1]: now_nonempty += 1
print("FN:", len(docs), "now_nonempty:", now_nonempty)
for x in docs[:12]:
    print(x[0], "| ja:", x[2][:2], "| en:", x[3][:2])
