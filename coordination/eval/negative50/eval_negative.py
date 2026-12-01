# -*- coding: utf-8 -*-
"""用负样本量化两类错误。

A) 误报(false positive): 金标说"原文无"，抽取却给了值。
B) 疑似漏抽: 负样本候选池里"正文提到触发词"的那批，如果抽取输出为空，
   说明规则/词典没覆盖到 —— 这是召回缺口，不是"原文无"。

未复核(verdict=null)的样本单独统计，不与 confirmed_negative 混算。
"""
from __future__ import annotations

import argparse
import io
import json
import os

FIELDS = ("funding", "software", "datasets")


def _load(fp):
    return json.load(io.open(fp, encoding="utf-8-sig"))


def _val(m, k):
    v = m.get(k)
    if isinstance(v, dict):
        v = v.get("value")
    if v is None:
        return []
    return v if isinstance(v, list) else [v]


def ner_entities(root, doc):
    """ner_lite 侧实体（若存在）。"""
    fp = os.path.join(root, doc, "ner_lite.json")
    if not os.path.isfile(fp):
        return None
    try:
        j = _load(fp)
    except Exception:
        return None
    rows = j.get("records") if isinstance(j, dict) else None
    return rows if isinstance(rows, list) else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--neg", default="coordination/eval/negative50/negative50.json")
    ap.add_argument("--out", default="out")
    ap.add_argument("--ner-root", default="out_llm_trial/fds_extract/ner_lite")
    ap.add_argument("--json", default=None)
    a = ap.parse_args()

    neg = _load(a.neg)
    docs = neg.get("docs") or []
    confirmed = [d for d in docs if d.get("verdict") == "confirmed_negative"]
    unreviewed = [d for d in docs if d.get("verdict") is None]

    def audit(rows, label):
        res = {"label": label, "n": len(rows), "per_field": {}}
        for f in FIELDS:
            fp_docs, seen_ner = [], 0
            for r in rows:
                doc = r["doc"]
                fp = os.path.join(a.out, doc, "metadata.json")
                if not os.path.isfile(fp):
                    continue
                try:
                    m = _load(fp)
                except Exception:
                    continue
                mv = _val(m, f)
                nv = ner_entities(a.ner_root, doc)
                if nv:
                    seen_ner += 1
                    hit = [x for x in nv if isinstance(x, dict) and x.get("kind") == f]
                    if hit:
                        mv = list(mv) + hit
                if mv:
                    fp_docs.append({"doc": doc, "value": mv[:3],
                                    "from_ner": bool(nv and [x for x in nv
                                                             if isinstance(x, dict)
                                                             and x.get("kind") == f])})
            res["per_field"][f] = {
                "false_positive_docs": len(fp_docs),
                "fp_rate": round(100.0 * len(fp_docs) / max(1, len(rows)), 1),
                "examples": fp_docs[:5],
                "docs_with_ner_file": seen_ner,
            }
        return res

    report = {
        "negative_set": a.neg,
        "sampling": neg.get("sampling"),
        "A_confirmed": audit(confirmed, "confirmed_negative"),
        "A_unreviewed": audit(unreviewed, "unreviewed(provisional)"),
        "B_suspects": [],
    }

    # B) 疑似漏抽：候选池里"正文有触发词"但抽取为空
    suspects = neg.get("suspects_excluded") or []
    missed = []
    for s in suspects:
        doc = s.get("doc")
        fp = os.path.join(a.out, doc, "metadata.json")
        if not os.path.isfile(fp):
            continue
        try:
            m = _load(fp)
        except Exception:
            continue
        empty = all(not _val(m, f) for f in FIELDS)
        if empty:
            missed.append({"doc": doc, "hits": s.get("hits"),
                           "evidence": s.get("evidence")})
    report["B_suspects"] = {
        "suspect_docs": len(suspects),
        "suspect_but_output_empty": len(missed),
        "rate": round(100.0 * len(missed) / max(1, len(suspects)), 1),
        "examples": missed[:10],
    }

    txt = json.dumps(report, ensure_ascii=False, indent=1)
    if a.json:
        os.makedirs(os.path.dirname(a.json) or ".", exist_ok=True)
        io.open(a.json, "w", encoding="utf-8").write(txt)
    print(txt)


if __name__ == "__main__":
    main()
