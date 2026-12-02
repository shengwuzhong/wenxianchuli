# -*- coding: utf-8 -*-
"""二轮：直接调用生产函数 apply_value_forms 复算值，量值级严格相等率。

与回刷后的效果一致（同一函数、同一 uidmap 构造），只是不落盘。
"""
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)

from coordination.eval.eval_16class import fold  # noqa: E402
from metapy import entity as E  # noqa: E402
E._SENT_FILL = float(os.environ.get('KCI_FILL', '0'))

GOLD = os.path.join(ROOT, "coordination", "eval", "eval16_gold.json")
OUT = os.path.join(ROOT, "coordination", "tasks", "T-20261202-JP-ENT-VALUE", "sim4.json")


def uidmap_of(doc, base):
    m = {}
    for b in E.load_body_blocks(doc, base, include_ref=True, types=None):
        m.setdefault(b["uid"], (b["text"], b["page"], bool(b.get("in_ref"))))
    return m


def els(pv):
    out = []
    for x in (pv or []):
        if isinstance(x, dict):
            out.append(str(x.get("raw") or x.get("title") or x.get("name")
                           or x.get("name_model") or x.get("text") or ""))
        else:
            out.append(str(x))
    return [y for y in out if y.strip()]


def main():
    gold = json.load(io.open(GOLD, encoding="utf-8"))
    res = {}
    for cls, f in (("基金", "funding"), ("软件", "software"), ("数据集", "datasets")):
        rows = []
        for d in gold["docs"]:
            if (d.get("presence") or {}).get(cls) != "present":
                continue
            zone, doc = d["zone"], d["doc"]
            base = "out" if zone == "A" else os.path.join("zones", "zone_b", "out")
            mp = os.path.join(base, doc, "metadata.json")
            if not os.path.isfile(mp):
                continue
            meta = json.load(io.open(mp, encoding="utf-8"))
            recs = [r for r in (meta.get(f) or []) if isinstance(r, dict)]
            if not recs:
                continue
            gv = d.get(f + "_normalized")
            if gv is None:
                gv = d.get(f)
            gvals = [str(x) for x in (gv or []) if str(x).strip()]
            if not gvals:
                continue
            old = sorted(fold(x) for x in els(recs))
            new_recs, st = E.apply_value_forms(json.loads(json.dumps(recs)), uidmap_of(doc, base))
            new = sorted(fold(x) for x in els(new_recs))
            rows.append({"doc": doc, "gold": gvals, "old": els(recs), "new": els(new_recs),
                         "ok_old": old == sorted(fold(x) for x in gvals),
                         "ok_new": new == sorted(fold(x) for x in gvals),
                         "st": st})
        res[cls] = rows
        n = len(rows)
        a = sum(1 for r in rows if r["ok_old"])
        b = sum(1 for r in rows if r["ok_new"])
        print("== %-3s 篇 %d | 改前 %2d (%.1f%%) -> 改后 %2d (%.1f%%)" % (cls, n, a, 100.0 * a / n, b, 100.0 * b / n))
    json.dump(res, io.open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("wrote", OUT)


if __name__ == "__main__":
    main()
