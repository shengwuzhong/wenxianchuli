# -*- coding: utf-8 -*-
"""T-20261201-JP-AUTHORS-FIX: 把扩表后的机构串清洗回刷到全库 metadata。

只动四个白名单键(其余一律不碰, 写后逐键比对, 越界整篇回滚):
  affiliations                : clean_affiliations()(剥标记 + 丢假机构 + 去重)
  affiliations_normalized     : 同上
  authors[].affiliation       : clean_affiliation_text()(只剥标记, 不丢整条 ——
  authors[].affiliation_normalized  作者归属是快照, 整条丢会变成无归属)
为什么不能跑 normalize_doc: 它会连带 enrich_authors / resolve_citations /
normalize_refs, 属批量重跑闸门, 会破已过验收的 JP-AUTHORS 与 JP-CITE 口径。

用法: python backfill_affil.py [--apply] [--n N]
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

from metapy.common import clean_affiliation_text, clean_affiliations  # noqa: E402

TASK = "T-20261201-JP-AUTHORS-FIX"
BK = os.path.join(MAIN, "coordination", "backups", TASK)
FIELDS = ("affiliations", "affiliations_normalized")


def _L(p):
    with io.open(p, encoding="utf-8-sig") as f:
        return json.load(f)


def _W(p, o):
    tmp = p + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as f:
        json.dump(o, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def plan(meta):
    """算出四个键的目标值 → (新 meta 副本, 变更说明 dict)。不写盘。"""
    out = json.loads(json.dumps(meta, ensure_ascii=False))   # 深拷贝
    chg = {}
    for f in FIELDS:
        old = meta.get(f)
        if not isinstance(old, list):
            continue
        new = clean_affiliations(old)
        if new != old:
            chg[f] = {"n_old": len(old), "n_new": len(new)}
            out[f] = new
    for i, au in enumerate(out.get("authors") or []):
        if not isinstance(au, dict):
            continue
        for f in ("affiliation", "affiliation_normalized"):
            v = au.get(f)
            if not v:
                continue
            nv = clean_affiliation_text(v)
            if nv != v:
                chg.setdefault("authors[].%s" % f, 0)
                chg["authors[].%s" % f] += 1
                au[f] = nv
    return out, chg


def run_doc(doc, base, apply_, zone):
    dd = os.path.join(base, doc)
    mp = os.path.join(dd, "metadata.json")
    if not os.path.isfile(mp):
        return "no_meta", None
    meta = _L(mp)
    out, chg = plan(meta)
    if not chg:
        return "unchanged", None
    if not apply_:
        return "would_write", chg
    bd = os.path.join(BK, zone, doc)
    os.makedirs(bd, exist_ok=True)
    dst = os.path.join(bd, "metadata.json")
    if not os.path.isfile(dst):
        shutil.copy2(mp, dst)
    before = _L(mp)
    _W(mp, out)
    after = _L(mp)

    def _d(a, b):
        return json.dumps(a, sort_keys=True, ensure_ascii=False) != \
            json.dumps(b, sort_keys=True, ensure_ascii=False)

    diff = {k for k in set(before) | set(after) if _d(before.get(k), after.get(k))}
    if diff - set(FIELDS) - {"authors"}:
        _W(mp, before)
        return "ROLLBACK", sorted(diff)
    # authors 段允许变, 但只能变 affiliation 两个子键
    if "authors" in diff:
        for a0, b0 in zip(before.get("authors") or [], after.get("authors") or []):
            sub = {k for k in set(a0) | set(b0) if _d(a0.get(k), b0.get(k))}
            if sub - {"affiliation", "affiliation_normalized"}:
                _W(mp, before)
                return "ROLLBACK", ["authors." + x for x in sorted(sub)]
    return "written", chg


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--n", type=int, default=0)
    a = ap.parse_args()
    stats, rows, chgsum = {}, [], {}
    seen, stop = 0, False
    for zone, base in (("A", os.path.join(WT, "out")),
                       ("B", os.path.join(WT, "zones", "zone_b", "out"))):
        if stop or not os.path.isdir(base):
            continue
        for doc in sorted(os.listdir(base)):
            if not os.path.isfile(os.path.join(base, doc, "metadata.json")):
                continue
            if a.n and seen >= a.n:
                stop = True
                break
            seen += 1
            st, chg = run_doc(doc, base, a.apply, zone)
            stats[st] = stats.get(st, 0) + 1
            if st in ("would_write", "written", "ROLLBACK"):
                rows.append({"zone": zone, "doc": doc, "st": st, "chg": chg})
                for k in (chg or {}):
                    chgsum[k] = chgsum.get(k, 0) + 1
    print("\n汇总: %s" % json.dumps(stats, ensure_ascii=False))
    print("键级变更分布: %s" % json.dumps(chgsum, ensure_ascii=False))
    print("备份根(主工作区): %s" % BK)
    with io.open(os.path.join(HERE, "backfill_runs.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "apply": a.apply,
                            "stats": stats, "chgsum": chgsum, "rows": rows},
                           ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
