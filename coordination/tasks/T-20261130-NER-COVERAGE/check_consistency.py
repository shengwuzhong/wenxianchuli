#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-20261130-NER-COVERAGE 验收②: ner_lite.json 产物 与 metadata 三键 **逐条** 一致（只读）。

为什么不用 diag_ner.py 里那个 `n3 >= records` —— 它只比条数，不看是谁。
records 全被弃、另塞三条垃圾也能过。这里按 `metapy/entity.py:_merge_records` 的
去重键 (kind, NFKC+去空白+casefold 的 name_model, version, grant_no) 做**集合相等**，
这才是 entity_doc 回写三键时真实成立的不变量:

    metadata.{funding,software,datasets}  ==  ner_lite.json.records 按 kind 分组

任何一侧多/少一条都会被抓出来。另外还核三件事:
  * metadata.funding/software/datasets 的 kind 字段是否与所在键匹配(不能把 dataset 塞 funding)
  * ner_lite.json 的 doc 字段 == 目录名
  * 记录必须非空 name_model(空名记录是坏产物)

用法:
    python .../check_consistency.py [--sample 30] [--seed 20261130] [--json out.json]
    python .../check_consistency.py --all          # 全库(1990 篇), 只读, 约 40s
"""
from __future__ import print_function

import argparse
import io
import json
import os
import random
import re
import sys
import unicodedata

ROOT = "D:/处理工具/2/multidoc-ocr-compare-main"
ZR = (("A", "out"), ("B", os.path.join("zones", "zone_b", "out")))
NER_REL = os.path.join("out_llm_trial", "fds_extract", "ner_lite")
KEYS = ("funding", "software", "datasets")
KIND_OF_KEY = {"funding": "funding", "software": "software", "datasets": "dataset"}


def load(fp):
    try:
        with io.open(fp, encoding="utf-8-sig") as fh:
            return json.load(fh)
    except Exception:
        return None


def sig(rec):
    """与 _merge_records 完全相同的去重键（version/grant_no 可能为 None，统一 str 化才可排序）。"""
    name = rec.get("name_model") or rec.get("name") or rec.get("text") or ""
    norm = re.sub(r"\s+", "", unicodedata.normalize("NFKC", name)).casefold()
    return (str(rec.get("kind")), norm,
            "" if rec.get("version") is None else str(rec.get("version")),
            "" if rec.get("grant_no") is None else str(rec.get("grant_no")))


def check_doc(zone, rel, doc):
    base = os.path.join(ROOT, rel)
    nerd = os.path.join(os.path.dirname(base), NER_REL)
    prod = load(os.path.join(nerd, doc, "ner_lite.json"))
    meta = load(os.path.join(base, doc, "metadata.json"))
    if prod is None or meta is None:
        return {"doc": doc, "zone": zone, "ok": False, "why": u"缺产物或metadata"}
    recs = prod.get("records") or []
    got = {}
    for k in KEYS:
        got[k] = meta.get(k) or []
    probs = []
    if prod.get("doc") != doc:
        probs.append(u"product.doc=%r != 目录名" % prod.get("doc"))
    # 1) 三键按 kind 分组后与 records 集合相等
    for k in KEYS:
        a = sorted(sig(r) for r in got[k] if r.get("kind") == KIND_OF_KEY[k])
        b = sorted(sig(r) for r in recs if r.get("kind") == KIND_OF_KEY[k])
        if a != b:
            only_p = len([x for x in b if x not in a])
            only_m = len([x for x in a if x not in b])
            probs.append(u"%s 不等: records=%d metadata=%d (仅产物有 %d / 仅元数据有 %d)"
                         % (k, len(b), len(a), only_p, only_m))
    # 2) 键内 kind 错位
    for k in KEYS:
        wrong = [r for r in got[k] if r.get("kind") != KIND_OF_KEY[k]]
        if wrong:
            probs.append(u"%s 键里混入 kind=%s 的记录 %d 条"
                         % (k, "|".join(sorted({str(r.get("kind")) for r in wrong})), len(wrong)))
    # 3) 空名记录
    empty = [r for r in recs if not (r.get("name_model") or "").strip()]
    if empty:
        probs.append(u"records 里空 name_model %d 条" % len(empty))
    return {"doc": doc, "zone": zone, "ok": not probs, "why": "; ".join(probs),
            "n_records": len(recs),
            "n_meta3": sum(len(got[k]) for k in KEYS),
            "has_llm": bool([r for r in recs if "llm" in (r.get("sources") or [r.get("source")])])}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", type=int, default=30)
    ap.add_argument("--seed", type=int, default=20261130)
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--json", default="")
    args = ap.parse_args(argv)

    pool = []
    for z, rel in ZR:
        base = os.path.join(ROOT, rel)
        if not os.path.isdir(base):
            continue
        for d in sorted(os.listdir(base)):
            if os.path.isfile(os.path.join(base, d, "metadata.json")):
                pool.append((z, rel, d))

    if args.all:
        pick = pool
        print(u"全库 %d 篇逐条核对…" % len(pick))
    else:
        pick = random.Random(args.seed).sample(pool, min(args.sample, len(pool)))
        print(u"抽样 %d 篇 (%d 篇池, seed=%d) 逐条核对…" % (len(pick), len(pool), args.seed))

    rows = [check_doc(z, rel, d) for z, rel, d in pick]
    bad = [r for r in rows if not r["ok"]]
    print(u"\n结果: 一致 %d/%d = %.2f%%"
          % (len(rows) - len(bad), len(rows), 100.0 * (len(rows) - len(bad)) / max(1, len(rows))))
    print(u"其中 LLM 参与(records 里含 llm 来源) %d 篇" % sum(1 for r in rows if r["has_llm"]))
    print(u"records 合计 %d, metadata 三键合计 %d"
          % (sum(r.get("n_records") or 0 for r in rows), sum(r.get("n_meta3") or 0 for r in rows)))
    for b in bad[:15]:
        print(u"  [不一致] %s %s: %s" % (b["zone"], b["doc"], b["why"]))

    if args.json:
        with io.open(args.json, "w", encoding="utf-8") as fh:
            json.dump({"mode": "all" if args.all else "sample", "n": len(rows),
                       "ok": len(rows) - len(bad), "bad": bad,
                       "rows": rows}, fh, ensure_ascii=False, indent=1)
        print(u"[json] %s" % args.json)
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
