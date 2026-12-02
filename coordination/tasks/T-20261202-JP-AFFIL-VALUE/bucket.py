# -*- coding: utf-8 -*-
"""T-20261202-JP-AFFIL-VALUE / 分桶。

对「gold present 且 pred 非空」的机构 TP 逐条对比，按值级 strict 口径
(eval_16class.fold + 多重集全等) 判对错，并把失败样本归桶。

用法: python bucket.py
"""
import collections
import io
import json
import os
import re
import sys

ROOT = r"D:\处理工具\2\multidoc-ocr-compare-main"
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
from eval_16class import fold, load_pred  # noqa: E402

ADDR = re.compile(u"〒|\\d{3}[-－]\\d{4}|都道府県|市[^\\s]{0,6}[区町村]|丁目|番地")
PAREN_NOTE = re.compile(u"[（(](?:現所属|所属|当時|現在|兼|併任|客員|非常勤|名誉)[^（()）]{0,30}[)）]")


def els(v):
    from eval_16class import elements
    return elements(v, True)


def sim(a, b):
    import difflib
    return difflib.SequenceMatcher(None, fold(a), fold(b)).ratio()


def classify(gv, pv):
    g = [x for x in gv if x.strip()]
    p = [x for x in pv if x.strip()]
    gf = [fold(x) for x in g]
    pf = [fold(x) for x in p]
    if sorted(gf) == sorted(pf):
        return "ok", ""
    # 1) 一条 pred 里并了多条 gold(多机构合并)
    for px in p:
        hit = [gx for gx in g if fold(gx) and fold(gx) in fold(px) and fold(gx) != fold(px)]
        if len(hit) >= 2:
            return "merged", "pred 含 %d 条 gold" % len(hit)
    # 2) pred 带地址/邮编而 gold 没有(或反之)
    for px in p:
        if ADDR.search(px) and not any(fold(px) in fold(gx) for gx in g):
            return "address", px[:60]
    # 3) 括号注解
    for px in p:
        if PAREN_NOTE.search(px):
            return "paren_note", px[:60]
    # 4) gold 是 pred 的子串(gold 截断 / pred 多带修饰)
    for gx in g:
        for px in p:
            fg, fp = fold(gx), fold(px)
            if fg and fg in fp and fg != fp:
                return "truncated", "gold『%s』⊂ pred『%s』" % (gx[:40], px[:60])
    # 5) 分隔符(同一串换了分隔符/空格)
    for gx in g:
        for px in p:
            if re.sub(u"[\\s\u3000,，、・·/／]", "", gx) == re.sub(u"[\\s\u3000,，、・·/／]", "", px) and gx != px:
                return "separator", "『%s』vs『%s』" % (gx[:40], px[:40])
    if len(g) == len(p):
        best = max((sim(a, b) for a in g for b in p), default=0)
        return "writing", "计数同(%d) 最近相似 %.2f" % (len(g), best)
    return "count", "gold %d / pred %d" % (len(g), len(p))


def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"), encoding="utf-8"))
    rows = []
    for d in gold.get("docs") or []:
        if (d.get("presence") or {}).get("机构") != "present":
            continue
        m, _ = load_pred(d.get("zone"), d.get("doc"))
        if m is None:
            continue
        pv = els(m.get("affiliations"))
        if not pv:
            continue
        gv = els(d.get("affiliations_normalized") or d.get("affiliations"))
        b, why = classify(gv, pv)
        rows.append(dict(doc=d["doc"], bucket=b, why=why, gold=gv, pred=pv))
    agg = collections.Counter(r["bucket"] for r in rows)
    n = len(rows)
    print("TP(机构, pred 非空) = %d ; 值级对 = %d (%.1f%%)" % (n, agg.get("ok", 0), 100.0 * agg["ok"] / n))
    for k in ("ok", "address", "merged", "paren_note", "truncated", "separator", "writing", "count"):
        print("  %-11s %4d (%.1f%%)" % (k, agg.get(k, 0), 100.0 * agg.get(k, 0) / n))
    # gold 口径: 有多少 gold 条目自带地址
    ga = sum(1 for r in rows for x in r["gold"] if ADDR.search(x))
    gt = sum(len(r["gold"]) for r in rows)
    print("gold 条目里带地址/邮编的: %d/%d (%.1f%%)" % (ga, gt, 100.0 * ga / gt))
    for k in ("address", "merged", "paren_note", "truncated", "separator", "writing", "count"):
        print("\n=== %s ===" % k)
        for r in [x for x in rows if x["bucket"] == k][:8]:
            print(" %-38s g=%s | p=%s | %s" % (r["doc"], r["gold"][:3], r["pred"][:3], r["why"]))


if __name__ == "__main__":
    main()
