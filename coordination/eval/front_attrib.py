# -*- coding: utf-8 -*-
"""作者/机构值错归因（2026-12-09 T-20261209-FRONT-VALUE）。

按 direct_accuracy.same() 的宽松口径（逐元素互相包含）比对 gold/pred，
把值错拆成：少一项 / 多一项 / 变形（gold 项在 pred 里找不到对应，但 pred 有近似项）。
"""
import io
import json
import os
import sys

ROOT = os.path.abspath(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
import direct_accuracy as da  # noqa: E402


def diff_list(gv, pv):
    gs = [da.fold(x) for x in da.els(gv)]
    ps = [da.fold(x) for x in da.els(pv)]
    used, miss = set(), []
    for g in gs:
        hit = None
        for i, p in enumerate(ps):
            if i in used:
                continue
            if g and p and (g in p or p in g):
                hit = i
                break
        if hit is None:
            miss.append(g)
        else:
            used.add(hit)
    extra = [ps[i] for i in range(len(ps)) if i not in used]
    return miss, extra


def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"),
                             encoding="utf-8"))
    out = {}
    for cls, field in (("作者", "authors"), ("机构", "affiliations")):
        rows, agg = [], {}
        for d in gold.get("docs") or []:
            if (d.get("presence") or {}).get(cls) != "present":
                continue
            gv = d.get(field) or []
            if not da.els(gv):
                continue
            dd = os.path.join(da.ROOTS[d["zone"]], d["doc"])
            try:
                m = json.load(io.open(os.path.join(dd, "metadata.json"), encoding="utf-8"))
            except Exception:
                continue
            pv = da.val(m, field) or []
            if da.same(cls, gv, pv):
                continue
            miss, extra = diff_list(gv, pv)
            if not da.els(pv):
                k = "空"
            elif miss and extra:
                k = "变形(缺+多)"
            elif miss:
                k = "少项"
            else:
                k = "多项"
            agg[k] = agg.get(k, 0) + 1
            rows.append(dict(doc=d["doc"], zone=d["zone"], kind=k, n_gold=len(da.els(gv)),
                             n_pred=len(da.els(pv)), miss=miss[:4], extra=extra[:4]))
        rows.sort(key=lambda r: r["doc"])
        out[cls] = {"agg": agg, "rows": rows}
        print("== %s 值错 %d 篇 %s" % (cls, len(rows), json.dumps(agg, ensure_ascii=False)))
        for r in rows[:20]:
            print("  %-50s %-10s g%-2d p%-2d 缺=%s 多=%s" % (
                r["doc"][:50], r["kind"], r["n_gold"], r["n_pred"],
                str(r["miss"])[:60], str(r["extra"])[:60]))
    p = os.path.join(ROOT, "coordination", "eval", "front_attrib.json")
    with io.open(p, "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")
    print("written:", p)


if __name__ == "__main__":
    main()
