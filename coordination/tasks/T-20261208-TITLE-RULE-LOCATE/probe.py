# -*- coding: utf-8 -*-
"""T-20261208-TITLE-RULE-LOCATE / probe.py

第一步：给 34 行「标题可规则修」找候选块，把首页/次页块原文打到 review.txt 供人工判定。
只读 out/，不写产物数据（只写本任务目录下的 review.txt）。

标题和作者/机构的定位不同：pred 很可能取的是**另一块**（英文题、栏目标、正文首段），
所以两侧都要找 —— 先找含 gold 的块，再找含 pred 的块，然后把标题页附近的块全打出来。
"""
import csv
import io
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
INPUT = os.path.join(ROOT, "coordination", "eval", "tasks_inputs", "title_rule_targets.csv")
OUT = os.path.join(HERE, "review.txt")


def fold(s):
    return "".join(ch.lower() for ch in (s or "") if ch.isalnum())


def load_pages(doc, zone):
    base = os.path.join(ROOT, "out") if zone == "A" else os.path.join(ROOT, "zones", "zone_b", "out")
    ud = os.path.join(base, doc, "unified")
    if not os.path.isdir(ud):
        return None
    ps = sorted(int(m.group(1)) for m in (re.match(r"page_(\d+)\.json$", x) for x in os.listdir(ud)) if m)
    return [(p, json.load(io.open(os.path.join(ud, "page_%d.json" % p), encoding="utf-8"))) for p in ps]


def hits(pages, s, limit=4):
    """返回 (页, uid, type, 原文) —— fold 后子串命中；先整串，退前 12/8 字。"""
    fs = fold(s)
    probes = [fs] if len(fs) < 12 else [fs, fs[:12], fs[:8]]
    for probe in probes:
        if len(probe) < 6:
            continue
        got = []
        for p, d in pages:
            for u in d["unified"]:
                if probe in fold(u["main_text"] or ""):
                    got.append((p, u["uid"], u["type"], u["main_text"] or ""))
        if got:
            return got[:limit]
    return []


def main():
    rows = list(csv.DictReader(io.open(INPUT, encoding="utf-8-sig")))
    cache = {}
    buf = []
    for i, r in enumerate(rows, 1):
        doc, zone = r["doc"].strip(), r["zone"].strip()
        if doc not in cache:
            cache[doc] = load_pages(doc, zone)
        pages = cache[doc]
        buf.append("=" * 104)
        buf.append("[%02d] %s %s | class=%s sim=%s" % (i, doc, zone, r["class"], r["sim"]))
        buf.append("  G: " + (r["gold"] or "")[:110])
        buf.append("  P: " + (r["pred"] or "")[:110])
        if pages is None:
            buf.append("  !! 无产物")
            continue
        buf.append("  pages=%d" % len(pages))
        g = hits(pages, r["gold"])
        p_ = hits(pages, r["pred"])
        if g:
            buf.append("  >> GOLD 命中: " + " ; ".join("p%d/%s/%s" % (x[0] + 1, x[1], x[2]) for x in g))
        else:
            buf.append("  >> GOLD 未在文本层命中")
        if p_:
            buf.append("  >> PRED 命中: " + " ; ".join("p%d/%s/%s" % (x[0] + 1, x[1], x[2]) for x in p_))
        else:
            buf.append("  >> PRED 未在文本层命中")
        # 首页前 12 块 + 次页前 4 块
        for pi, lim in ((0, 12), (1, 4)):
            if pi >= len(pages):
                continue
            pg, d = pages[pi]
            buf.append("  --- page %d (in_ref=%s) ---" % (pg + 1, d.get("in_ref")))
            for u in d["unified"][:lim]:
                t = re.sub(r"\s+", " ", u["main_text"] or "")
                buf.append("    %-7s %-15s %s" % (u["uid"], u["type"], t[:150]))
    io.open(OUT, "w", encoding="utf-8").write("\n".join(buf) + "\n")
    print("wrote", OUT, "rows", len(rows))


if __name__ == "__main__":
    main()
