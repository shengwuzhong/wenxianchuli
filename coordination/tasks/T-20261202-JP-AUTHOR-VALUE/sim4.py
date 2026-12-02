# -*- coding: utf-8 -*-
"""作者过滤模拟 v4：直接用 metapy.front 的条目闸(与生产同源) + 上下文闸，报值级与残留。"""
import io, json, os, re, sys
ROOT = r"D:\处理工具\2\multidoc-ocr-compare-main"
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
from metapy.front import _author_entry_clean
from eval_16class import fold, load_pred


def kw_blob(m):
    parts = []
    for k in ("keywords", "keywords_auto", "keywords_en"):
        v = m.get(k)
        if isinstance(v, list):
            parts += [str(x) for x in v]
        elif v:
            parts.append(str(v))
    parts += [str(x) for x in (m.get("keywords_lines") or [])]
    return fold(" ".join(parts))


def title_blob(m):
    t = m.get("title") or {}
    return fold(t.get("value") if isinstance(t, dict) else t)


def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"), encoding="utf-8"))
    n = ok0 = ok1 = ok2 = 0
    resid = []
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
        gset, kset = set(gf), set(fold(x) for x in kept2)
        if sorted(fold(x) for x in kept2 if fold(x)) != gf:
            ex = [x for x in kept2 if fold(x) not in gset]
            mi = [x for x in gv if fold(x) not in kset]
            if not mi:
                resid.append((d["doc"], ex))
    print("TP=%d before=%.1f%% 形态闸=%.1f%% 形态+上下文=%.1f%%" % (n, 100.0 * ok0 / n, 100.0 * ok1 / n, 100.0 * ok2 / n))
    print("-- gold 全覆盖但仍有残留 --")
    for doc, ex in resid:
        print("  %-42s %s" % (doc, ex))


if __name__ == "__main__":
    main()
