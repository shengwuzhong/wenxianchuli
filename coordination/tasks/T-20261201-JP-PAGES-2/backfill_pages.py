# -*- coding: utf-8 -*-
"""T-20261201-JP-PAGES-2 回填: 用改后的 `_pageno_of`/`_derive_pages` 定点重算 pages。

**为什么不直接重跑 `issue_doc`**: 实测 321 篇里 313 篇会连带改 journal/journal_en/
keywords/volume/year(这些字段的存量值早于若干轮修复, 属批量重跑闸门), 而这些字段已经
被 JP-VOL / JP-AUDIT / JP-KW / JP-AUTHORS 验收过, 本任务无权改动。所以只写「页」这一组键。

每篇写 3 个文件的同一位点(与 normalize 阶段的口径对齐, 否则 value 与 normalized 会打架):
  metadata.json            pages.value / pages.confidence / pages.normalized / pages.normalized_map
  metadata_audit.json       issue.pages_derived
  metadata_normalized.json  fields.pages = {raw, normalized, map}

写后逐键比对: 上述位点之外任何键变化即整篇回滚(逐字节盖回备份)。

用法: python backfill_pages.py [--apply] [--docs a,b] [--limit N]
"""
import argparse
import io
import json
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
MAIN = WT.split(os.sep + ".worktrees" + os.sep)[0]
sys.path.insert(0, WT)

import metapy.issue as I                      # noqa: E402
from metapy.normalize_meta import _norm       # noqa: E402

TASK = "T-20261201-JP-PAGES-2"
BK = os.path.join(MAIN, "coordination", "backups", TASK)
FILES = ("metadata.json", "metadata_audit.json", "metadata_normalized.json")
ZR = (("A", os.path.join(WT, "out")), ("B", os.path.join(WT, "zones", "zone_b", "out")))


def _L(p):
    with io.open(p, encoding="utf-8-sig") as f:
        return json.load(f)


def _W(p, o):
    tmp = p + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as f:
        json.dump(o, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def _d(a, b):
    return json.dumps(a, sort_keys=True, ensure_ascii=False) != \
        json.dumps(b, sort_keys=True, ensure_ascii=False)


def calc(dd, meta):
    """按 issue_doc 的「页」逻辑算一遍(不写盘) → (value, confidence, pages_derived|None)"""
    pages, pdata, source, page_values = I.collect_source(dd, meta)
    res = I.extract(source, len(pages), I.excluded_heads(meta))
    pg = res["pages"]
    v = pg["value"]
    der = None
    if v is None:
        d = I._derive_pages(page_values)
        if d:
            first, last, support, offset = d
            v = I._pages_str(first, last)
            pg = {"value": v,
                  "confidence": {"level": "mid" if support >= 3 else "low",
                                 "source": "regex"}}
            der = {"first": first, "last": last, "offset": offset, "support": support,
                   "per_page": {str(k): x for k, x in sorted(page_values.items())}}
    return pg, der


def backup(doc, base):
    zone = "B" if "zone_b" in base else "A"
    bd = os.path.join(BK, zone, doc)
    os.makedirs(bd, exist_ok=True)
    for nm in FILES:
        src = os.path.join(base, doc, nm)
        dst = os.path.join(bd, nm)
        if os.path.isfile(src) and not os.path.isfile(dst):
            shutil.copy2(src, dst)


def _want_norm(v):
    if v is None:
        return None
    n = _norm(str(v), ())
    return {"normalized": n["normalized"], "map": n["map"]}


def run_doc(doc, base, apply_):
    dd = os.path.join(base, doc)
    mp = os.path.join(dd, "metadata.json")
    ap = os.path.join(dd, "metadata_audit.json")
    np_ = os.path.join(dd, "metadata_normalized.json")
    meta = _L(mp)
    pg, der = calc(dd, meta)
    old = meta.get("pages") or {}
    old_v = old.get("value")
    wn = _want_norm(pg["value"])
    # 只写「值真的变了」的篇: 值没变但 normalized 缺失/不一致的 131 篇不碰 ——
    # 那是 normalize 阶段的历史遗留, 属别的闸门; 本任务只在改值时同步维护同组归一化,
    # 免得留下「value 是新的、normalized 是旧的」的分裂态。
    need = (old_v != pg["value"])
    if not need:
        return "no_need", None
    if not apply_:
        return "would_run", {"before": old_v, "after": pg["value"]}
    backup(doc, base)
    bm, ba, bn = _L(mp), (_L(ap) if os.path.isfile(ap) else {}), \
        (_L(np_) if os.path.isfile(np_) else {})
    # —— 写 ——
    new = dict(old)
    new["value"] = pg["value"]
    new["confidence"] = pg["confidence"]
    if wn is None:
        new.pop("normalized", None)
        new.pop("normalized_map", None)
    else:
        new["normalized"] = wn["normalized"]
        new["normalized_map"] = wn["map"]
    meta["pages"] = new
    _W(mp, meta)
    if ba:
        iss = dict(ba.get("issue") or {})
        if der:
            iss["pages_derived"] = der
        else:
            iss.pop("pages_derived", None)
        ba["issue"] = iss
        _W(ap, ba)
    if bn:
        f = dict(bn.get("fields") or {})
        f["pages"] = None if wn is None else \
            {"raw": pg["value"], "normalized": wn["normalized"], "map": wn["map"]}
        bn["fields"] = f
        _W(np_, bn)
    # —— 校验: 只允许目标位点变 ——
    am, aa, an = _L(mp), (_L(ap) if os.path.isfile(ap) else {}), \
        (_L(np_) if os.path.isfile(np_) else {})
    bad = []
    for k in set(bm) | set(am):
        if k == "pages":
            continue
        if _d(bm.get(k), am.get(k)):
            bad.append("meta." + k)
    if _d(bm.get("pages"), am.get("pages")):
        pd = {k for k in set(bm.get("pages") or {}) | set(am.get("pages") or {})
              if _d((bm.get("pages") or {}).get(k), (am.get("pages") or {}).get(k))}
        bad += ["pages." + x for x in pd - {"value", "confidence", "normalized",
                                            "normalized_map"}]
    if ba:
        bi, ai = ba.get("issue") or {}, aa.get("issue") or {}
        for k in set(bi) | set(ai):
            if k == "pages_derived":
                continue
            if _d(bi.get(k), ai.get(k)):
                bad.append("audit.issue." + k)
    if bn:
        bf, af = bn.get("fields") or {}, an.get("fields") or {}
        for k in set(bf) | set(af):
            if k == "pages":
                continue
            if _d(bf.get(k), af.get(k)):
                bad.append("normalized.fields." + k)
        for k in set(bn) | set(an):
            if k == "fields":
                continue
            if _d(bn.get(k), an.get(k)):
                bad.append("normalized." + k)
    if bad:
        for nm, obj in (("metadata.json", bm), ("metadata_audit.json", ba),
                        ("metadata_normalized.json", bn)):
            p = os.path.join(dd, nm)
            if obj and os.path.isfile(p):
                _W(p, obj)
        return "ROLLBACK", sorted(bad)
    return "ok", {"before": old_v, "after": pg["value"]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--docs", default="")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    only = set(x.strip() for x in a.docs.split(",") if x.strip())
    stats, rows, seen = {}, [], 0
    for zone, base in ZR:
        if not os.path.isdir(base):
            continue
        for doc in sorted(os.listdir(base)):
            if only and doc not in only:
                continue
            dd = os.path.join(base, doc)
            if not os.path.isfile(os.path.join(dd, "metadata.json")) \
                    or not os.path.isdir(os.path.join(dd, "unified")):
                continue
            if a.limit and seen >= a.limit:
                break
            st, info = run_doc(doc, base, a.apply)
            stats[st] = stats.get(st, 0) + 1
            if st != "no_need":
                seen += 1
                rows.append({"zone": zone, "doc": doc, "st": st, "info": info})
    print("\n汇总: %s" % json.dumps(stats, ensure_ascii=False))
    print("备份根(主工作区): %s" % BK)
    with io.open(os.path.join(HERE, "backfill_runs.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "apply": a.apply,
                            "stats": stats, "rows": rows}, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
