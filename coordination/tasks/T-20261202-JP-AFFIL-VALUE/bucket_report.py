# -*- coding: utf-8 -*-
"""机构分桶终表 + 上限证据。

先算出「仅靠删除 pred 里的内容能不能变成金标」——这是值级清洗的硬上限:
对每个 pred 元素, 找一个未被占用的 gold 元素, 要求 pred 以 gold 开头(即 gold 是 pred 的前缀,
删掉尾巴即可); 全篇都能这样配对, 才算「删除可修」。
"""
import collections
import io
import json
import os
import re
import sys

ROOT = r"D:\处理工具\2\multidoc-ocr-compare-main"
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
from eval_16class import fold, load_pred, elements  # noqa: E402

BK = os.path.join(ROOT, "coordination", "backups", "T-20261202-JP-AFFIL-VALUE")
ADDR = re.compile(u"〒|\\d{3}[-－]\\d{4}")
PAREN = re.compile(u"[（(][^（()）]{0,20}[)）]")


def classify(gv, pv):
    gf = [fold(x) for x in gv]
    pf = [fold(x) for x in pv]
    if sorted(gf) == sorted(pf):
        return "ok"
    for p in pv:
        hit = [g for g in gv if fold(g) and fold(g) in fold(p) and fold(g) != fold(p)]
        if len(hit) >= 2:
            return "merged"
    for p in pv:
        if ADDR.search(p) and not any(fold(p) in fold(g) for g in gv):
            return "address"
    for g in gv:
        for p in pv:
            if fold(g) and fold(g) in fold(p) and fold(g) != fold(p):
                return "truncated"
    if len(gv) == len(pv):
        return "writing"
    return "count"


def deletion_fixable(gv, pv):
    gf = [fold(x) for x in gv]
    used = set()
    for p in pv:
        fp = fold(p)
        hit = None
        for i, fg in enumerate(gf):
            if i in used:
                continue
            if fg and (fg == fp or fp.startswith(fg)):
                hit = i
                break
        if hit is None:
            return False
        used.add(hit)
    return len(used) == len(gf)


def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"), encoding="utf-8"))
    before, after = collections.Counter(), collections.Counter()
    n = fixable = 0
    for d in gold.get("docs") or []:
        if (d.get("presence") or {}).get("机构") != "present":
            continue
        m, _ = load_pred(d.get("zone"), d.get("doc"))
        if m is None:
            continue
        pv = elements(m.get("affiliations"), True)
        if not pv:
            continue
        gv = elements(d.get("affiliations_normalized") or d.get("affiliations"), True)
        bp = os.path.join(BK, d.get("zone", "A"), d["doc"], "metadata.json")
        src = json.load(io.open(bp, encoding="utf-8")) if os.path.isfile(bp) else m
        old = elements(src.get("affiliations"), True)
        n += 1
        b0 = classify(gv, old)
        b1 = classify(gv, pv)
        before[b0] += 1
        after[b1] += 1
        if b0 != "ok" and deletion_fixable(gv, old):
            fixable += 1
    print("机构 TP = %d" % n)
    for tag, c in (("回刷前", before), ("回刷后", after)):
        print("%s: " % tag + " ".join("%s=%d" % (k, c[k]) for k in
                                     ("ok", "address", "merged", "truncated", "writing", "count")))
    print("删除可修(硬上限): 失败 %d 篇里 %d 篇可修 -> 天花板 %.1f%%" % (
        n - before["ok"], fixable, 100.0 * (before["ok"] + fixable) / n))


if __name__ == "__main__":
    main()
