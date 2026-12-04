# -*- coding: utf-8 -*-
"""扩标：从「12-04 新批」抽 300 篇 + 生成盲标视图（不读 metadata、不碰 out/ 的写）。

人群定义：用 11:00 的只读快照 corpus_direct_audit.csv 里 id 在 03309..05411 的 article 文档，
          与回填无关（回填只改 metadata.json，不改 unified/）。
分层：刊代码 top15 / other  ×  (volume, keywords, funding) 三个位
分配：按层比例分配 300，每层至少 1，余数给最大层；种子 20261204。
产物：
  coordination/eval/expand300/sample.csv
  coordination/eval/expand300/manifest.json
  coordination/eval/expand300/blind/<doc>.json   （只含页文本与页图路径）
"""
import csv
import io
import json
import os
import random
import re
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SNAP = os.path.join(ROOT, "coordination", "eval", "corpus_direct_audit.csv")
OUTDIR = os.path.join(ROOT, "coordination", "eval", "expand300")
BLIND = os.path.join(OUTDIR, "blind")
SEED = 20261204
TARGET = 300
LO, HI = 3309, 5411


def main():
    os.makedirs(BLIND, exist_ok=True)
    rows = list(csv.DictReader(io.open(SNAP, encoding="utf-8")))
    pop = []
    for r in rows:
        m = re.match(r"^(\d{5})_", r["doc"])
        if not m:
            continue
        if LO <= int(m.group(1)) <= HI:
            pop.append(r)
    codes = Counter(r["doc"].split("_")[1] if len(r["doc"].split("_")) > 1 else "?" for r in pop)
    top = [c for c, _ in codes.most_common(15)]

    def stratum(r):
        code = r["doc"].split("_")[1] if len(r["doc"].split("_")) > 1 else "?"
        cb = "top15" if code in top else "other"
        flags = "".join("1" if r[f] == "direct" else "0" for f in ("volume", "keywords", "funding"))
        return "%s|%s" % (cb, flags)

    buckets = defaultdict(list)
    for r in pop:
        buckets[stratum(r)].append(r)

    total = len(pop)
    alloc = {}
    for k, v in buckets.items():
        alloc[k] = max(1, int(round(TARGET * len(v) / float(total))))
    # 校正到 TARGET
    while sum(alloc.values()) > TARGET:
        k = max(alloc, key=lambda x: alloc[x])
        if alloc[k] > 1:
            alloc[k] -= 1
        else:
            break
    while sum(alloc.values()) < TARGET:
        k = max(buckets, key=lambda x: len(buckets[x]) - alloc.get(x, 0))
        alloc[k] = alloc.get(k, 0) + 1

    rnd = random.Random(SEED)
    picked = []
    for k, v in sorted(buckets.items()):
        n = min(alloc[k], len(v))
        picked.extend(rnd.sample(v, n))

    with io.open(os.path.join(OUTDIR, "sample.csv"), "w", encoding="utf-8", newline="\n") as f:
        w = csv.writer(f)
        w.writerow(["doc", "zone", "stratum", "volume", "keywords", "funding", "journal", "issue", "pages"])
        for r in picked:
            w.writerow([r["doc"], r["zone"], stratum(r), r["volume"], r["keywords"],
                        r["funding"], r["journal"], r["issue"], r["pages"]])

    made = 0
    for r in picked:
        zone, doc = r["zone"], r["doc"]
        rel = "out" if zone == "A" else os.path.join("zones", "zone_b", "out")
        dd = os.path.join(ROOT, rel, doc)
        ud = os.path.join(dd, "unified")
        pages = []
        if os.path.isdir(ud):
            names = sorted([n for n in os.listdir(ud) if re.match(r"page_\d+\.json$", n)],
                           key=lambda x: int(re.findall(r"\d+", x)[0]))
            for n in names:
                try:
                    j = json.load(io.open(os.path.join(ud, n), encoding="utf-8"))
                except Exception:
                    continue
                bl = j.get("unified")
                txt = "\n".join(str(b.get("main_text") or "") for b in bl) if isinstance(bl, list) else ""
                pages.append({"page": j.get("page"), "text": txt})
        rec = {"doc": doc, "zone": zone, "pages": pages,
               "page_images": ["pages/page_%d.jpg" % (p["page"] - 1 if isinstance(p.get("page"), int) and p["page"] >= 1 else p["page"]) if isinstance(p.get("page"), int) else "pages/page_0.jpg"
                               for p in pages]}
        with io.open(os.path.join(BLIND, doc + ".json"), "w", encoding="utf-8", newline="\n") as f:
            json.dump(rec, f, ensure_ascii=False)
        made += 1

    manifest = {
        "seed": SEED, "target": TARGET, "population": total,
        "population_rule": "corpus_direct_audit.csv 中 id 在 %d..%d 的 article 文档（11:00 只读快照）" % (LO, HI),
        "strata": {k: {"pool": len(v), "alloc": alloc.get(k, 0)} for k, v in sorted(buckets.items())},
        "picked": len(picked), "blind_views": made,
        "note": "盲标视图只含页文本，不含 metadata；回填只改 metadata，故与回填并行安全",
    }
    with io.open(os.path.join(OUTDIR, "manifest.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")
    print("population=%d picked=%d blind=%d strata=%d" % (total, len(picked), made, len(buckets)))
    print("written:", OUTDIR)


if __name__ == "__main__":
    main()
