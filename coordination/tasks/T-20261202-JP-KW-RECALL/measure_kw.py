# -*- coding: utf-8 -*-
"""KW-RECALL 验收测量: 在 gold 295 篇上按当前代码重算 keywords, 报 R/P 与 FP 风险。

只读 unified, 不写 out/。
"""
import io, json, os, re, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)
from metapy.issue import scan_keywords, collect_source


def load_pred(zone, doc):
    rel = "out" if zone == "A" else os.path.join("zones", "zone_b", "out")
    fp = os.path.join(ROOT, rel, doc, "metadata.json")
    return (json.load(io.open(fp, encoding="utf-8")), os.path.join(ROOT, rel, doc)) if os.path.isfile(fp) else (None, None)


def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination/eval/eval16_gold.json"), encoding="utf-8"))
    tp = fn = fp_ = 0
    fn_docs, fp_docs = [], []
    for d in gold["docs"]:
        pres = (d.get("presence") or {}).get("关键词")
        m, dd = load_pred(d["zone"], d["doc"])
        if m is None:
            continue
        pages, pdata, _, _ = collect_source(dd, m)
        k, ke = scan_keywords(pdata, pages)[:2]
        pred = bool(k)
        if pres == "present" and pred:
            tp += 1
        elif pres == "present" and not pred:
            fn += 1
            fn_docs.append(d["doc"])
        elif pres in ("absent_in_source", "unknown") and pred:
            fp_ += 1
            fp_docs.append(d["doc"])
    P = tp / float(tp + fp_) if tp + fp_ else 0
    R = tp / float(tp + fn) if tp + fn else 0
    F = 2 * P * R / (P + R) if P + R else 0
    print("gold present=%d  TP=%d FP=%d FN=%d" % (tp + fn, tp, fp_, fn))
    print("P=%.1f%% R=%.1f%% F1=%.1f%%" % (P * 100, R * 100, F * 100))
    print("FN 明细:", fn_docs)
    print("FP 明细:", fp_docs)


if __name__ == "__main__":
    main()
