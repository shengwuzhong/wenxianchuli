# -*- coding: utf-8 -*-
"""T-20261208-ENTITY-LOCATE / probe.py

给 95 行（数据集/基金/软件 值错）定位：gold 与 pred 各自落在哪一块，
以及（无 gold 命中时）该篇里与三类实体相关的候选行。

只读 out/，只写本任务目录下的 review.txt。
"""
import csv
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, ROOT)

from metapy.common import _fold  # noqa: E402

INPUT = os.path.join(ROOT, "coordination", "eval", "tasks_inputs", "entity_rule_targets.csv")
OUT = os.path.join(HERE, "review.txt")

KW = re.compile(u"データ|統計|白書|年報|統計書|センサス|地形図|報告書|調査|"
                u"基金|科研費|科学研究費|助成|支援|Grant|grant|funded|supported|JSPS|KAKEN|"
                u"ソフト|version|Version|を用い|使用|解析|パッケージ|SPSS|MATLAB|Python")


def fold_map(t):
    """fold 串 + fold 下标 → 原文下标。"""
    buf, idx = [], []
    for i, ch in enumerate(t or ""):
        if ch.isalnum():
            buf.append(ch.lower())
            idx.append(i)
    return "".join(buf), idx


def span_of(text, needle, min_len=8):
    """在原文里找 needle（fold 后），返回原文切片；找不到返回 "". """
    ft, idx = fold_map(text)
    ns = "".join(ch.lower() for ch in (needle or "") if ch.isalnum())
    if len(ns) < 3:
        return ""
    for cut in (len(ns), 20, 14, min_len):
        probe = ns[:cut] if cut < len(ns) else ns
        if len(probe) < min_len and cut != len(ns):
            continue
        p = ft.find(probe)
        if p >= 0:
            a, b = idx[p], idx[p + len(probe) - 1] + 1
            return text[a:b]
    return ""


def load_pages(doc, zone):
    base = os.path.join(ROOT, "out") if zone == "A" else os.path.join(ROOT, "zones", "zone_b", "out")
    ud = os.path.join(base, doc, "unified")
    if not os.path.isdir(ud):
        return None
    ps = sorted(int(m.group(1)) for m in (re.match(r"page_(\d+)\.json$", x) for x in os.listdir(ud)) if m)
    return [(p, json.load(io.open(os.path.join(ud, "page_%d.json" % p), encoding="utf-8"))) for p in ps]


def find_in(pages, needle, limit=3):
    """返回 [(页, uid, type, 原文切片, 上下文)]"""
    got = []
    for p, d in pages:
        for u in d["unified"]:
            t = u["main_text"] or ""
            sp = span_of(t, needle)
            if not sp:
                continue
            i = t.find(sp)
            ctx = re.sub(r"\s+", " ", t[max(0, i - 50):i + len(sp) + 50])
            got.append((p, u["uid"], u["type"], sp, ctx))
            if len(got) >= limit:
                return got
    return got


def split_items(s):
    return [x.strip() for x in (s or "").split("|") if x.strip()]


def main():
    rows = list(csv.reader(io.open(INPUT, encoding="utf-8-sig")))
    head = rows[0]
    body = [r for r in rows[1:] if len(r) == len(head)]
    cache = {}
    buf = []
    for i, r in enumerate(body, 1):
        rec = dict(zip(head, r))
        doc, zone = rec["doc"].strip(), rec["zone"].strip()
        if doc not in cache:
            cache[doc] = load_pages(doc, zone)
        pages = cache[doc]
        buf.append("=" * 104)
        buf.append("[%02d] %s %s cls=%s" % (i, doc, zone, rec["cls"]))
        buf.append("  G: " + (rec["gold"] or "")[:170])
        buf.append("  P: " + (rec["pred"] or "")[:170])
        if pages is None:
            buf.append("  !! 无产物")
            continue
        nref = sum(1 for p, d in pages if d.get("in_ref"))
        buf.append("  pages=%d in_ref页=%d" % (len(pages), nref))
        for tag, key in (("G", "gold"), ("P", "pred")):
            for it in split_items(rec[key]):
                hs = find_in(pages, it)
                if not hs:
                    buf.append("  %s· 未命中: %s" % (tag, it[:70]))
                    continue
                for p, uid, typ, sp, ctx in hs[:2]:
                    buf.append("  %s· p%d %s %-14s [%s] …%s…"
                               % (tag, p + 1, uid, typ, sp[:46], ctx[:120]))
        has_g = any(find_in(pages, it) for it in split_items(rec["gold"]))
        if not has_g:
            buf.append("  -- gold 全篇未命中，关键词候选 --")
            n = 0
            for p, d in pages:
                for u in d["unified"]:
                    t = u["main_text"] or ""
                    if KW.search(t):
                        buf.append("     p%d %s %-13s %s"
                                   % (p + 1, u["uid"], u["type"], re.sub(r"\s+", " ", t)[:130]))
                        n += 1
                        if n >= 6:
                            break
                if n >= 6:
                    break
    io.open(OUT, "w", encoding="utf-8").write("\n".join(buf) + "\n")
    print("wrote", OUT, "rows", len(body))


if __name__ == "__main__":
    main()
