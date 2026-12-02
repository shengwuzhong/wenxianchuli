# -*- coding: utf-8 -*-
"""T-20261202-JP-AUTHOR-VALUE / 分桶。

对「gold present 且 pred 非空」的作者 TP 逐条对比，按值级 strict 口径
(eval_16class.fold + 多重集全等) 判对错，并把失败样本归到六桶之一。

用法: python coordination/tasks/T-20261202-JP-AUTHOR-VALUE/bucket.py [--json out.json]
"""
import argparse
import io
import json
import os
import re
import sys
import difflib

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
from eval_16class import fold, load_pred  # noqa: E402

AFFIL_WORDS = re.compile(
    u"大学|大学院|研究科|学部|学科|研究所|研究センター|センター|機構|株式会社|有限会社|会社|"
    u"病院|財団|法人|学校|高校|専門学校|Univ|University|Institute|College|School|Department|"
    u"Laborator|Inc\\.|Ltd|Graduate|Faculty|〒", re.I)
SURNAME_FIRST_JP = re.compile(u"^[一-鿿々〆]{2,6}$")


def toks(s):
    return [t for t in re.split(r"\s+", s.strip()) if t]


def same_tokens(a, b):
    return sorted(toks(a)) == sorted(toks(b))


def sim(a, b):
    return difflib.SequenceMatcher(None, a, b).ratio()


def classify(gvals, pvals):
    """返回 (ok, bucket, detail)。多桶并存时按优先级取最解释性的一个。"""
    g = [fold(x) for x in gvals if fold(x)]
    p = [fold(x) for x in pvals if fold(x)]
    if sorted(g) == sorted(p):
        return True, "ok", ""
    # 1) 单条 pred 装了两个以上 gold（分隔符没切开 / 作者被并串）
    packed = []
    for i, px in enumerate(p):
        hit = [gx for gx in g if gx and gx in px and gx != px]
        if len(hit) >= 2:
            packed.append((i, hit))
    if packed:
        return False, "sep_pack", "pred#%d 含 %d 个 gold" % (packed[0][0], len(packed[0][1]))
    # 2) 单条 gold 被拆成两条以上 pred（拉丁名 名/姓 拆开、日文名逐字拆）
    split = []
    for gx in g:
        hit = [px for px in p if px and px in gx and px != gx]
        if len(hit) >= 2:
            split.append((gx, hit))
    if split:
        return False, "sep_split", "gold『%s』被拆成 %d 条" % (split[0][0], len(split[0][1]))
    # 3) 拉丁名 名/姓 顺序相反（token 多重集相同，串序不同）
    for gx in g:
        for px in p:
            if gx != px and " " in gx and " " in px and same_tokens(gx, px):
                return False, "latin_order", "『%s』vs『%s』" % (gx, px)
    # 4) pred 名里残留机构/上标/邮编
    for px in p:
        if AFFIL_WORDS.search(px) or re.search(r"\d{3,}", px) or u"〒" in px:
            return False, "affil_or_sup", "『%s』" % px
    # 5) 计数一致但逐元素不同 → 写法差异（近似）；计数不同 → 多出/缺失
    if len(g) == len(p):
        # 最近元素相似度
        best = 0.0
        for px in p:
            best = max(best, max((sim(gx, px) for gx in g), default=0.0))
        return False, "writing", "计数同(%d)，最近相似 %.2f" % (len(g), best)
    return False, "extra_missing", "gold %d 条 / pred %d 条" % (len(g), len(p))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gold", default=os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"))
    ap.add_argument("--json", default=os.path.join(ROOT, "coordination", "tasks",
                                                   "T-20261202-JP-AUTHOR-VALUE", "bucket.json"))
    a = ap.parse_args()
    gold = json.load(io.open(a.gold, encoding="utf-8"))
    rows = []
    for d in gold.get("docs") or []:
        pres = d.get("presence") or {}
        if pres.get("作者") != "present":
            continue
        zone, doc = d.get("zone"), d.get("doc")
        m, dd = load_pred(zone, doc)
        if m is None:
            continue
        pa = m.get("authors") or []
        pvals = [(x.get("name") if isinstance(x, dict) else x) for x in pa]
        pvals = [x for x in pvals if (x or "").strip()]
        if not pvals:
            continue
        gvals = d.get("authors_normalized") or d.get("authors") or []
        ok, bucket, detail = classify(gvals, pvals)
        rows.append(dict(doc=doc, zone=zone, ok=ok, bucket=bucket, detail=detail,
                         gold=gvals, pred=pvals))
    agg = {}
    for r in rows:
        agg.setdefault(r["bucket"], []).append(r)
    total = len(rows)
    okn = len(agg.get("ok", []))
    print("TP(作者, pred 非空) = %d ; 值级对 = %d (%.1f%%)" % (total, okn, 100.0 * okn / total))
    for b in ("ok", "sep_pack", "sep_split", "latin_order", "affil_or_sup", "writing", "extra_missing"):
        v = agg.get(b, [])
        print("  %-14s %4d  (%.1f%%)" % (b, len(v), 100.0 * len(v) / total))
    io.open(a.json, "w", encoding="utf-8").write(json.dumps(rows, ensure_ascii=False, indent=1))
    print("→", a.json)
    for b in ("sep_pack", "sep_split", "latin_order", "affil_or_sup", "writing", "extra_missing"):
        print("\n=== %s ===" % b)
        for r in agg.get(b, [])[:12]:
            print(" %-34s g=%s | p=%s | %s" % (r["doc"], r["gold"][:4], r["pred"][:4], r["detail"]))


if __name__ == "__main__":
    main()
