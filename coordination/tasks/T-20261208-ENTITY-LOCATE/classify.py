# -*- coding: utf-8 -*-
"""T-20261208-ENTITY-LOCATE / classify.py

逐行算结构事实，供人工判定：
  gold 每条是否在文本层；pred 每条是否在文本层；pred 与 gold 的包含关系；
  gold 缺项是「文本层有但没抽」（规则漏）还是「文本层也没有」（源缺失/gold 存疑）。

输出三份：
  facts.csv  —— 每行一行，结构化事实
  facts.txt  —— 同上，人读版（含 pred/gold 差异标注）
只读 out/。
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

INPUT = os.path.join(ROOT, "coordination", "eval", "tasks_inputs", "entity_rule_targets.csv")
CSV_OUT = os.path.join(HERE, "facts.csv")
TXT_OUT = os.path.join(HERE, "facts.txt")


def fold_map(t):
    buf, idx = [], []
    for i, ch in enumerate(t or ""):
        if ch.isalnum():
            buf.append(ch.lower())
            idx.append(i)
    return "".join(buf), idx


def span_of(text, needle, min_len=8):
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


def find_in(pages, needle, limit=3, skip_ref=False):
    got = []
    for p, d in pages:
        if skip_ref and d.get("in_ref"):
            continue
        for u in d["unified"]:
            t = u["main_text"] or ""
            sp = span_of(t, needle)
            if not sp:
                continue
            got.append((p, u["uid"], u["type"], sp))
            if len(got) >= limit:
                return got
    return got


def split_items(s):
    return [x.strip() for x in (s or "").split("|") if x.strip()]


def f(s):
    return "".join(ch.lower() for ch in (s or "") if ch.isalnum())


def rel(a, b):
    """a 与 b 的关系: eq / a_in_b / b_in_a / part"""
    fa, fb = f(a), f(b)
    if not fa or not fb:
        return ""
    if fa == fb:
        return "eq"
    if fa in fb:
        return "a_in_b"
    if fb in fa:
        return "b_in_a"
    return ""


def main():
    rows = list(csv.DictReader(io.open(INPUT, encoding="utf-8-sig")))
    cache = {}
    out = []
    for i, r in enumerate(rows, 1):
        doc, zone = r["doc"].strip(), r["zone"].strip()
        if doc not in cache:
            cache[doc] = load_pages(doc, zone)
        pages = cache[doc]
        gs, ps = split_items(r["gold"]), split_items(r["pred"])
        rec = {"i": i, "cls": r["cls"], "doc": doc, "zone": zone, "g_n": len(gs), "p_n": len(ps),
               "gold": r["gold"], "pred": r["pred"]}
        if pages is None:
            rec["note"] = "无产物"
            out.append(rec)
            continue
        # gold 每条：文本层有没有、被 pred 覆盖没有
        g_rows = []
        for g in gs:
            hit = find_in(pages, g)
            cov = [rel(g, p) for p in ps]
            g_rows.append({
                "item": g,
                "in_text": "是" if hit else "否",
                "at": ("p%d/%s" % (hit[0][0] + 1, hit[0][1])) if hit else "",
                "pred_rel": (",".join(x for x in cov if x) or "无"),
            })
        p_rows = []
        for p in ps:
            hit = find_in(pages, p)
            p_rows.append({
                "item": p,
                "in_text": "是" if hit else "否",
                "at": ("p%d/%s" % (hit[0][0] + 1, hit[0][1])) if hit else "",
                "gold_rel": (",".join(x for x in (rel(g, p) for g in gs) if x) or "无"),
            })
        rec["gold_rows"] = g_rows
        rec["pred_rows"] = p_rows
        # 汇总标记
        miss_in_text = [x["item"] for x in g_rows if x["in_text"] == "否"]
        miss_not_extracted = [x["item"] for x in g_rows if x["in_text"] == "是" and x["pred_rel"] == "无"]
        extra = [x["item"] for x in p_rows if x["gold_rel"] == "无"]
        rec["gold_not_in_text"] = len(miss_in_text)
        rec["gold_in_text_not_extracted"] = len(miss_not_extracted)
        rec["pred_extra"] = len(extra)
        rec["exact"] = sum(1 for x in g_rows if "eq" in x["pred_rel"])
        out.append(rec)

    cols = ["i", "cls", "doc", "zone", "g_n", "p_n", "exact", "gold_not_in_text",
            "gold_in_text_not_extracted", "pred_extra", "note"]
    with io.open(CSV_OUT, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        for rec in out:
            w.writerow(rec)

    buf = []
    for rec in out:
        buf.append("[%02d] %-46s %-4s %s  G%d/P%d 命中eq=%d 文本无=%d 有未抽=%d 多出=%d"
                   % (rec["i"], rec["doc"][:46], rec["cls"], rec["zone"], rec["g_n"], rec["p_n"],
                      rec["exact"], rec.get("gold_not_in_text", -1),
                      rec.get("gold_in_text_not_extracted", -1), rec.get("pred_extra", -1)))
        for x in rec.get("gold_rows") or []:
            buf.append("    G %-58s 文本:%-2s %-12s pred:%s"
                       % (x["item"][:58], x["in_text"], x["at"], x["pred_rel"]))
        for x in rec.get("pred_rows") or []:
            buf.append("    P %-58s 文本:%-2s %-12s gold:%s"
                       % (x["item"][:58], x["in_text"], x["at"], x["gold_rel"]))
    io.open(TXT_OUT, "w", encoding="utf-8").write("\n".join(buf) + "\n")
    print("wrote", CSV_OUT)
    print("wrote", TXT_OUT, len(buf), "行")


if __name__ == "__main__":
    main()
