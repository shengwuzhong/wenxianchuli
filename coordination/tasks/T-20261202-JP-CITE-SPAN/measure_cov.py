# -*- coding: utf-8 -*-
"""CITE-SPAN 现状测量: gold 编号覆盖率 / 平均覆盖率 / 脏 span 率 / 未覆盖编号的形态归因。"""
import io
import json
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
GOLD = os.path.join(ROOT, "coordination", "eval", "eval16_gold.json")
JUNK = re.compile(u"Received|Accepted|pp\\.|Fig\\.|Table|図\\s*\\d|表\\s*\\d|doi|https?://", re.I)


def L(p):
    with io.open(p, encoding="utf-8-sig") as f:
        return json.load(f)


def base(z):
    return os.path.join(ROOT, "out" if z == "A" else os.path.join("zones", "zone_b", "out"))


def nums(xs):
    out = set()
    for x in xs or []:
        s = (x.get("citation_text") or x.get("raw") or "") if isinstance(x, dict) else str(x)
        for n in re.findall(r"\d+", s):
            out.add(int(n))
    return out


def main():
    g = L(GOLD)
    rows = []
    for d in g["docs"]:
        if (d.get("presence") or {}).get("引文句") != "present":
            continue
        doc, z = d["doc"], d["zone"]
        mp = os.path.join(base(z), doc, "metadata.json")
        if not os.path.isfile(mp):
            continue
        m = L(mp)
        pv = m.get("citation_spans") or []
        gs = nums(d.get("citation_spans"))
        ps = nums(pv)
        if not gs:
            continue
        cov = len(gs & ps) / len(gs)
        junk = sum(1 for x in pv if JUNK.search((x.get("citation_text") or "")))
        rows.append({"doc": doc, "zone": z, "gold_n": len(gs), "pred_n": len(ps),
                     "cov": cov, "junk": junk, "n_span": len(pv),
                     "miss": sorted(gs - ps)})
    n = len(rows)
    ok = sum(1 for r in rows if r["cov"] >= 0.8)
    mean = sum(r["cov"] for r in rows) / n
    spans = sum(r["n_span"] for r in rows)
    junk = sum(r["junk"] for r in rows)
    pos = [r for r in rows if r["pred_n"] > 0]
    mean_pos = sum(r["cov"] for r in pos) / len(pos) if pos else 0
    print("docs=%d  有pred=%d  mean_cov(all)=%.1f%%  mean_cov(pred)=%.1f%%  "
          "cov>=80%%: %d  spans=%d  junk=%d (%.2f%%)"
          % (n, len(pos), mean * 100, mean_pos * 100, ok, spans, junk,
             100.0 * junk / max(spans, 1)))
    rows.sort(key=lambda r: r["cov"])
    json.dump(rows, io.open(os.path.join(os.path.dirname(__file__), "_cov.json"), "w",
                            encoding="utf-8"), ensure_ascii=False, indent=1)
    for r in rows[:14]:
        print("%-46s cov=%.2f gold=%d pred=%d miss=%s" % (r["doc"][:46], r["cov"], r["gold_n"],
                                                         r["pred_n"], r["miss"][:8]))


if __name__ == "__main__":
    main()
