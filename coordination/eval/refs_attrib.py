# -*- coding: utf-8 -*-
"""参考文献值错归因（2026-12-09 T-20261209-REFS-VALUE）。

用 direct_accuracy.same() 的键口径（年 + 首作者 + 首页）逐篇比对 gold/pred，
把「值错」拆成可行动的形态：

  M1 少条目       pred 缺 gold 的键（漏抽/被并进上一条）
  M2 多年份错     同一条目 pred 年份与 gold 不同（卷年/出版年混取）
  M3 首作者错     年份对上但首作者对不上（作者切分/顺序/罗马字）
  M4 页错        年份+作者对上但首页不同（页码抽取）
  M5 多条目       pred 多出条目（正文/脚注被当文献、重复编号）
  M6 空           pred=0

用法: python coordination/eval/refs_attrib.py
"""
import io
import json
import os
import re
import sys

ROOT = os.path.abspath(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
import direct_accuracy as da  # noqa: E402

GOLD = os.path.join(ROOT, "coordination", "eval", "eval16_gold.json")


def keys(xs):
    out = []
    for x in xs or []:
        if isinstance(x, dict):
            out.append((str(x.get("year") or ""), da.fold((da.els(x.get("authors")) or [""])[0])[:12],
                        da.fold(str(x.get("pages") or ""))))
        else:
            ys = re.findall(r"(?:19|20)\d{2}", str(x))
            out.append((ys[0] if ys else "", "", ""))
    return out


def main():
    gold = json.load(io.open(GOLD, encoding="utf-8"))
    rows, agg = [], {}
    for d in gold.get("docs") or []:
        if (d.get("presence") or {}).get("参考文献") != "present":
            continue
        gv = d.get("references") or []
        if not da.els(gv):
            continue
        dd = os.path.join(da.ROOTS[d["zone"]], d["doc"])
        try:
            m = json.load(io.open(os.path.join(dd, "metadata.json"), encoding="utf-8"))
        except Exception:
            continue
        pv = da.val(m, "references") or []
        if da.same("参考文献", gv, pv):
            continue
        gk, pk = keys(gv), keys(pv)
        used, by_year, by_author, by_pages = set(), [], [], []
        for gy, ga, gp in gk:
            best = None
            for i, (py, pa, pp) in enumerate(pk):
                if i in used:
                    continue
                if gy and py and gy != py:
                    continue
                if (gp and pp and gp == pp) or (ga and pa and (ga in pa or pa in ga)):
                    best = i
                    break
            if best is None:
                # 逐个维度找最像的
                cand = [(i, pk[i]) for i in range(len(pk)) if i not in used]
                same_year = [c for c in cand if gy and c[1][0] == gy]
                same_auth = [c for c in cand if ga and c[1][1] and (ga in c[1][1] or c[1][1] in ga)]
                if same_year and not same_auth:
                    by_author.append((gy, ga, gp, same_year[0][1]))
                elif same_auth and not same_year:
                    by_year.append((gy, ga, gp, same_auth[0][1]))
                elif same_year and same_auth:
                    by_pages.append((gy, ga, gp, same_year[0][1]))
                else:
                    by_year.append((gy, ga, gp, cand[0][1] if cand else ("", "", "")))
                continue
            used.add(best)
        extra = [pk[i] for i in range(len(pk)) if i not in used]
        cls = []
        if not pv:
            cls = ["M6 空"]
        else:
            if by_year:
                cls.append("M2 多年份")
            if by_author:
                cls.append("M3 首作者")
            if by_pages:
                cls.append("M4 页")
            if len(extra) >= max(1, len(pk) // 2):
                cls.append("M5 多条目")
            if not cls:
                cls = ["M1 少条目"]
        key = "+".join(cls)
        agg[key] = agg.get(key, 0) + 1
        rows.append(dict(doc=d["doc"], zone=d["zone"], cls=cls, n_gold=len(gk), n_pred=len(pk),
                         miss=len(by_year) + len(by_author) + len(by_pages),
                         sample_year=by_year[:2], sample_author=by_author[:2], sample_pages=by_pages[:2],
                         sample_extra=extra[:3]))
    out = os.path.join(ROOT, "coordination", "eval", "refs_attrib.json")
    with io.open(out, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"agg": agg, "rows": rows}, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")
    print("值错篇数 %d" % len(rows))
    for k, v in sorted(agg.items(), key=lambda x: -x[1]):
        print("  %-24s %d" % (k, v))
    for r in rows:
        print("%-52s %-22s g%-3d p%-3d | %s || %s" % (
            r["doc"][:52], "+".join(r["cls"]), r["n_gold"], r["n_pred"],
            str(r["sample_year"] or r["sample_author"] or "")[:44],
            str(r["sample_extra"] or "")[:36]))
    print("written:", out)


if __name__ == "__main__":
    main()
