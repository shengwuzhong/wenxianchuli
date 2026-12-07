# -*- coding: utf-8 -*-
"""把 283 篇标注集的直取准确率外推到全库（后分层加权 + Wilson CI）。

口径：
  1) 逐篇按 document_type 分 article / 非 article 两层；
  2) 层内直取准确率（复用 direct_accuracy.same 的判定）；
  3) 全库加权估计 = Σ 全库层占比 × 层内准确率；
  4) CI：对主导层用 Wilson，非 article 层 n 小，单列并标注不确定性。
"""
import io
import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
import direct_accuracy as da  # noqa: E402

GOLD = os.path.join(ROOT, "coordination", "eval", "eval16_gold.json")
CORPUS = os.path.join(ROOT, "coordination", "eval", "corpus_profile.json")


def wilson(k, n, z=1.959963984540054):
    if n == 0:
        return (None, None)
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    r = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (max(0.0, (c - r) / d), min(1.0, (c + r) / d))


def main():
    gold = json.load(io.open(GOLD, encoding="utf-8"))
    docs = [d for d in (gold.get("docs") or []) if d.get("presence")]
    # 全库分层占比
    prof = json.load(io.open(CORPUS, encoding="utf-8"))
    tot = prof["total"]
    w_art = prof["by_type"].get("article", 0) / float(tot)
    w_non = 1.0 - w_art

    res = {}
    for cls, gfield, pfield, _ in da.CLASSES:
        per = {"article": [0, 0], "non": [0, 0]}
        for d in docs:
            gp = (d.get("presence") or {}).get(cls)
            if gp != "present":
                continue
            zone, doc = d.get("zone"), d.get("doc")
            dd = os.path.join(da.ROOTS[zone], doc)
            ft = da.fold(da.doc_text(dd))
            if not ft:
                continue
            try:
                m = json.load(io.open(os.path.join(dd, "metadata.json"), encoding="utf-8"))
            except Exception:
                continue
            pv = da.val(m, pfield)
            traceable = (any(da.hit(ft, x) >= 0.6 for x in da.els(pv)[:3])
                         if (cls == "期刊" and da.els(pv)) else True)
            ok = bool(da.els(pv)) and da.same(cls, d.get(gfield), pv) and traceable
            layer = "article" if str(d.get("document_type") or "article") == "article" else "non"
            per[layer][1] += 1
            if ok:
                per[layer][0] += 1
        (ka, na), (kn, nn) = per["article"], per["non"]
        acc_a = ka / na if na else None
        acc_n = kn / nn if nn else None
        est = None
        if acc_a is not None and acc_n is not None:
            est = w_art * acc_a + w_non * acc_n
        elif acc_a is not None:
            est = acc_a
        (lo, hi) = wilson(ka, na) if na else (None, None)
        res[cls] = {"article": {"k": ka, "n": na, "acc": acc_a},
                    "non_article": {"k": kn, "n": nn, "acc": acc_n},
                    "corpus_estimate": est,
                    "article_ci": [lo, hi]}
        print("%-8s article %4d/%-4d=%6s  non %3d/%-3d=%6s  全库估计 %6s  (article CI %s)" % (
            cls, ka, na, "-" if acc_a is None else "%.1f%%" % (100 * acc_a),
            kn, nn, "-" if acc_n is None else "%.1f%%" % (100 * acc_n),
            "-" if est is None else "%.1f%%" % (100 * est),
            "-" if lo is None else "[%.1f, %.1f]" % (100 * lo, 100 * hi)))

    out = {"corpus_total": tot, "article_share": w_art, "rows": res,
           "weighting": "后分层：article 与 非article 两层按全库占比加权",
           "caveat": "非 article 层 gold 仅 %d 篇，该层估计的 CI 很宽" % sum(
               v["non_article"]["n"] for v in res.values())}
    p = os.path.join(ROOT, "coordination", "eval", "corpus_extrapolation.json")
    with io.open(p, "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")
    print("\nwritten:", p)


if __name__ == "__main__":
    main()
