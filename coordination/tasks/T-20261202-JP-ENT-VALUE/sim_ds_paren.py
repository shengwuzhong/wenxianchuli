# -*- coding: utf-8 -*-
"""模拟 6：数据集 span 外延「紧跟的括号补充」，测 gold 长写法的可覆盖面。"""
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)

from metapy import entity as E  # noqa: E402
from coordination.eval.eval_16class import fold  # noqa: E402
import importlib.util

spec = importlib.util.spec_from_file_location(
    "sm", os.path.join(os.path.dirname(os.path.abspath(__file__)), "sim_merge.py"))
sm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sm)
subsumed, trim_quotes = sm.subsumed, sm.trim_quotes

_PAREN = re.compile(u"^\\s*[（(]([^（()）]{2,120})[)）]")


def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"),
                             encoding="utf-8"))
    rows = []
    for d in gold.get("docs") or []:
        if (d.get("presence") or {}).get("数据集") != "present":
            continue
        zone, doc = d.get("zone"), d.get("doc")
        base = os.path.join(ROOT, "out" if zone == "A" else os.path.join("zones", "zone_b", "out"))
        mp = os.path.join(base, doc, "metadata.json")
        if not os.path.isfile(mp):
            continue
        m = json.load(io.open(mp, encoding="utf-8"))
        recs = m.get("datasets") or []
        if not recs:
            continue
        bidx = {b["uid"]: b["text"] for b in E.load_body_blocks(
            doc, base, types=None)}
        vals = []
        for r in recs:
            sl = ""
            uid = None
            for loc in r.get("locations") or []:
                for seg in loc.get("segments") or []:
                    if seg.get("slice"):
                        sl, uid = seg["slice"], seg.get("uid")
                        break
                if sl:
                    break
            v = trim_quotes(sl or r.get("name_model") or "")
            t = bidx.get(uid)
            if t and sl:
                i = t.find(sl)
                if i >= 0:
                    tail = t[i + len(sl):i + len(sl) + 130]
                    pm = _PAREN.match(tail)
                    if pm:
                        v = trim_quotes(t[i:i + len(sl) + pm.end()])
            vals.append(v)
        keep = []
        for i, v in enumerate(vals):
            if not any(i != j and subsumed(v, w) for j, w in enumerate(vals)):
                keep.append(v)
        seen, uniq = set(), []
        for v in keep:
            k = fold(v)
            if k and k not in seen:
                seen.add(k)
                uniq.append(v)
        gs = [str(x) for x in (d.get("datasets_normalized") or d.get("datasets") or []) if str(x).strip()]
        ok = sorted(fold(x) for x in gs) == sorted(fold(x) for x in uniq)
        rows.append({"doc": doc, "ok": ok, "gold": gs, "vals": uniq})
    n = len(rows)
    k = sum(1 for r in rows if r["ok"])
    print("datasets +paren: %d/%d = %.1f%%" % (k, n, 100.0 * k / max(1, n)))
    with io.open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "sim_ds_paren.json"),
                 "w", encoding="utf-8") as fh:
        json.dump(rows, fh, ensure_ascii=False, indent=1)
    for r in rows:
        if not r["ok"]:
            print(" -", r["doc"], "\n   G", [x[:60] for x in r["gold"]][:3],
                  "\n   V", [x[:60] for x in r["vals"]][:3])


if __name__ == "__main__":
    main()
