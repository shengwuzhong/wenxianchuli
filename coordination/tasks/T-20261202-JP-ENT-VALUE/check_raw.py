# -*- coding: utf-8 -*-
"""T-20261202-JP-ENT-VALUE 抽检：raw 是否真是原文形态 + 20 篇人工抽检清单。

两项：
  A. 全量自检：每条记录的 raw 必须能在其所在 unified 块里找到（原文原样），
     找不到的列出（LLM 记录的 slice 有可能来自跨块拼接）。
  B. 抽检：从三类各抽若干篇（固定种子），输出 gold vs raw 对照，供人工判读。
"""
import io
import json
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)

from metapy import entity as E  # noqa: E402

FIELDS = (("基金", "funding"), ("软件", "software"), ("数据集", "datasets"))


def blocks_of(base, doc):
    idx = {}
    for b in E.load_body_blocks(doc, base, include_ref=True,
                                types=E.CONTENT_TYPES | {"Caption", "Table"}):
        idx.setdefault(b["uid"], b["text"])
    return idx


def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"),
                             encoding="utf-8"))
    bad, total = [], 0
    pool = []
    for cls, f in FIELDS:
        for d in gold.get("docs") or []:
            if (d.get("presence") or {}).get(cls) != "present":
                continue
            zone, doc = d.get("zone"), d.get("doc")
            base = os.path.join(ROOT, "out" if zone == "A" else os.path.join("zones", "zone_b", "out"))
            mp = os.path.join(base, doc, "metadata.json")
            if not os.path.isfile(mp):
                continue
            m = json.load(io.open(mp, encoding="utf-8"))
            recs = m.get(f) or []
            if not recs:
                continue
            bidx = blocks_of(base, doc)
            uall = "\n".join(bidx.values())
            for r in recs:
                total += 1
                raw = r.get("raw") or ""
                if not raw:
                    bad.append({"doc": doc, "cls": cls, "why": "raw 为空",
                                "name": r.get("name_model")})
                    continue
                hit_uid = False
                for loc in r.get("locations") or []:
                    for seg in loc.get("segments") or []:
                        t = bidx.get(seg.get("uid")) or ""
                        if raw in t:
                            hit_uid = True
                if not hit_uid and raw not in uall:
                    bad.append({"doc": doc, "cls": cls, "why": "raw 不在原文块",
                                "raw": raw, "name": r.get("name_model")})
            pool.append({"cls": cls, "doc": doc, "zone": zone,
                         "gold": [str(x) for x in (d.get(f + "_normalized") or d.get(f) or [])],
                         "pred": [{"name": r.get("name_model"), "raw": r.get("raw"),
                                   "sources": r.get("sources")} for r in recs]})
    print("记录 %d 条，raw 不在原文 %d 条" % (total, len(bad)))
    for b in bad[:10]:
        print("  ", b)

    random.seed(20261202)
    picked, seen = [], set()
    for cls, _f in FIELDS:
        cand = [p for p in pool if p["cls"] == cls and p["doc"] not in seen]
        random.shuffle(cand)
        for p in cand[:7]:
            picked.append(p)
            seen.add(p["doc"])
    # 再补到 20
    rest = [p for p in pool if p["doc"] not in seen]
    random.shuffle(rest)
    picked += rest[:max(0, 20 - len(picked))]
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "spotcheck20.json")
    with io.open(out, "w", encoding="utf-8") as fh:
        json.dump({"raw_not_in_text": bad, "picked": picked}, fh, ensure_ascii=False, indent=1)
    print("抽检 %d 篇 -> %s" % (len(picked), out))
    for p in picked:
        print("=", p["cls"], p["doc"])
        print("   gold:", [g[:60] for g in p["gold"]][:4])
        print("   pred:", [(x["name"], x["raw"]) for x in p["pred"]][:4])


if __name__ == "__main__":
    main()
