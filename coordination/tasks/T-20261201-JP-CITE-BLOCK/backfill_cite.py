# -*- coding: utf-8 -*-
"""T-20261201-JP-CITE-BLOCK: 给「正文有 ^{n} 上标引文但 citation_spans 为空」的篇补跑 cspan。

只处理双空池里「有 references 且正文有上标候选」的篇(本轮 96 篇), 其余一律不碰:
  - 无 references 的 648 篇: cspan_doc 第一条就 return, 补跑无意义(结构性双空);
  - 有 refs 但正文无任何引文形态的 100 篇: 原文事实, 补跑只会空转。

写后逐键比对, 只允许 `citation_spans` 与 `generated`(时间戳)变化 + audit 的 `cspan` 段变化,
其余任何键变化即整篇回滚。

用法: python backfill_cite.py [--apply] [--docs a,b] [--limit N]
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

from metapy.cspan import SUP_LOOSE, _ref_pages, cspan_doc  # noqa: E402

TASK = "T-20261201-JP-CITE-BLOCK"
BK = os.path.join(MAIN, "coordination", "backups", TASK)


def _L(p):
    with io.open(p, encoding="utf-8-sig") as f:
        return json.load(f)


def _W(p, o):
    tmp = p + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as f:
        json.dump(o, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def _has_sup(dd):
    """→ (n_num, n_sup, n_fn): 方括号候选 / 上标候选 / 脚注编号候选"""
    udir = os.path.join(dd, "unified")
    if not os.path.isdir(udir):
        return 0, 0, 0
    pages = sorted(int(f[5:-5]) for f in os.listdir(udir)
                   if f.startswith("page_") and f.endswith(".json"))
    pdata = {p: _L(os.path.join(udir, "page_%d.json" % p)) for p in pages}
    rp = set(_ref_pages(pdata, pages))
    n_num = n_sup = n_fn = 0
    from metapy.common import FOOTNOTE_CITE
    from metapy.cspan import NUM_LOOSE
    for p in pages:
        if p in rp:
            continue
        for u in pdata[p].get("unified") or []:
            if (u.get("cross_page") or {}).get("role") == "head":
                continue
            t = u.get("main_text") or ""
            if u.get("type") == "Footnote":
                n_fn += len(FOOTNOTE_CITE.findall(t))
            elif u.get("type") == "Text":
                n_num += len(NUM_LOOSE.findall(t))
                n_sup += len(SUP_LOOSE.findall(t))
    return n_num, n_sup, n_fn


def redo(doc, base, apply_):
    """把本任务已补出的篇**重算**一遍(判据收紧后要重跑, 否则旧误报会留库)。

    先把 `citation_spans` 复位成 [], 再让 cspan_doc 重算 —— 保证是"重算"不是"叠加"。
    重算后若一条不剩, 把 `citations_missing` 按备份里的原始 flags 加回去。
    """
    mp = os.path.join(base, doc, "metadata.json")
    meta = _L(mp)
    if not meta.get("citation_spans"):
        return "no_span", None
    if not apply_:
        return "would_redo", None
    before = _L(mp)
    meta["citation_spans"] = []
    _W(mp, meta)
    cspan_doc(doc, base)
    after = _L(mp)
    if not after.get("citation_spans"):
        bk = os.path.join(BK, "B" if "zone_b" in base else "A", doc, "metadata.json")
        if os.path.isfile(bk):
            after["quality_flags"] = _L(bk).get("quality_flags") or []
            _W(mp, after)

    def _d(a, b):
        return json.dumps(a, sort_keys=True, ensure_ascii=False) != \
            json.dumps(b, sort_keys=True, ensure_ascii=False)

    diff = {k for k in set(before) | set(after) if _d(before.get(k), after.get(k))}
    if diff - {"citation_spans", "generated", "quality_flags"}:
        _W(mp, before)
        return "ROLLBACK", sorted(diff)
    return "redone", {"n_spans": len(after.get("citation_spans") or [])}


def fix_flag(doc, base, apply_):
    """`quality_flags` 里的 `citations_missing` 由 normalize 写; 本任务不跑 normalize
    (属批量重跑闸门), 但 citation_spans 一旦非空, 这个标记必然错 —— 定点摘掉。
    只摘这一个 flag, 其余 flag 一个不动(幂等: 摘过就没有了)。"""
    mp = os.path.join(base, doc, "metadata.json")
    meta = _L(mp)
    flags = meta.get("quality_flags") or []
    if "citations_missing" not in flags or not meta.get("citation_spans"):
        return "no_need"
    if not apply_:
        return "would_fix_flag"
    bd = os.path.join(BK, "B" if "zone_b" in base else "A", doc)
    os.makedirs(bd, exist_ok=True)
    dst = os.path.join(bd, "metadata.json")
    if not os.path.isfile(dst):
        shutil.copy2(mp, dst)
    before = _L(mp)
    meta["quality_flags"] = [f for f in flags if f != "citations_missing"]
    _W(mp, meta)
    after = _L(mp)
    diff = {k for k in set(before) | set(after)
            if json.dumps(before.get(k), sort_keys=True, ensure_ascii=False)
            != json.dumps(after.get(k), sort_keys=True, ensure_ascii=False)}
    if diff - {"quality_flags"}:
        _W(mp, before)
        return "ROLLBACK"
    return "flag_fixed"


def run_doc(doc, base, apply_):
    dd = os.path.join(base, doc)
    mp = os.path.join(dd, "metadata.json")
    ap = os.path.join(dd, "metadata_audit.json")
    if not os.path.isfile(mp):
        return "no_meta", None
    meta = _L(mp)
    if meta.get("citation_spans") or meta.get("footnote_refs"):
        return "not_pool", None
    if not meta.get("references"):
        return "no_refs", None
    n_num, n_sup, n_fn = _has_sup(dd)
    if not (n_num or n_sup):
        return "no_sup", None
    if not apply_:
        return "would_run", {"n_num": n_num, "n_sup": n_sup, "n_fn": n_fn,
                             "n_refs": len(meta.get("references") or [])}
    before = _L(mp)
    baudit = _L(ap) if os.path.isfile(ap) else {}
    cspan_doc(doc, base)
    after = _L(mp)
    aaudit = _L(ap) if os.path.isfile(ap) else {}

    def _d(a, b):
        return json.dumps(a, sort_keys=True, ensure_ascii=False) != \
            json.dumps(b, sort_keys=True, ensure_ascii=False)

    diff = {k for k in set(before) | set(after) if _d(before.get(k), after.get(k))}
    bad = diff - {"citation_spans", "generated"}
    adiff = {k for k in set(baudit) | set(aaudit) if _d(baudit.get(k), aaudit.get(k))}
    # audit 侧允许 cspan 段与 generated(save_audit 的写入时间戳)
    if bad or (adiff - {"cspan", "generated"}):
        _W(ap, baudit)
        _W(mp, before)
        return "ROLLBACK", sorted(bad | {"audit." + x for x in (adiff - {"cspan", "generated"})})
    n_new = len(after.get("citation_spans") or [])
    if not n_new:
        # 补跑完还是 0 条(闸门开了但没对上号/被作者块过滤挡掉) —— 不算修好, 但要落盘
        return "still_empty", None
    return "filled", {"n_sup": n_sup, "n_spans": n_new}


def backup(doc, base):
    zone = "B" if "zone_b" in base else "A"
    bd = os.path.join(BK, zone, doc)
    os.makedirs(bd, exist_ok=True)
    for nm in ("metadata.json", "metadata_audit.json"):
        src = os.path.join(base, doc, nm)
        dst = os.path.join(bd, nm)
        if os.path.isfile(src) and not os.path.isfile(dst):
            shutil.copy2(src, dst)


def _main_redo(a):
    """重算本任务 filled 过的篇(从 backfill_runs.jsonl 取名单)。"""
    runs = [json.loads(l) for l in
            io.open(os.path.join(HERE, "backfill_runs.jsonl"), encoding="utf-8") if l.strip()]
    filled = []
    for r in runs:
        for x in r.get("rows") or []:
            if x["st"] == "filled" and [x["zone"], x["doc"]] not in filled:
                filled.append([x["zone"], x["doc"]])
    print("待重算: %d 篇" % len(filled))
    stats, rows = {}, []
    for zone, doc in filled:
        base = os.path.join(WT, "out") if zone == "A" \
            else os.path.join(WT, "zones", "zone_b", "out")
        st, info = redo(doc, base, a.apply)
        stats[st] = stats.get(st, 0) + 1
        rows.append({"zone": zone, "doc": doc, "st": st, "info": info})
    print("汇总: %s" % json.dumps(stats, ensure_ascii=False))
    with io.open(os.path.join(HERE, "redo_runs.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "apply": a.apply,
                            "stats": stats, "rows": rows}, ensure_ascii=False) + "\n")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--docs", default="")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--redo-filled", action="store_true",
                    help="重算本任务已补出的篇(判据收紧后用, 会先复位 span 再重跑)")
    a = ap.parse_args()
    if a.redo_filled:
        return _main_redo(a)
    only = set(x.strip() for x in a.docs.split(",") if x.strip())
    stats, rows = {}, []
    seen = 0
    for zone, base in (("A", os.path.join(WT, "out")),
                       ("B", os.path.join(WT, "zones", "zone_b", "out"))):
        if not os.path.isdir(base):
            continue
        for doc in sorted(os.listdir(base)):
            if only and doc not in only:
                continue
            if a.limit and seen >= a.limit:
                break
            if not os.path.isfile(os.path.join(base, doc, "metadata.json")):
                continue
            # 先判池, 再备份(避免给不处理的篇留无意义副本)
            meta = _L(os.path.join(base, doc, "metadata.json"))
            if meta.get("citation_spans") or meta.get("footnote_refs") \
                    or not meta.get("references"):
                # 已非空的篇仍要补一次 flag 修正(幂等): 上一轮 cspan 写过 span 但没动 flags
                st = fix_flag(doc, base, a.apply)
                if st != "no_need":
                    stats[st] = stats.get(st, 0) + 1
                    rows.append({"zone": zone, "doc": doc, "st": st, "info": None})
                else:
                    stats["not_pool"] = stats.get("not_pool", 0) + 1
                continue
            n_num, n_sup, n_fn = _has_sup(os.path.join(base, doc))
            if not (n_num or n_sup):
                stats["no_sup"] = stats.get("no_sup", 0) + 1
                continue
            seen += 1
            if a.apply:
                backup(doc, base)
            st, info = run_doc(doc, base, a.apply)
            stats[st] = stats.get(st, 0) + 1
            if st in ("filled", "still_empty", "ROLLBACK", "would_run"):
                rows.append({"zone": zone, "doc": doc, "st": st, "info": info})
    print("\n汇总: %s" % json.dumps(stats, ensure_ascii=False))
    print("命中明细: %d 篇" % len(rows))
    print("备份根(主工作区): %s" % BK)
    with io.open(os.path.join(HERE, "backfill_runs.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "apply": a.apply,
                            "stats": stats, "rows": rows}, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
