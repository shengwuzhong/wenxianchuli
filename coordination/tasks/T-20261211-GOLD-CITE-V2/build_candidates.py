# -*- coding: utf-8 -*-
"""引文句 gold 基准重做（T-20261211-GOLD-CITE-V2）—— 第一步：规则取证。

背景：`citation_spans` 的 gold 是**抽样标注**，实测 90 条抽样里 66 条漏收真引文，
导致「严格全等」只有 15.8%、召回 62.6% 这两个数字都失真。

做法：不参考 pred，直接从**原文**取证——扫描 5 种上标形态的引文标记，
按上下文排除单位/量/图号/化学式等非引文，产出候选并统计。
本步只出报告（不写 gold），供抽样复核。

产物：coordination/eval/gold_cite_v2_candidates.json
"""
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
import direct_accuracy as da  # noqa: E402

GOLD = os.path.join(ROOT, "coordination", "eval", "eval16_gold.json")
OUT = os.path.join(ROOT, "coordination", "eval", "gold_cite_v2_candidates.json")

# 5 种上标/编号形态（与 metapy/cspan.py 的 SUP_ANY 同族，但这里只做取证）
SHAPES = [
    ("latex_sup", re.compile(r"(?:\$[ ]?)?\^\{(\d{1,3}(?:[,\-\s]\d{1,3})*)\)?\}(?:[ ]?\$)?")),
    ("paren_num", re.compile(r"(?<![\dA-Za-z])(\d{1,3})[)）](?![\d])")),
    ("bracket", re.compile(r"\[(\d{1,3}(?:[,\-\s]\d{1,3})*)\]")),
    ("ascii_sup", re.compile(r"(?<![\d])(\d{1,3})\)(?![\d])")),
    ("uni_sup", re.compile(u"([\\u00b9\\u00b2\\u00b3\\u2070-\\u2079]+)")),
]
# 非引文语境（单位/量/图号/化学式/年号）
BAD_CTX = re.compile(u"(?:mg|kg|ml|mL|cm|mm|km|Hz|kHz|MHz|GHz|℃|°C|%|％|\\bFig\\.?|\\bTable\\s*\\d|"
                     u"図\\s*\\d|表\\s*\\d|No\\.|Vol\\.|No\\s*\\d|年|月|日|円|人|個|件|頁|p\\.|pp\\.)")


def doc_text(dd):
    ud = os.path.join(dd, "unified")
    if not os.path.isdir(ud):
        return ""
    parts = []
    for n in sorted([x for x in os.listdir(ud) if re.match(r"page_\d+\.json$", x)],
                    key=lambda x: int(re.findall(r"\d+", x)[0])):
        try:
            j = json.load(io.open(os.path.join(ud, n), encoding="utf-8"))
        except Exception:
            continue
        for u in j.get("unified") or []:
            t = (u.get("main_text") or "").strip()
            if t:
                parts.append(t)
    return "\n".join(parts)


def main():
    gold = json.load(io.open(GOLD, encoding="utf-8"))
    rows, stat = [], {"docs": 0, "new_marks": 0, "docs_with_new": 0}
    for d in gold.get("docs") or []:
        if (d.get("presence") or {}).get("引文句") != "present":
            continue
        gs = da.els(d.get("citation_spans"))
        if not gs:
            continue
        dd = os.path.join(da.ROOTS[d["zone"]], d["doc"])
        txt = doc_text(dd)
        if not txt:
            continue
        gn, gy = set(), set()
        for x in gs:
            n, y = da.cite_marks([x])
            gn |= n
            gy |= y
        cand = {}
        for kind, rx in SHAPES:
            for m in rx.finditer(txt):
                raw = m.group(0)
                if kind == "uni_sup":
                    continue
                s = m.start()
                ctx = txt[max(0, s - 40):s + 40]
                if BAD_CTX.search(ctx):
                    continue
                nums = [int(z) for z in re.findall(r"\d{1,3}", m.group(1))]
                for v in nums:
                    if v < 1 or v > 300:
                        continue
                    cand.setdefault(v, {"n": 0, "raws": [], "ctx": ctx.replace("\n", " ")[:70]})
                    cand[v]["n"] += 1
                    if raw not in cand[v]["raws"] and len(cand[v]["raws"]) < 4:
                        cand[v]["raws"].append(raw)
        new = {k: v for k, v in cand.items() if k not in gn}
        stat["docs"] += 1
        stat["new_marks"] += len(new)
        if new:
            stat["docs_with_new"] += 1
            rows.append({"doc": d["doc"], "zone": d["zone"], "gold_marks": sorted(gn)[:40],
                         "new": {str(k): v for k, v in sorted(new.items())[:30]}})
    with io.open(OUT, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"stat": stat, "rows": rows}, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")
    print("统计:", json.dumps(stat, ensure_ascii=False))
    print("样例（前 5 篇）：")
    for r in rows[:5]:
        print("  %-44s gold %d 个 → 新增 %d 个" % (r["doc"][:44], len(r["gold_marks"]), len(r["new"])))
        for k, v in list(r["new"].items())[:3]:
            print("      #%s n=%d raws=%s ctx=%s" % (k, v["n"], v["raws"][:2], v["ctx"][:50]))
    print("written:", OUT)


if __name__ == "__main__":
    main()
