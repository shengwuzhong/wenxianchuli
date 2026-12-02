# -*- coding: utf-8 -*-
"""ENT-FP 离线规则评估: 每条候选守卫对 P/R 的净影响（文档级，gold presence 口径）。

用法: python fp_rules.py            # 打印每条守卫单独/组合的 TP/FP 变化
不写 out/，只读 unified + metadata。
"""
import io
import json
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
sys.path.insert(0, ROOT)
GOLD = os.path.join(ROOT, "coordination", "eval", "eval16_gold.json")
CLASSES = (("基金", "funding", "funding"), ("软件", "software", "software"),
           ("数据集", "datasets", "dataset"))


def _L(p):
    with io.open(p, encoding="utf-8-sig") as fh:
        return json.load(fh)


def zone_root(z):
    return os.path.join(ROOT, "out" if z == "A" else os.path.join("zones", "zone_b", "out"))


def block_map(doc, z):
    """uid -> (text, page, in_ref)；数据集看 Table，故全类型都收。"""
    out = {}
    ud = os.path.join(zone_root(z), doc, "unified")
    if not os.path.isdir(ud):
        return out
    for fn in sorted([f for f in os.listdir(ud) if re.match(r"page_\d+\.json$", f)],
                     key=lambda x: int(re.findall(r"\d+", x)[0])):
        j = _L(os.path.join(ud, fn))
        pg = int(re.findall(r"\d+", fn)[0])
        for b in j.get("unified") or []:
            out[b.get("uid")] = (b.get("main_text") or "", pg, bool(j.get("in_ref")))
    return out


def rec_locs(rec):
    out = []
    for loc in rec.get("locations") or []:
        for seg in loc.get("segments") or []:
            out.append((seg.get("uid"), seg.get("page"), seg.get("slice") or ""))
    return out


def build():
    gold = _L(GOLD)
    rows = []
    for d in gold["docs"]:
        pres = (d.get("presence") or {})
        doc, z = d["doc"], d["zone"]
        mp = os.path.join(zone_root(z), doc, "metadata.json")
        if not os.path.isfile(mp):
            continue
        m = _L(mp)
        bm = block_map(doc, z)
        for cls, field, kind in CLASSES:
            if pres.get(cls) is None:
                continue
            for i, rec in enumerate(m.get(field) or []):
                rows.append({"cls": cls, "doc": doc, "zone": z, "idx": i,
                             "gold": pres.get(cls), "name": rec.get("name_model") or "",
                             "sources": rec.get("sources") or [rec.get("source")],
                             "locs": rec_locs(rec), "record": rec})
    return rows


def ctx_for(row, blocks):
    """记录的所有命中上下文: [(uid, page, in_ref, span_text, sent, block_text)]"""
    out = []
    for uid, page, sl in row["locs"]:
        t, pg, ref = blocks.get(uid, ("", page, False))
        if not t:
            continue
        i = t.find(sl) if sl else -1
        if i < 0 and row["name"]:
            i = t.find(row["name"])
        if i < 0:
            continue
        n = len(sl) or len(row["name"])
        s = t.rfind("。", 0, i)
        s2 = max(t.rfind(". ", 0, i), s)
        e = t.find("。", i + n)
        e2 = t.find(". ", i + n)
        e = min([x for x in (e, e2) if x >= 0] or [len(t)])
        out.append((uid, pg, ref, t[i:i + n], t[s2 + 1:e + 1], t))
    return out


if __name__ == "__main__":
    rows = build()
    print("records", len(rows))
    from collections import Counter
    print(Counter((r["cls"], r["gold"]) for r in rows))
    json.dump(rows, io.open(os.path.join(os.path.dirname(__file__), "_rows.json"), "w",
                            encoding="utf-8"), ensure_ascii=False)
