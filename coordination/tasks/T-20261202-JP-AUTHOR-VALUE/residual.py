# -*- coding: utf-8 -*-
"""过滤后仍失败者：区分「gold 已全覆盖，仍有残留 extra」与「缺人」。"""
import io, json, os, re, sys
ROOT = r"D:\处理工具\2\multidoc-ocr-compare-main"
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
from eval_16class import fold, load_pred
sys.path.insert(0, os.path.join(ROOT, "coordination", "tasks", "T-20261202-JP-AUTHOR-VALUE"))
from sim2 import normalize_name

gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"), encoding="utf-8"))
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
    kept = [y for y in (normalize_name(x) for x in pv) if y]
    gf = [fold(x) for x in gv if fold(x)]
    kf = [fold(x) for x in kept if fold(x)]
    if sorted(gf) == sorted(kf):
        continue
    gset, kset = set(gf), set(kf)
    ex = [x for x in kept if fold(x) not in gset]
    mi = [x for x in gv if fold(x) not in kset]
    if not mi:
        print("%-40s 残留extra=%s" % (d["doc"], ex))
