# -*- coding: utf-8 -*-
"""批测抽检清单生成器（Integrator 用，只读 out/，不写产物）。

用法:
  python coordination/eval/batch_spotcheck.py --n 20 --since-min 120 --out coordination/eval/spotcheck_batch.csv
  python coordination/eval/batch_spotcheck.py --docs-file docs.txt --out /tmp/x.csv

产出: CSV(utf-8-sig, 可直接 Excel 打开) —— 每篇一行, 带人工判定列(留空待填)。
判定口径见 coordination/eval/BATCH-CHECK.md。
"""
import argparse
import csv
import glob
import io
import json
import os
import random
import time


def find_docs(root, since_ts=None):
    out = []
    for zone, base in (("A", os.path.join(root, "out")), ("B", os.path.join(root, "zones", "zone_b", "out"))):
        for mp in glob.glob(os.path.join(base, "*", "metadata.json")):
            if since_ts and os.path.getmtime(mp) < since_ts:
                continue
            out.append((zone, os.path.basename(os.path.dirname(mp)), mp))
    return out


def _v(m, k):
    x = m.get(k)
    if isinstance(x, dict):
        return x.get("value")
    return x


def _names(lst):
    out = []
    for x in (lst or []):
        if isinstance(x, dict):
            out.append(str(x.get("name") or x.get("name_model") or x.get("raw") or ""))
        else:
            out.append(str(x))
    return " / ".join([y for y in out if y])[:120]


def row_of(zone, doc, mp):
    m = json.load(io.open(mp, encoding="utf-8"))
    flags = m.get("quality_flags") or []
    spans = m.get("citation_spans") or []
    unlinked = m.get("citation_markers_unlinked") or []
    return {
        "zone": zone, "doc": doc,
        "标题": (_v(m, "title") or "")[:80],
        "作者": _names(m.get("authors"))[:100],
        "机构": _names(m.get("affiliations"))[:100],
        "期刊": (_v(m, "journal") or "")[:60],
        "卷": _v(m, "volume") or "", "期": _v(m, "issue") or "",
        "页码": _v(m, "pages") or "", "年": _v(m, "year") or "",
        "摘要首80": (_v(m, "abstract") or "")[:80],
        "关键词": _names(m.get("keywords"))[:80],
        "引文span": len(spans), "未链接标记": len(unlinked),
        "参考文献": len(m.get("references") or []),
        "flags": ",".join(flags)[:100],
        "标题正确": "", "作者正确": "", "机构正确": "", "刊年卷期页正确": "",
        "摘要正确": "", "引文正确": "", "备注": "",
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--seed", type=int, default=20261203)
    ap.add_argument("--since-min", type=int, default=0, help="只抽最近 N 分钟内写过 metadata 的篇")
    ap.add_argument("--docs-file", help="显式文档列表(每行 doc 或 zone/doc)")
    ap.add_argument("--out", default="coordination/eval/spotcheck_batch.csv")
    ap.add_argument("--root", default=os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    a = ap.parse_args()

    since = (time.time() - a.since_min * 60) if a.since_min else None
    docs = find_docs(a.root, since)
    if a.docs_file:
        want = [x.strip() for x in io.open(a.docs_file, encoding="utf-8") if x.strip()]
        picked = []
        for w in want:
            for z, d, mp in docs:
                if d == w or ("%s/%s" % (z, d)) == w:
                    picked.append((z, d, mp)); break
        docs = picked
    else:
        docs.sort(key=lambda x: x[1])
        random.Random(a.seed).shuffle(docs)
        docs = docs[: a.n]

    rows = [row_of(z, d, mp) for z, d, mp in docs]
    os.makedirs(os.path.dirname(os.path.abspath(a.out)) or ".", exist_ok=True)
    with io.open(a.out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]) if rows else [])
        w.writeheader()
        w.writerows(rows)
    print("wrote %d rows -> %s" % (len(rows), a.out))


if __name__ == "__main__":
    main()
