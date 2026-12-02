# -*- coding: utf-8 -*-
"""作者回刷效果的最终口径测量：把 filter_author_entries 作用在**存量**作者列表上，
按 eval_16class 的口径算作者栏 P/R/value-strict（这正是回刷后的产物形态）。"""
import io
import json
import os
import sys

ROOT = r"D:\处理工具\2\multidoc-ocr-compare-main"
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
from metapy.front import filter_author_entries, collect_keyword_set   # noqa: E402
from eval_16class import fold, load_pred                              # noqa: E402


def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"), encoding="utf-8"))
    base = dict(n_gold=0, n_pred=0, tp=0, fp=0, fn=0, vok=0, vtot=0)
    new = dict(n_gold=0, n_pred=0, tp=0, fp=0, fn=0, vok=0, vtot=0)
    emptied, changed = [], []
    for d in gold.get("docs") or []:
        pres = (d.get("presence") or {}).get("作者")
        m, dd = load_pred(d.get("zone"), d.get("doc"))
        if m is None:
            continue
        orig = m.get("authors") or []
        onames = [x.get("name") for x in orig if isinstance(x, dict)]
        kept = filter_author_entries(orig, collect_keyword_set(m))
        nnames = [x.get("name") for x in kept]
        if nnames != onames:
            changed.append((d["doc"], onames, nnames))
        if onames and not nnames:
            emptied.append((d["doc"], onames))
        gv = d.get("authors_normalized") or d.get("authors") or []
        for st, names in ((base, onames), (new, nnames)):
            if pres == "present":
                st["n_gold"] += 1
            if names:
                st["n_pred"] += 1
            if pres == "present" and names:
                st["tp"] += 1
                st["vtot"] += 1
                if sorted(fold(x) for x in gv if fold(x)) == sorted(fold(x) for x in names if fold(x)):
                    st["vok"] += 1
            elif pres == "present" and not names:
                st["fn"] += 1
            elif pres in ("absent_in_source", "unknown") and names:
                st["fp"] += 1

    def show(tag, st):
        P = st["tp"] / float(st["tp"] + st["fp"]) if st["tp"] + st["fp"] else 0
        R = st["tp"] / float(st["tp"] + st["fn"]) if st["tp"] + st["fn"] else 0
        print("%s: pred=%d TP=%d FP=%d FN=%d | P=%.1f%% R=%.1f%% | value=%d/%d=%.1f%%" % (
            tag, st["n_pred"], st["tp"], st["fp"], st["fn"], 100 * P, 100 * R,
            st["vok"], st["vtot"], 100.0 * st["vok"] / st["vtot"] if st["vtot"] else 0))
    show("before", base)
    show("after ", new)
    print("作者列表变化 %d 篇; 过滤后变空 %d 篇" % (len(changed), len(emptied)))
    for doc, names in emptied[:10]:
        print("  EMPTY", doc, names)


if __name__ == "__main__":
    main()
