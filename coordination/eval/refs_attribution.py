# -*- coding: utf-8 -*-
"""参考文献 83 条值错逐篇归因：区分「区没找到 / 条目切错 / gold 无实据」。

输出一张 CSV 与汇总计数，用于决定下一步改哪一处。
"""
import io
import json
import os
import re
import sys
import csv

ROOT = os.path.abspath(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
import direct_accuracy as da  # noqa: E402


def page_texts(dd):
    ud = os.path.join(dd, "unified")
    body, ref = [], []
    if not os.path.isdir(ud):
        return "", ""
    for f in sorted(os.listdir(ud)):
        m = re.match(r"page_(\d+)\.json$", f)
        if not m:
            continue
        try:
            j = json.load(io.open(os.path.join(ud, f), encoding="utf-8"))
        except Exception:
            continue
        t = " ".join((u.get("main_text") or "") for u in (j.get("unified") or []))
        (ref if j.get("in_ref") else body).append(t)
    def _sq(t):
        return re.sub(r"\s+", "", da.fold(t))
    return _sq(" ".join(body)), _sq(" ".join(ref))


def key_of(x):
    if isinstance(x, dict):
        y = str(x.get("year") or "")
        a = (da.els(x.get("authors")) or [""])[0]
        p = str(x.get("pages") or "")
        return da.fold(y + "|" + a[:16] + "|" + p)
    return da.fold(str(x))


def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"), encoding="utf-8"))
    rows, agg = [], {"区未找到": 0, "条目切错": 0, "gold无实据": 0, "混合": 0}
    for d in gold.get("docs") or []:
        if (d.get("presence") or {}).get("参考文献") != "present":
            continue
        gv = d.get("references")
        gtexts = da.els(gv)
        if not gtexts:
            continue
        dd = os.path.join(da.ROOTS[d["zone"]], d["doc"])
        fp = os.path.join(dd, "metadata.json")
        if not os.path.isfile(fp):
            continue
        m = json.load(io.open(fp, encoding="utf-8"))
        pv = da.val(m, "references") or []
        if da.same("参考文献", gv, pv):
            continue
        body, ref = page_texts(dd)
        # gold 条目键是否在文献页/正文页文本中可寻
        gkeys = [key_of(x) for x in gv]
        def _find(entry, blob):
            t = re.sub(r"\s+", "", da.fold(str(entry)))
            for n in (24, 16, 10):
                if len(t) >= n and t[:n] in blob:
                    return True
            return False
        in_ref = sum(1 for x in gtexts if _find(x, ref))
        in_body = sum(1 for x in gtexts if _find(x, body))
        n_gold, n_pred = len(gtexts), len(pv)
        if n_pred == 0:
            cls = "区未找到"
        elif in_ref + in_body == 0:
            cls = "gold无实据"
        elif in_ref + in_body >= max(1, int(0.6 * n_gold)):
            cls = "条目切错"
        else:
            cls = "混合"
        agg[cls] += 1
        rows.append({"doc": d["doc"], "zone": d["zone"], "class": cls,
                     "n_gold": n_gold, "n_pred": n_pred,
                     "gold_in_refpage": in_ref, "gold_in_bodypage": in_body})
    outp = os.path.join(ROOT, "coordination", "eval", "refs_attr_20261208.csv")
    with io.open(outp, "w", encoding="utf-8", newline="\n") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        for r in rows:
            w.writerow(r)
    print("归因:", dict(agg), "合计", len(rows))
    for r in rows[:12]:
        print("  %-42s %-8s gold=%d pred=%d refpg=%d body=%d"
              % (r["doc"][:42], r["class"], r["n_gold"], r["n_pred"],
                 r["gold_in_refpage"], r["gold_in_bodypage"]))
    print("written:", outp)


if __name__ == "__main__":
    main()
