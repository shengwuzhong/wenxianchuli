# -*- coding: utf-8 -*-
"""T-20261201-JP-CITE-BLOCK 诊断: 「正文有 ^{n} 上标引文但 citation_spans 为空」为何没抽。

复刻 `metapy/cspan.cspan_doc` 的收集段(不调用它, 避免写盘), 打印决定数字式总开关的四个量:
n_num([n] 方括号候选) / n_sup(^{n} 上标候选) / n_fn(脚注块行首编号) / max_num(文献表最大编号),
以及 references 是否带 num。据此判断卡在哪个闸门。

用法: python diag_sup.py [--docs a,b,c] [--limit 12]
"""
import argparse
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, WT)

from metapy.common import FOOTNOTE_CITE, NUMERIC_CITE_MIN  # noqa: E402
from metapy.cspan import (NUM_LOOSE, SUP_LOOSE, _ref_pages, _sentences,  # noqa: E402
                          _RefIndex)


def _L(p):
    with io.open(p, encoding="utf-8-sig") as f:
        return json.load(f)


def probe(dd):
    meta = _L(os.path.join(dd, "metadata.json"))
    refs = meta.get("references") or []
    udir = os.path.join(dd, "unified")
    if not os.path.isdir(udir):
        return None
    pages = sorted(int(m.group(1)) for m in
                   (re.match(r"page_(\d+)\.json$", f) for f in os.listdir(udir)) if m)
    pdata = {p: _L(os.path.join(udir, "page_%d.json" % p)) for p in pages}
    ref_pages = set(_ref_pages(pdata, pages))
    n_num = n_sup = n_fn = 0
    sup_samples, bracket_samples = [], []
    for p in pages:
        if p in ref_pages:
            continue
        for u in pdata[p].get("unified") or []:
            if (u.get("cross_page") or {}).get("role") == "head":
                continue
            if u.get("type") == "Footnote":
                n_fn += len(FOOTNOTE_CITE.findall((u.get("main_text") or "")))
                continue
            if u.get("type") != "Text":
                continue
            t = (u.get("main_text") or "").strip()
            if not t:
                continue
            n_num += len(NUM_LOOSE.findall(t))
            for m in SUP_LOOSE.finditer(t):
                n_sup += 1
                if len(sup_samples) < 3:
                    sup_samples.append(t[max(0, m.start() - 20):m.end() + 10])
            for m in NUM_LOOSE.finditer(t):
                if len(bracket_samples) < 3:
                    bracket_samples.append(t[max(0, m.start() - 20):m.end() + 10])
    ridx = _RefIndex(refs)
    numeric_on = (n_num + n_sup) >= NUMERIC_CITE_MIN and (n_num + n_sup) > n_fn
    return {"refs": len(refs), "refs_with_num": sum(1 for r in refs if isinstance(r.get("num"), int)),
            "max_num": ridx.max_num, "n_num": n_num, "n_sup": n_sup, "n_fn": n_fn,
            "numeric_on": numeric_on, "sup": sup_samples, "bracket": bracket_samples}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--docs", default="")
    ap.add_argument("--limit", type=int, default=12)
    a = ap.parse_args()
    pool = json.loads(io.open(os.path.join(HERE, "probe_cache.json"), encoding="utf-8").read()) \
        if os.path.isfile(os.path.join(HERE, "probe_cache.json")) else None
    docs = [x.strip() for x in a.docs.split(",") if x.strip()]
    if not docs and pool:
        docs = [x["doc"] for x in pool["命中篇明细"] if x["sup"]][:a.limit]
    for d in docs:
        for zone, base in (("A", "out"), ("B", os.path.join("zones", "zone_b", "out"))):
            dd = os.path.join(WT, base, d)
            if not os.path.isdir(dd):
                continue
            r = probe(dd)
            if not r:
                continue
            print("%s %-42s refs=%-3d(num %-3d) max=%-3d n_num=%-3d n_sup=%-3d n_fn=%-3d on=%s"
                  % (zone, d[:42], r["refs"], r["refs_with_num"], r["max_num"],
                     r["n_num"], r["n_sup"], r["n_fn"], r["numeric_on"]))
            for s in r["sup"]:
                print("      SUP %r" % s)
            break
    return 0


if __name__ == "__main__":
    sys.exit(main())
