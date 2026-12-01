# -*- coding: utf-8 -*-
"""T-20261130-JP-CITE 阶段2：预览回刷会新增的 citation_spans（不写 out/）。

用途：误报抽检。把命中篇的新 span 逐条导出到 preview.json，供人工/代理逐条核对原文。
用法：
  python preview_cite.py                 # 全部命中篇 -> preview.json
  python preview_cite.py --sample 20     # 定种子抽 20 篇 -> preview.json + fp_split_*.json
"""
from __future__ import print_function

import argparse
import io
import json
import os
import random
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, WT)

ZROOT = [("A", os.path.join(WT, "out")), ("B", os.path.join(WT, "zones", "zone_b", "out"))]


def scan():
    out = []
    for z, root in ZROOT:
        if not os.path.isdir(root):
            continue
        for md in sorted(os.listdir(root)):
            fp = os.path.join(root, md, "metadata.json")
            if not os.path.isfile(fp):
                continue
            try:
                d = json.load(io.open(fp, encoding="utf-8"))
            except Exception:
                continue
            if (d.get("citation_spans") or []) or (d.get("footnote_refs") or []):
                continue
            if not (d.get("references") or []):
                continue
            out.append((z, md, fp))
    return out


def run_one(z, doc, fp):
    from metapy import cspan
    src = os.path.dirname(fp)
    tmp = tempfile.mkdtemp(prefix="pv_")
    try:
        dst = os.path.join(tmp, doc)
        os.makedirs(dst)
        shutil.copy(fp, dst)
        shutil.copytree(os.path.join(src, "unified"), os.path.join(dst, "unified"))
        buf = io.StringIO()
        old = sys.stdout
        sys.stdout = buf
        try:
            cspan.cspan_doc(doc, tmp)
        finally:
            sys.stdout = old
        after = json.load(io.open(os.path.join(dst, "metadata.json"), encoding="utf-8"))
        return after.get("citation_spans") or []
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", type=int, default=0)
    ap.add_argument("--seed", type=int, default=20261201)
    ap.add_argument("--groups", type=int, default=2)
    a = ap.parse_args(argv)

    pool = scan()
    hits = []
    for z, doc, fp in pool:
        sp = run_one(z, doc, fp)
        if sp:
            hits.append({"zone": z, "doc": doc, "spans": sp})
    print("命中 %d 篇；span 总数 %d" % (len(hits), sum(len(h["spans"]) for h in hits)))

    if a.sample:
        random.seed(a.seed)
        pick = hits[:]
        random.shuffle(pick)
        pick = pick[:a.sample]
    else:
        pick = hits
    pick.sort(key=lambda h: (h["zone"], h["doc"]))

    out = []
    for h in pick:
        out.append({"zone": h["zone"], "doc": h["doc"], "n_spans": len(h["spans"]),
                    "spans": [{"page": s["page"], "uid": s["uid"], "kind": s["kind"],
                               "citation_text": s.get("citation_text"),
                               "sentence": (s.get("sentence") or "")[:200],
                               "confidence": s.get("confidence")} for s in h["spans"]]})
    p = os.path.join(HERE, "preview.json")
    with io.open(p, "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("预览 -> %s（%d 篇 / %d 条 span）"
          % (p, len(out), sum(x["n_spans"] for x in out)))

    if a.groups and a.sample:
        per = (len(out) + a.groups - 1) // a.groups
        for gi in range(a.groups):
            g = out[gi * per:(gi + 1) * per]
            if not g:
                continue
            gp = os.path.join(HERE, "fp_split_%d.json" % (gi + 1))
            with io.open(gp, "w", encoding="utf-8", newline="\n") as f:
                json.dump([{"zone": x["zone"], "doc": x["doc"]} for x in g],
                          f, ensure_ascii=False, indent=1)
            print("  组%d: %d 篇 -> %s" % (gi + 1, len(g), os.path.basename(gp)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
