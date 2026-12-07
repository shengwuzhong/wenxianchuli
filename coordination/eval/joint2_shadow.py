# -*- coding: utf-8 -*-
"""联合求解 shadow：只读现有产物 + 账本，输出「会补什么」与 gold 上的正确率。

不改 out/、不改 metapy 之外的任何东西（本轮只调用 metapy.joint / metapy.ledger）。
"""
import io
import json
import os
import sys
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
from metapy import joint as J  # noqa: E402
from metapy import ledger as L  # noqa: E402
import direct_accuracy as da  # noqa: E402

GOLD = os.path.join(ROOT, "coordination", "eval", "eval16_gold.json")
CACHE = os.path.join(ROOT, "coordination", "eval", "joint_ledger.json")
OUT = os.path.join(ROOT, "coordination", "eval", "joint2_shadow.json")

FIELD_ZH = {"volume": "卷", "issue": "期", "year": "出版年", "pages": "页码"}


def load_all():
    docs = []
    for zone, rel in da.ROOTS.items():
        if not os.path.isdir(rel):
            continue
        for d in sorted(os.listdir(rel)):
            dd = os.path.join(rel, d)
            mp = os.path.join(dd, "metadata.json")
            ap = os.path.join(dd, "metadata_audit.json")
            if not os.path.isfile(mp):
                continue
            try:
                meta = json.load(io.open(mp, encoding="utf-8"))
                audit = json.load(io.open(ap, encoding="utf-8")) if os.path.isfile(ap) else {}
            except Exception:
                continue
            docs.append((zone, d, dd, meta, audit))
    return docs


def main():
    docs = load_all()
    led = L.build_from_metadata([(m, a) for _, _, _, m, a in docs])
    try:
        L.save(led, CACHE)
    except Exception:
        pass
    print("ledger journals=%d  docs=%d" % (led.size(), len(docs)))

    # 全库: 会补多少（只填空值）
    fills = Counter()
    changes = Counter()
    for zone, doc, dd, meta, audit in docs:
        if str(da.val(meta, "document_type") or "article") != "article":
            continue
        res = J.solve(meta, audit, led, doc, only_fill=True)
        for f in J.FIELDS:
            cur = da.val(meta, f)
            dec = res[f]
            if cur in (None, "") and dec.get("value") not in (None, ""):
                fills[(f, dec.get("source"))] += 1
            elif cur not in (None, "") and dec.get("would_be") \
                    and str(dec["would_be"]["value"]) != str(cur):
                changes[(f, dec["would_be"]["source"])] += 1

    # gold: 只填空值时的正确率
    gold = json.load(io.open(GOLD, encoding="utf-8"))
    acc = defaultdict(lambda: [0, 0])       # (field, source) -> [correct, filled]
    regress = 0
    for d in gold.get("docs") or []:
        pres = d.get("presence") or {}
        if not pres:
            continue
        rel = da.ROOTS[d["zone"]]
        dd = os.path.join(rel, d["doc"])
        if not os.path.isfile(os.path.join(dd, "metadata.json")):
            continue
        try:
            meta = json.load(io.open(os.path.join(dd, "metadata.json"), encoding="utf-8"))
            audit = json.load(io.open(os.path.join(dd, "metadata_audit.json"), encoding="utf-8"))
        except Exception:
            continue
        res = J.solve(meta, audit, led, d["doc"], only_fill=True)
        for f in J.FIELDS:
            cur = da.val(meta, f)
            dec = res[f]
            zh = FIELD_ZH[f]
            if cur not in (None, ""):
                continue
            gv = d.get("volume" if f == "volume" else f)
            if pres.get(zh) != "present" or dec.get("value") in (None, ""):
                continue
            ok = da.same(zh, gv, dec["value"])
            key = (f, str(dec.get("source")))
            acc[key][0] += 1 if ok else 0
            acc[key][1] += 1

    report = {"ledger_journals": led.size(), "docs": len(docs),
              "fills": {"%s/%s" % k: v for k, v in fills.items()},
              "would_change": {"%s/%s" % k: v for k, v in changes.items()},
              "gold_fill_accuracy": {"%s/%s" % k: {"correct": v[0], "n": v[1]} for k, v in acc.items()}}
    with io.open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")

    print("\n全库「只填空值」预计补出：")
    for (f, src), n in sorted(fills.items(), key=lambda kv: -kv[1]):
        print("  %-8s %-10s %d" % (FIELD_ZH[f], src, n))
    print("\ngold 上「原本为空 -> 被补」的正确率：")
    for (f, src), (ok, n) in sorted(acc.items()):
        print("  %-8s %-10s %d/%d" % (FIELD_ZH[f], src, ok, n))
    print("\njson:", OUT)


if __name__ == "__main__":
    main()
