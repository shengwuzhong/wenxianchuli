# -*- coding: utf-8 -*-
"""把 LLM 取证结果合成为 gold v2，并对比「旧 gold / 新 gold」下的召回与严格准确率。

输入：coordination/eval/gold_cite_v2/<doc>.json（每篇：gold 原标记 + accepted 标记+原文引文）
输出：
  - coordination/eval/eval16_gold_cite_v2.json（只把 citation_spans 扩成并集，其余字段原样）
  - coordination/eval/gold_cite_v2_report.json（逐篇：旧/新标记集合、pred、召回、多余率）

用法: python build_gold_v2.py [--write]
"""
import argparse
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
import direct_accuracy as da  # noqa: E402

GOLD = os.path.join(ROOT, "coordination", "eval", "eval16_gold.json")
V2DIR = os.path.join(ROOT, "coordination", "eval", "gold_cite_v2")
OUT_GOLD = os.path.join(ROOT, "coordination", "eval", "eval16_gold_cite_v2.json")
OUT_REP = os.path.join(ROOT, "coordination", "eval", "gold_cite_v2_report.json")


def nums_of(xs):
    n, y = da.cite_marks(xs)
    return n | y


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args()
    gold = json.load(io.open(GOLD, encoding="utf-8"))
    recs = {}
    if os.path.isdir(V2DIR):
        for fn in os.listdir(V2DIR):
            if fn.endswith(".json"):
                r = json.load(io.open(os.path.join(V2DIR, fn), encoding="utf-8"))
                recs[r["doc"]] = r
    rows = []
    added_total = 0
    for d in gold.get("docs") or []:
        if (d.get("presence") or {}).get("引文句") != "present":
            continue
        gs = da.els(d.get("citation_spans"))
        if not gs:
            continue
        r = recs.get(d["doc"])
        old = nums_of(gs)
        if r:
            new_marks = set()
            for it in r.get("accepted") or []:
                for z in re.findall(r"\d{1,3}", it.get("mark") or ""):
                    v = int(z)
                    if 1 <= v <= 2030:
                        new_marks.add(v)
            new = old | new_marks
        else:
            new = old
        added = len(new - old)
        added_total += added
        dd = os.path.join(da.ROOTS[d["zone"]], d["doc"])
        try:
            m = json.load(io.open(os.path.join(dd, "metadata.json"), encoding="utf-8"))
        except Exception:
            m = None
        pv = da.cite_marks(da.val(m, "citation_spans") if m else None)
        pset = pv[0] | pv[1]

        def cov(g):
            return round(len(pset & g) / float(len(g)), 3) if g else 0.0

        def extra(g):
            return round(len(pset - g) / float(len(g)), 3) if g else 0.0

        rows.append({"doc": d["doc"], "zone": d["zone"], "gold_old_n": len(old),
                     "gold_new_n": len(new), "added": added, "pred_n": len(pset),
                     "recall_old": cov(old), "recall_new": cov(new),
                     "extra_old": extra(old), "extra_new": extra(new)})
    n = len(rows)
    sum_old = sum(r["recall_old"] for r in rows)
    sum_new = sum(r["recall_new"] for r in rows)
    ex_old = sum(r["extra_old"] for r in rows)
    ex_new = sum(r["extra_new"] for r in rows)
    rep = {"docs": n, "docs_with_v2": len(recs), "marks_added": added_total,
           "mean_recall_old": round(sum_old / n, 4), "mean_recall_new": round(sum_new / n, 4),
           "mean_extra_old": round(ex_old / n, 4), "mean_extra_new": round(ex_new / n, 4),
           "rows": rows}
    if a.write:
        for d in gold.get("docs") or []:
            if (d.get("presence") or {}).get("引文句") != "present":
                continue
            r = recs.get(d.get("doc"))
            if not r or not da.els(d.get("citation_spans")):
                continue
            exist = nums_of(da.els(d.get("citation_spans")))
            for it in r.get("accepted") or []:
                for z in re.findall(r"\d{1,3}", it.get("mark") or ""):
                    v = int(z)
                    if 1 <= v <= 2030 and v not in exist:
                        d["citation_spans"].append("^{%d)}" % v)
                        exist.add(v)
        with io.open(OUT_GOLD, "w", encoding="utf-8", newline="\n") as f:
            json.dump(gold, f, ensure_ascii=False, indent=1)
            f.write("\n")
        print("written gold v2:", OUT_GOLD)
    with io.open(OUT_REP, "w", encoding="utf-8", newline="\n") as f:
        json.dump(rep, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")
    print("篇数 %d（有 v2 取证 %d）| 新增标记 %d" % (n, len(recs), added_total))
    print("平均召回 %.4f -> %.4f | 平均多余率 %.4f -> %.4f"
          % (rep["mean_recall_old"], rep["mean_recall_new"],
             rep["mean_extra_old"], rep["mean_extra_new"]))
    print("written:", OUT_REP)


if __name__ == "__main__":
    main()
