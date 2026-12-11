# -*- coding: utf-8 -*-
"""引文 gold v2 抽样复核（T-20261211-GOLD-CITE-V2）。

从 LLM 取证「通过」的标记里随机抽 N 条，导出可人工核对的清单：
每条给出 doc / 标记 / 引文原文 / 抽取器是否也抽到（仅作参考，不参与判定）。

用法: python sample_review.py --n 30 [--seed 7]
产物: coordination/eval/gold_cite_v2_review.md / .csv
"""
import argparse
import io
import json
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
import direct_accuracy as da  # noqa: E402

V2DIR = os.path.join(ROOT, "coordination", "eval", "gold_cite_v2")
OUT_MD = os.path.join(ROOT, "coordination", "eval", "gold_cite_v2_review.md")
OUT_CSV = os.path.join(ROOT, "coordination", "eval", "gold_cite_v2_review.csv")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=30)
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"),
                             encoding="utf-8"))
    zmap = {d["doc"]: d["zone"] for d in gold.get("docs") or []}
    pool = []
    for fn in sorted(os.listdir(V2DIR)):
        if not fn.endswith(".json"):
            continue
        r = json.load(io.open(os.path.join(V2DIR, fn), encoding="utf-8"))
        doc = r["doc"]
        dd = os.path.join(da.ROOTS[zmap.get(doc, r.get("zone", "A"))], doc)
        try:
            m = json.load(io.open(os.path.join(dd, "metadata.json"), encoding="utf-8"))
        except Exception:
            m = None
        pred = set()
        if m:
            pn, py = da.cite_marks(da.val(m, "citation_spans"))
            pred = pn | py
        gnums = set()
        for x in r.get("gold") or []:
            n, y = da.cite_marks([x])
            gnums |= n | y
        for it in r.get("accepted") or []:
            nums = [int(z) for z in __import__("re").findall(r"\d{1,3}", it.get("mark") or "")]
            if not nums:
                continue
            if all(v in gnums for v in nums):
                continue          # gold 本来就有，不属于「新增」
            pool.append({"doc": doc, "zone": zmap.get(doc, r.get("zone", "A")),
                         "mark": it.get("mark"), "quote": it.get("quote"),
                         "in_pred": all(v in pred for v in nums)})
    random.seed(a.seed)
    sample = random.sample(pool, min(a.n, len(pool)))
    sample.sort(key=lambda x: x["doc"])
    with io.open(OUT_MD, "w", encoding="utf-8", newline="\n") as f:
        f.write("# 引文 gold v2 抽样复核（%d 条 / 池 %d 条）\n\n" % (len(sample), len(pool)))
        f.write("判定列请填 `对` / `错`（错的行说明 LLM 把非引文当成了引文）。\n\n")
        f.write("| # | doc | 标记 | 引文原文 | 抽取器也抽到 | 人工判定 |\n|---|---|---|---|---|---|\n")
        for i, s in enumerate(sample, 1):
            q = (s["quote"] or "").replace("|", "\\|").replace("\n", " ")
            f.write("| %d | %s | %s | %s | %s |  |\n"
                    % (i, s["doc"], s["mark"], q, "是" if s["in_pred"] else "否"))
    with io.open(OUT_CSV, "w", encoding="utf-8", newline="\n") as f:
        f.write("idx,doc,mark,quote,in_pred,verdict\n")
        for i, s in enumerate(sample, 1):
            q = (s["quote"] or "").replace(",", "，").replace("\n", " ")
            f.write("%d,%s,%s,%s,%s,\n" % (i, s["doc"], s["mark"], q, "1" if s["in_pred"] else "0"))
    print("抽样 %d 条（池 %d）→ %s" % (len(sample), len(pool), OUT_MD))
    print("其中抽取器也抽到的占 %.0f%%"
          % (100.0 * sum(1 for s in sample if s["in_pred"]) / max(1, len(sample))))


if __name__ == "__main__":
    main()
