# -*- coding: utf-8 -*-
"""T-20261202-JP-CITE-UNLINKED 两栏指标（不许混算）。

栏目 A：citation_spans（已对号引文）—— P/R/覆盖，与 CITE-SPAN 卡同口径
栏目 B：citation_markers_unlinked（未链接标记）—— 只报条数/篇数/形态分布，不参与 A 的 P/R
栏目 C：覆盖率（含未链接）—— gold 编号被 A∪B 覆盖的比例，仅作为本卡的验收口径
"""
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
        spans = m.get("citation_spans") or []
        unl = m.get("citation_markers_unlinked") or []
        gs = nums(d.get("citation_spans"))
        if not gs:
            continue
        a = nums(spans)
        b = nums(unl)
        rows.append({"doc": doc, "zone": z, "gold_n": len(gs),
                     "spans_n": len(a), "unl_n": len(b), "unl_items": len(unl),
                     "cov_a": len(gs & a) / len(gs), "cov_all": len(gs & (a | b)) / len(gs),
                     "junk": sum(1 for x in spans if JUNK.search((x.get("citation_text") or ""))),
                     "n_span": len(spans),
                     "unl_kinds": dict((k, sum(1 for x in unl if x.get("kind") == k))
                                       for k in set(x.get("kind") for x in unl))})

    def stat(key, sel=None):
        rs = [r for r in rows if (sel is None or sel(r))]
        if not rs:
            return 0, 0, 0.0, 0.0
        return (len(rs), sum(1 for r in rs if r[key] >= 0.8),
                sum(r[key] for r in rs) / len(rs),
                sum(r[key] for r in rs if r["spans_n"] or r["unl_n"]) /
                max(1, sum(1 for r in rs if r["spans_n"] or r["unl_n"])))

    n = len(rows)
    n_pos = sum(1 for r in rows if r["spans_n"])
    n_all = sum(1 for r in rows if r["spans_n"] or r["unl_n"])
    print("gold 有引文句的篇: %d   A 有值 %d   A∪B 有值 %d" % (n, n_pos, n_all))
    print("A 栏 citation_spans: mean_cov(all)=%.1f%%  mean_cov(有值)=%.1f%%  cov>=80%%: %d  spans=%d  junk=%.2f%%"
          % (100 * sum(r["cov_a"] for r in rows) / n,
             100 * sum(r["cov_a"] for r in rows if r["spans_n"]) / max(1, n_pos),
             sum(1 for r in rows if r["cov_a"] >= 0.8),
             sum(r["n_span"] for r in rows),
             100.0 * sum(r["junk"] for r in rows) / max(1, sum(r["n_span"] for r in rows))))
    print("C 栏 含未链接:      mean_cov(all)=%.1f%%  mean_cov(有值)=%.1f%%  cov>=80%%: %d"
          % (100 * sum(r["cov_all"] for r in rows) / n,
             100 * sum(r["cov_all"] for r in rows if r["spans_n"] or r["unl_n"]) / max(1, n_all),
             sum(1 for r in rows if r["cov_all"] >= 0.8)))
    unl_docs = [r for r in rows if r["unl_items"]]
    print("B 栏 未链接: %d 篇 %d 条 (平均 %.1f 条/篇)"
          % (len(unl_docs), sum(r["unl_items"] for r in unl_docs),
             sum(r["unl_items"] for r in unl_docs) / max(1, len(unl_docs))))
    json.dump(rows, io.open(os.path.join(os.path.dirname(__file__), "cov2.json"), "w",
                            encoding="utf-8"), ensure_ascii=False, indent=1)
    for r in sorted(rows, key=lambda r: -r["unl_items"])[:10]:
        print("  %-44s spans=%d unl=%d covA=%.2f covAll=%.2f %s"
              % (r["doc"][:44], r["spans_n"], r["unl_items"], r["cov_a"], r["cov_all"],
                 r["unl_kinds"]))


if __name__ == "__main__":
    main()
