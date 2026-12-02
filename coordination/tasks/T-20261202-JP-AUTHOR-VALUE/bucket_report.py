# -*- coding: utf-8 -*-
"""分桶终表: 回刷前后各桶篇数 + 上限证据(失败里多少是召回型)。

桶定义(逐篇, 优先级从上到下):
  ok            多重集全等
  extra_only    金标作者全在, 只多了非姓名条目(形态/关键词碎片)
  missing_only  少了金标作者, 没有多余条目
  both          既少人又多余条
  prefix_only   只差角色前缀(非/正/学/院長) —— 回刷后应转入 ok
"""
import collections
import io
import json
import os
import sys

ROOT = r"D:\处理工具\2\multidoc-ocr-compare-main"
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
from metapy.front import filter_author_entries, collect_keyword_set, _author_entry_clean  # noqa: E402
from eval_16class import fold, load_pred                                                  # noqa: E402

BK = os.path.join(ROOT, "coordination", "backups", "T-20261202-JP-AUTHOR-VALUE")
ZONES = {"A": os.path.join(ROOT, "out"), "B": os.path.join(ROOT, "zones", "zone_b", "out")}


def bucket(gv, pv):
    g = [fold(x) for x in gv if fold(x)]
    p = [fold(x) for x in pv if fold(x)]
    if sorted(g) == sorted(p):
        return "ok"
    gs, ps = set(g), set(p)
    miss = [x for x in g if x not in ps]
    extra = [x for x in p if x not in gs]
    if not miss:
        return "extra_only"
    if not extra:
        return "missing_only"
    # 只差前缀: 每个 miss 都能由某个 extra 剥前缀得到
    if len(miss) == len(extra) and all(
            any(_author_entry_clean(e) and fold(_author_entry_clean(e)) == m for e in extra) for m in miss):
        return "prefix_only"
    return "both"


def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"), encoding="utf-8"))
    before, after = collections.Counter(), collections.Counter()
    n = 0
    recall_only = []
    for d in gold.get("docs") or []:
        if (d.get("presence") or {}).get("作者") != "present":
            continue
        m, _ = load_pred(d.get("zone"), d.get("doc"))
        if m is None:
            continue
        # 回刷前名单: 从备份读(未回刷的文档直接用当前)
        bp = os.path.join(BK, d.get("zone", "A"), d["doc"], "metadata.json")
        src = json.load(io.open(bp, encoding="utf-8")) if os.path.isfile(bp) else m
        old = [a.get("name") for a in (src.get("authors") or []) if isinstance(a, dict)]
        new = [a.get("name") for a in (m.get("authors") or []) if isinstance(a, dict)]
        if not old and not new:
            continue
        n += 1
        gv = d.get("authors_normalized") or d.get("authors") or []
        b0 = bucket(gv, old)
        b1 = bucket(gv, new)
        before[b0] += 1
        after[b1] += 1
        if b1 != "ok":
            gset = set(fold(x) for x in gv if fold(x))
            pset = set(fold(x) for x in new if fold(x))
            miss = [x for x in gv if fold(x) not in pset]
            recall_only.append((d["doc"], b1, len(miss), len(gv)))
    print("作者 TP = %d" % n)
    for tag, c in (("回刷前", before), ("回刷后", after)):
        print("%s: " % tag + " ".join("%s=%d" % (k, c[k]) for k in
                                      ("ok", "extra_only", "prefix_only", "missing_only", "both")))
    print("回刷后仍不等的 %d 篇里, 有金标作者缺失的 = %d 篇 (占 %.1f%%, 属召回侧, 本任务不动)" % (
        sum(v for k, v in after.items() if k != "ok"),
        len([x for x in recall_only if x[2] > 0]),
        100.0 * len([x for x in recall_only if x[2] > 0]) / max(1, sum(v for k, v in after.items() if k != "ok"))))
    print("纯「只多不少」残留 = %d 篇" % after.get("extra_only", 0))
    for doc, b, n_miss, n_g in recall_only:
        if b == "extra_only":
            print("  extra_only", doc, "gold=%d" % n_g)


if __name__ == "__main__":
    main()
