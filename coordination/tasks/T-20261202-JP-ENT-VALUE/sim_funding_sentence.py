# -*- coding: utf-8 -*-
"""模拟：基金按「原文整句」作为值，能覆盖多少 gold。

不改任何代码，只复用 metapy.entity 的取块/断句/判定函数，对 gold 里
基金 present 的文档算：gold 句子集合 vs 规则能命中的句子集合（fold 后）。
"""
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)

from metapy import entity as E  # noqa: E402
from coordination.eval.eval_16class import fold  # noqa: E402


def sentences(blocks):
    out = []
    for b in blocks:
        for sent in E._split_sents(b["text"]):
            s = sent.strip()
            if s and E._is_funding_sent(s):
                out.append(s)
    # 折叠后去重
    seen, uniq = set(), []
    for s in out:
        k = fold(s)
        if k not in seen:
            seen.add(k)
            uniq.append(s)
    return uniq


def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"),
                             encoding="utf-8"))
    n_docs = n_ok = 0
    rows = []
    for d in gold.get("docs") or []:
        if (d.get("presence") or {}).get("基金") != "present":
            continue
        zone, doc = d.get("zone"), d.get("doc")
        root = E.out_root_for(zone) if hasattr(E, "out_root_for") else None
        base = os.path.join(ROOT, "out" if zone == "A" else os.path.join("zones", "zone_b", "out"))
        if not os.path.isdir(base):
            continue
        blocks = E.load_body_blocks(doc, base, include_ref=True, types=None)
        if not blocks:
            continue
        pred = sentences(blocks)
        gv = d.get("funding_normalized") or d.get("funding") or []
        gs = [str(x) for x in gv if str(x).strip()]
        n_docs += 1
        gp = sorted(fold(x) for x in gs)
        pp = sorted(fold(x) for x in pred)
        ok = gp == pp
        if ok:
            n_ok += 1
        rows.append({"doc": doc, "ok": ok, "n_gold": len(gs), "n_pred": len(pred),
                     "gold": gs, "pred": pred})
    print("funding sentence-mode: %d/%d = %.1f%%" % (n_ok, n_docs, 100.0 * n_ok / max(1, n_docs)))
    # 细分：gold 句子是否被 pred 命中（不看多产）
    hit = sum(1 for r in rows if all(fold(g) in [fold(p) for p in r["pred"]] for g in r["gold"]))
    only_extra = sum(1 for r in rows
                     if all(fold(g) in [fold(p) for p in r["pred"]] for g in r["gold"])
                     and r["n_pred"] > r["n_gold"])
    print("  gold 全命中(允许多产): %d; 其中仅因多产而失败: %d" % (hit, only_extra))
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sim_funding_sentence.json")
    with io.open(out, "w", encoding="utf-8") as fh:
        json.dump(rows, fh, ensure_ascii=False, indent=1)
    for r in rows:
        if not r["ok"] and r["n_pred"] > r["n_gold"]:
            print("  多产:", r["doc"], "G", [x[:40] for x in r["gold"]], "P", [x[:40] for x in r["pred"]][:4])


if __name__ == "__main__":
    main()
