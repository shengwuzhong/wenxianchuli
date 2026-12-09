# -*- coding: utf-8 -*-
"""摘要值错归因（2026-12-09）。

对 gold presence=摘要 present、gold 有值、pred 有值但 same() 判错的篇，逐篇判定：
  A 尾部截断     pred 是 gold 的前缀（漏后半）
  B 多尾         gold 是 pred 的前缀（把正文/关键词拼进来）
  C 跨页断裂     pred 与 gold 首尾对得上，中段缺（跨页/栏序断裂）
  D 中段错位     有公共前缀与后缀但中段不一致
  E 完全不符     pred 与 gold 无有意义重叠（抽错位置：英文摘要/引用综述/无头误抽）
并给出：gold 在 unified 文本中的页码跨度、pred 的起始页、fold 后长度比。

用法: python coordination/eval/abs_attrib.py [--json out.json]
"""
import argparse
import io
import json
import os
import re
import unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ROOTS = {"A": os.path.join(ROOT, "out"), "B": os.path.join(ROOT, "zones", "zone_b", "out")}
GOLD = os.path.join(ROOT, "coordination", "eval", "eval16_gold.json")

PUNCT = re.compile(u"[\\s\u3000.,;:!?，。；：！？、·・\\-—―‐–_/\\\\()\\[\\]{}<>「」『』（）【】〈〉《》“”\"'’‘*＊#＃]+")


def fold(s):
    return PUNCT.sub("", unicodedata.normalize("NFKC", str(s or "")).lower())


def val(m, k):
    v = m.get(k)
    return v.get("value") if isinstance(v, dict) else v


def els(x):
    if x is None:
        return []
    if isinstance(x, list):
        out = []
        for y in x:
            if isinstance(y, dict):
                out.append(str(y.get("citation_text") or y.get("title") or y.get("name")
                               or y.get("name_model") or y.get("raw") or y.get("text") or ""))
            else:
                out.append(str(y))
        return [s for s in out if s.strip()]
    return [str(x)] if str(x).strip() else []


def same(gold, pred):
    g, p = fold(gold), fold(pred)
    return bool(g) and bool(p) and (g == p or g in p or p in g)


def pages(dd):
    ud = os.path.join(dd, "unified")
    out = []
    if not os.path.isdir(ud):
        return out
    for n in sorted([x for x in os.listdir(ud) if re.match(r"page_\d+\.json$", x)],
                    key=lambda x: int(re.findall(r"\d+", x)[0])):
        try:
            j = json.load(io.open(os.path.join(ud, n), encoding="utf-8"))
        except Exception:
            continue
        bl = j.get("unified")
        txt = "\n".join(str(b.get("main_text") or "") for b in bl) if isinstance(bl, list) else ""
        out.append((int(re.findall(r"\d+", n)[0]), fold(txt)))
    return out


def pages_of(text, pgs):
    """fold 文本落在哪些页（整串或前 40 字滑窗）"""
    t = fold(text)[:400]
    if not t:
        return []
    probe = t if len(t) <= 60 else t[:60]
    hit = [i for i, ptxt in pgs if probe and probe in ptxt]
    if hit:
        return hit
    probe = t[:40]
    hit = [i for i, ptxt in pgs if len(probe) >= 20 and probe in ptxt]
    return hit


def common_prefix(a, b):
    n = min(len(a), len(b))
    i = 0
    while i < n and a[i] == b[i]:
        i += 1
    return i


def common_suffix(a, b):
    n = min(len(a), len(b))
    i = 0
    while i < n and a[-1 - i] == b[-1 - i]:
        i += 1
    return i


def classify(g, p):
    """g/p 为 fold 串"""
    if not g or not p:
        return "Z 空值"
    if g.startswith(p):
        return "A 尾部截断"
    if p.startswith(g):
        return "B 多尾"
    cp, cs = common_prefix(g, p), common_suffix(g, p)
    tail = g[cp:len(g) - cs] if cs else g[cp:]
    ptail = p[cp:len(p) - cs] if cs else p[cp:]
    if cp >= 20 and cs >= 20:
        # 中段：gold 缺的 vs pred 缺的
        if len(tail) <= 3 and len(ptail) > 0:
            return "B 多尾"
        if len(ptail) <= 3 and len(tail) > 0:
            return "C 跨页断裂"
        return "D 中段错位"
    if cp >= 40:
        return "A 尾部截断"
    if cs >= 40:
        return "B 多尾" if len(g) > len(p) else "A 尾部截断"
    if cp + cs >= 60:
        return "D 中段错位"
    return "E 完全不符"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default=os.path.join(ROOT, "coordination", "eval", "abs_attrib.json"))
    a = ap.parse_args()
    gold = json.load(io.open(GOLD, encoding="utf-8"))
    rows, counts = [], {}
    for d in gold.get("docs") or []:
        if (d.get("presence") or {}).get("摘要") != "present":
            continue
        gvals = els(d.get("abstract"))
        if not gvals:
            continue
        zone, doc = d.get("zone"), d.get("doc")
        dd = os.path.join(ROOTS[zone], doc)
        try:
            m = json.load(io.open(os.path.join(dd, "metadata.json"), encoding="utf-8"))
        except Exception:
            continue
        src = "abstract"
        pvals = els(val(m, "abstract"))
        if not pvals:
            src = "abstract_en"
            pvals = els(val(m, "abstract_en"))
        if not pvals:
            continue
        g = "\n".join(gvals)
        p = "\n".join(pvals)
        if same(g, p):
            continue
        gf, pf = fold(g), fold(p)
        cls = classify(gf, pf)
        pgs = pages(dd)
        gpages = pages_of(g, pgs)
        ppages = pages_of(p, pgs)
        ghit = 1.0 if gf and gf in fold("".join(x for _, x in pgs)) else 0.0
        cp, cs = common_prefix(gf, pf), common_suffix(gf, pf)
        counts[cls] = counts.get(cls, 0) + 1
        rows.append(dict(
            doc=doc, zone=zone, cls=cls, src=src,
            glen=len(gf), plen=len(pf),
            ratio=round(len(pf) / float(len(gf) or 1), 2),
            cp=cp, cs=cs, gfull=bool(ghit),
            gpages=gpages, ppages=ppages,
            ghead=g[:70].replace("\n", " "), gtail=g[-50:].replace("\n", " "),
            phead=p[:70].replace("\n", " "), ptail=p[-50:].replace("\n", " "),
            mid_gold=(gf[cp:len(gf) - cs] if cs else gf[cp:])[:60],
            mid_pred=(pf[cp:len(pf) - cs] if cs else pf[cp:])[:60],
        ))
    rows.sort(key=lambda r: (r["cls"], r["doc"]))
    agg = {}
    for r in rows:
        k = (r["src"], "gold_p0" if r["gpages"][:1] == [0] else
             ("gold_tail" if r["gpages"] else "gold_notfound"))
        agg[k] = agg.get(k, 0) + 1
    with io.open(a.json, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"counts": counts, "agg": {"%s|%s" % k: v for k, v in agg.items()}, "rows": rows},
                  f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")
    print("值错篇数:", len(rows), " 归因:", json.dumps(counts, ensure_ascii=False, sort_keys=True))
    print("来源×位置:", json.dumps({"|".join(k): v for k, v in agg.items()}, ensure_ascii=False, sort_keys=True))
    for r in rows:
        print("%-2s %-6s %-58s g%-4d p%-4d r%.2f gp%s pp%s | %s || %s"
              % (r["cls"], r["src"][:6], r["doc"][:58], r["glen"], r["plen"], r["ratio"],
                 r["gpages"], r["ppages"], r["mid_gold"][:26], r["mid_pred"][:26]))
    print("written:", a.json)


if __name__ == "__main__":
    main()
