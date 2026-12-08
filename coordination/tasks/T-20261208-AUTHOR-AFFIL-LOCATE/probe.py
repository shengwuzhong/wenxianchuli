# -*- coding: utf-8 -*-
"""T-20261208-AUTHOR-AFFIL-LOCATE / probe.py

第一步：给 51 行「可规则修」子集找候选块，并把块原文打到 review.txt 供人工判定。
只读 out/，不写产物数据（只写本任务目录下的 review.txt）。

定位思路：
  作者行 → 用 gold/pred 里每个名字的 fold 串去找块，命中名字最多的块胜出；
  机构行 → 先用 gold 首段 fold 串找，失败退到前 10 字、再退到关键词（大学/Institute/研究科…）。
"""
import csv
import io
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
INPUT = os.path.join(ROOT, "coordination", "eval", "tasks_inputs", "author_affil_rule_targets.csv")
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


def split_pipe(s):
    return [x.strip() for x in (s or "").split("|") if x.strip()]


def find_author_block(pages, names):
    best = None
    for p, d in pages[:3]:
        for u in d["unified"]:
            ft = fold(u["main_text"] or "")
            n = sum(1 for x in names if fold(x) and fold(x) in ft)
            if n and (best is None or n > best[0]):
                best = (n, p, u)
    return best


def find_affil_block(pages, affils):
    for p, d in pages[:3]:
        for u in d["unified"]:
            ft = fold(u["main_text"] or "")
            n = sum(1 for x in affils if fold(x) and fold(x) in ft)
            if n:
                return (n, p, u)
    # 退：前 10 字 / 关键词
    for probe_len in (10, 6):
        for p, d in pages[:3]:
            for u in d["unified"]:
                ft = fold(u["main_text"] or "")
                for x in affils:
                    fx = fold(x)
                    if len(fx) >= probe_len and fx[:probe_len] in ft:
                        return (1, p, u)
    for p, d in pages[:2]:
        for u in d["unified"]:
            t = u["main_text"] or ""
            if re.search(u"大学|研究科|研究所|学部|Institute|University|Laboratory|Dept", t):
                return (0, p, u)
    return None


INREF_OK = [False]


def cands(pages, names, affils, is_author):
    """返回 [(命中数, 页, 块)]，按命中数降序；只在非 in_ref 页、前 3 页。"""
    out = []
    for p, d in pages[:3]:
        if d.get("in_ref") and not INREF_OK[0]:
            continue
        for u in d["unified"]:
            t = u["main_text"] or ""
            ft = fold(t)
            if is_author:
                n = sum(1 for x in names if fold(x) and fold(x) in ft)
            else:
                n = sum(1 for x in affils if fold(x) and fold(x) in ft)
                if n == 0:
                    n = sum(1 for x in affils if len(fold(x)) >= 8 and fold(x)[:8] in ft)
            if n:
                out.append((n, p, u))
    out.sort(key=lambda x: (-x[0], x[1]))
    return out


def main():
    rows = list(csv.DictReader(io.open(INPUT, encoding="utf-8-sig")))
    cache = {}
    buf = []
    for i, r in enumerate(rows, 1):
        doc, zone = r["doc"].strip(), r["zone"].strip()
        if doc not in cache:
            cache[doc] = load_pages(doc, zone)
        pages = cache[doc]
        gold = split_pipe(r["gold"])
        pred = split_pipe(r["pred"])
        buf.append("=" * 100)
        buf.append("[%02d] %s %s  primary=%s" % (i, doc, r["cls"], r["primary"]))
        buf.append("  gold: " + " | ".join(gold))
        buf.append("  pred: " + " | ".join(pred))
        if r["miss"]:
            buf.append("  miss: " + r["miss"])
        if r["extra"]:
            buf.append("  extra: " + r["extra"])
        if pages is None:
            buf.append("  !! 无产物")
            continue
        INREF_OK[0] = False
        cs = cands(pages, gold + pred, gold + pred, r["cls"] == "作者")
        if not cs:
            INREF_OK[0] = True
            cs = cands(pages, gold + pred, gold + pred, r["cls"] == "作者")
        if not cs:
            buf.append("  !! 未定位")
            continue
        for n, p, u in cs[:4]:
            t = u["main_text"] or ""
            buf.append("  [%d名] p%d %s %s len=%d" % (n, p + 1, u["uid"], u["type"], len(t)))
            buf.append("      " + repr(t[:420]))
    io.open(OUT, "w", encoding="utf-8").write("\n".join(buf) + "\n")
    print("wrote", OUT, "rows", len(rows))


if __name__ == "__main__":
    main()
