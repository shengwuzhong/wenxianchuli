# -*- coding: utf-8 -*-
"""记账：把 gold 中缺 metadata 的文档显式登记，避免评测静默少样本。"""
import io
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GOLD = os.path.join(ROOT, "coordination", "eval", "eval16_gold.json")
OUT = os.path.join(ROOT, "coordination", "eval", "gold_exclusions.json")

g = json.load(io.open(GOLD, encoding="utf-8"))
ex = []
for d in g.get("docs") or []:
    if not d.get("presence"):
        continue
    rel = "out" if d.get("zone") == "A" else os.path.join("zones", "zone_b", "out")
    dd = os.path.join(ROOT, rel, d["doc"])
    if not os.path.isfile(os.path.join(dd, "metadata.json")):
        ex.append({"doc": d["doc"], "zone": d.get("zone"),
                   "reason": "missing_metadata",
                   "detail": "out/<doc>/metadata.json 不存在（文档可能已被刷新删除或未产出），评测时无法比对"})

rec = {"gold_file": "eval16_gold.json", "annotated": sum(1 for d in g["docs"] if d.get("presence")),
       "excluded": ex,
       "note": "评测分母 = annotated - excluded；不得静默丢样本，改口径必须更新本文件"}
with io.open(OUT, "w", encoding="utf-8", newline="\n") as f:
    json.dump(rec, f, ensure_ascii=False, indent=1, sort_keys=True)
    f.write("\n")
print("annotated=%d excluded=%d" % (rec["annotated"], len(ex)))
print("written:", OUT)
