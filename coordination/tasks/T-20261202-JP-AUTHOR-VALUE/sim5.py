# -*- coding: utf-8 -*-
"""作者过滤模拟 v5：关键词按「元素」比对(不是整串包含)，并分别测题名闸的增减。"""
import io, json, os, re, sys
ROOT = r"D:\处理工具\2\multidoc-ocr-compare-main"
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
from metapy.front import _author_entry_clean
from eval_16class import fold, load_pred

_SPLIT = re.compile(u"[，,、;；/／|｜]+")


def kw_set(m):
    out = set()
    for k in ("keywords", "keywords_auto", "keywords_en"):
        v = m.get(k)
        if isinstance(v, list):
            vals = [str(x) for x in v]
        elif v:
            vals = [str(v)]
        else:
            vals = []
        for x in vals:
            for part in _SPLIT.split(x):
                f = fold(part)
                if f:
                    out.add(f)
    for line in (m.get("keywords_lines") or []):
        s = str(line)
        mm = re.search(u"(?:キー\\s*ワード|キイ\\s*ワード|Keywords?)\\s*[:：]?", s, re.I)
        if mm:
            s = s[mm.end():]
        for part in _SPLIT.split(s):
            f = fold(part)
            if f:
                out.add(f)
    return out


def title_of(m):
    t = m.get("title") or {}
    return fold(t.get("value") if isinstance(t, dict) else t)


def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"), encoding="utf-8"))
    n = 0
    res = {"before": 0, "form": 0, "kw": 0, "kw_title": 0}
    fails_title = []
    for d in gold.get("docs") or []:
        if (d.get("presence") or {}).get("作者") != "present":
            continue
        m, dd = load_pred(d.get("zone"), d.get("doc"))
        if m is None:
            continue
        pv = [(x.get("name") if isinstance(x, dict) else x) for x in (m.get("authors") or [])]
        pv = [x for x in pv if (x or "").strip()]
        if not pv:
            continue
        gv = d.get("authors_normalized") or d.get("authors") or []
        gf = sorted(fold(x) for x in gv if fold(x))
        n += 1
        kept1 = [y for y in (_author_entry_clean(x) for x in pv) if y]
        ks, tb = kw_set(m), title_of(m)
        kept2 = [y for y in kept1 if fold(y) not in ks]
        kept3 = [y for y in kept2 if not (tb and len(fold(y)) >= 3 and fold(y) in tb)]
        res["before"] += sorted(fold(x) for x in pv if fold(x)) == gf
        res["form"] += sorted(fold(x) for x in kept1 if fold(x)) == gf
        res["kw"] += sorted(fold(x) for x in kept2 if fold(x)) == gf
        res["kw_title"] += sorted(fold(x) for x in kept3 if fold(x)) == gf
        # 题名闸额外删掉的、且原本在 gold 里的条目
        gset = set(gf)
        for y in kept2:
            if fold(y) in tb and fold(y) in gset:
                fails_title.append((d["doc"], y))
    print("TP=%d before=%.1f%% form=%.1f%% +kw=%.1f%% +title=%.1f%%" % (
        n, 100.0 * res["before"] / n, 100.0 * res["form"] / n,
        100.0 * res["kw"] / n, 100.0 * res["kw_title"] / n))
    print("题名闸误删 gold 条目:", fails_title)


if __name__ == "__main__":
    main()
