# -*- coding: utf-8 -*-
"""20 篇抽检：基金 10 + 数据集 10（含达成/未达成各半），逐条给 gold、pred、原文可验证性。"""
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)

from coordination.eval.eval_16class import fold  # noqa: E402
from metapy import entity as E  # noqa: E402

GOLD = os.path.join(ROOT, "coordination", "eval", "eval16_gold.json")
OUT = os.path.join(ROOT, "coordination", "tasks", "T-20261202-JP-ENT-VALUE", "spotcheck_r2.json")


def main():
    gold = json.load(io.open(GOLD, encoding="utf-8"))
    picks = []
    for cls, f, key in (("基金", "funding", "funding"), ("数据集", "datasets", "datasets")):
        rows = []
        for d in gold["docs"]:
            if (d.get("presence") or {}).get(cls) != "present":
                continue
            base = "out" if d["zone"] == "A" else os.path.join("zones", "zone_b", "out")
            mp = os.path.join(base, d["doc"], "metadata.json")
            if not os.path.isfile(mp):
                continue
            m = json.load(io.open(mp, encoding="utf-8"))
            recs = [r for r in (m.get(f) or []) if isinstance(r, dict)]
            if not recs:
                continue
            gv = d.get(f + "_normalized") or d.get(f) or []
            gvals = [str(x) for x in gv if str(x).strip()]
            if not gvals:
                continue
            pred = [str(r.get("raw") or r.get("name_model") or "") for r in recs]
            ok = sorted(fold(x) for x in pred) == sorted(fold(x) for x in gvals)
            t = fold("\n".join(b["text"] for b in E.load_body_blocks(d["doc"], base,
                                                                    include_ref=True, types=None)))
            rows.append({"cls": cls, "doc": d["doc"], "zone": d["zone"], "ok": ok,
                         "gold": gvals, "pred": pred,
                         "verbatim": [fold(x) in t for x in pred]})
        rows.sort(key=lambda r: (r["ok"], r["doc"]))
        pos = [r for r in rows if r["ok"]]
        neg = [r for r in rows if not r["ok"]]
        picks += pos[:5] + neg[:5]
    json.dump(picks, io.open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    for r in picks:
        print("== %s %s ok=%s" % (r["cls"], r["doc"][:34], r["ok"]))
        print("   G", [g[:74] for g in r["gold"]][:3])
        print("   P", [p[:74] for p in r["pred"]][:3], "| 原文命中", r["verbatim"][:4])
    print("wrote", OUT, len(picks))


if __name__ == "__main__":
    main()
