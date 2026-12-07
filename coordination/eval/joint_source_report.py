# -*- coding: utf-8 -*-
"""按来源拆分联合求解的贡献：ocr(页眉) / filename(上传元数据) / ledger(同刊账本)。

输出两段：
  1) 全库：卷/期为空的篇数，以及各来源能补出多少；
  2) gold：只统计「原本为空 -> 被补」的样本，各来源的正确率（分子/分母）。
"""
import io
import json
import os
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))
import direct_accuracy as da
import joint_shadow as js

GOLD = os.path.join(da.ROOT, "coordination", "eval", "eval16_gold.json")


def load_docs():
    docs = []
    for zone, r in da.ROOTS.items():
        if not os.path.isdir(r):
            continue
        for d in sorted(os.listdir(r)):
            fp = os.path.join(r, d, "metadata.json")
            if not os.path.isfile(fp):
                continue
            ap = os.path.join(r, d, "metadata_audit.json")
            try:
                m = json.load(io.open(fp, encoding="utf-8"))
                au = json.load(io.open(ap, encoding="utf-8")) if os.path.isfile(ap) else {}
            except Exception:
                continue
            docs.append((d, zone, m, au))
    return docs


def main():
    docs = load_docs()
    led = js.build_ledger([(m, au) for _, _, m, au in docs])

    # 1) 全库
    by = defaultdict(Counter)
    for d, zone, m, au in docs:
        if str(da.val(m, "document_type") or "article") != "article":
            continue
        r = js.solve(m, au, led)
        for cls, cur, sv, src in (("卷", str(da.val(m, "volume") or ""), r["volume"], r["volume_src"]),
                                   ("期", str(da.val(m, "issue") or ""), r["issue"], r["issue_src"])):
            by[cls]["total"] += 1
            if not cur:
                by[cls]["empty"] += 1
                if sv:
                    by[cls]["fill_" + str(src)] += 1
    print("全库 article：")
    for cls in ("卷", "期"):
        c = by[cls]
        fills = {k[5:]: v for k, v in c.items() if k.startswith("fill_")}
        print("  %s total=%d empty=%d 可补=%s" % (cls, c["total"], c["empty"], fills))

    # 2) gold：原本空 -> 被补
    gold = json.load(io.open(GOLD, encoding="utf-8"))
    agg = defaultdict(lambda: [0, 0, 0])   # [correct, n, regress]
    for d in gold.get("docs") or []:
        pres = d.get("presence") or {}
        dd = os.path.join(da.ROOTS[d["zone"]], d["doc"])
        fp = os.path.join(dd, "metadata.json")
        if not os.path.isfile(fp):
            continue
        try:
            m = json.load(io.open(fp, encoding="utf-8"))
            au = json.load(io.open(os.path.join(dd, "metadata_audit.json"), encoding="utf-8"))
        except Exception:
            continue
        r = js.solve(m, au, led)
        for cls, gf in (("卷", "volume"), ("期", "issue")):
            if pres.get(cls) != "present":
                continue
            cur = da.val(m, gf)
            sv = r["volume"] if cls == "卷" else r["issue"]
            src = r["volume_src"] if cls == "卷" else r["issue_src"]
            if da.els(cur):
                if sv and not da.same(cls, d.get(gf), sv):
                    agg[(cls, "were_nonempty")][2] += 1
                continue
            if not sv:
                continue
            ok = da.same(cls, d.get(gf), sv)
            key = (cls, str(src))
            agg[key][0] += 1 if ok else 0
            agg[key][1] += 1

    print()
    print("gold：原本为空、被联合求解补出 —— 按来源的正确率")
    for k, v in sorted(agg.items()):
        if k[1] == "were_nonempty":
            print("  已有值但会被改：%d 篇（这些是潜在回退，需逐条看）" % v[2])
            continue
        print("  %s src=%-8s 正确 %d/%d" % (k[0], k[1], v[0], v[1]))


if __name__ == "__main__":
    main()
