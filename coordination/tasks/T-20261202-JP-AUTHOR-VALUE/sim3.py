# -*- coding: utf-8 -*-
"""作者过滤模拟 v3：条目形态闸 + 文档上下文闸(关键词/题名) 叠加，报值级与误删。"""
import io, json, os, re, sys
ROOT = r"D:\处理工具\2\multidoc-ocr-compare-main"
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
from eval_16class import fold, load_pred
sys.path.insert(0, os.path.join(ROOT, "coordination", "tasks", "T-20261202-JP-AUTHOR-VALUE"))
from sim2 import normalize_name


def kw_blob(m):
    parts = []
    for k in ("keywords", "keywords_auto", "keywords_en"):
        v = m.get(k)
        if isinstance(v, list):
            parts += [str(x) for x in v]
        elif v:
            parts.append(str(v))
    for x in (m.get("keywords_lines") or []):
        parts.append(str(x))
    return fold(" ".join(parts))


def title_blob(m):
    t = m.get("title") or {}
    return fold(t.get("value") if isinstance(t, dict) else t)


def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"), encoding="utf-8"))
    n = ok0 = ok1 = ok2 = 0
    flips2, bad = [], []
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
        kept1 = [y for y in (normalize_name(x) for x in pv) if y]
        kb, tb = kw_blob(m), title_blob(m)
        kept2 = []
        for y in kept1:
            fy = fold(y)
            if fy and kb and fy in kb:
                continue
            if fy and tb and len(fy) >= 3 and fy in tb:
                continue
            kept2.append(y)
        ok0 += sorted(fold(x) for x in pv if fold(x)) == gf
        ok1 += sorted(fold(x) for x in kept1 if fold(x)) == gf
        ok2 += sorted(fold(x) for x in kept2 if fold(x)) == gf
        if sorted(fold(x) for x in kept1 if fold(x)) != gf and sorted(fold(x) for x in kept2 if fold(x)) == gf:
            flips2.append(d["doc"])
        gset = set(gf)
        for y in kept1:
            if fold(y) not in gset and fold(y) not in [fold(z) for z in kept2] and fold(y) in kb:
                bad.append((d["doc"], y))
    print("TP=%d before=%.1f%% 形态闸=%.1f%% 形态+上下文=%.1f%%" % (n, 100.0 * ok0 / n, 100.0 * ok1 / n, 100.0 * ok2 / n))
    print("上下文闸新增修复 %d 篇: %s" % (len(flips2), flips2))
    print("上下文闸丢弃样例:", bad[:10])


if __name__ == "__main__":
    main()
