# -*- coding: utf-8 -*-
"""机构值级测量: 把 common.affil_unit_body + has_affil_unit 作用在存量 affiliations 上,
按 eval_16class 口径算 P/R/value(这正是回刷后的产物形态)。"""
import io
import json
import os
import sys

ROOT = r"D:\处理工具\2\multidoc-ocr-compare-main"
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
from metapy.common import affil_unit_body, is_affil_noise   # noqa: E402
from eval_16class import fold, load_pred, elements          # noqa: E402


def clean_list(affs):
    out = []
    for a in affs or []:
        s = a if isinstance(a, str) else str(a)
        s = affil_unit_body(s)
        if s and not is_affil_noise(s):
            out.append(s)
    return out


def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"), encoding="utf-8"))
    base = dict(n_pred=0, tp=0, fp=0, fn=0, vok=0, vtot=0)
    new = dict(base)
    emptied, changed = [], 0
    for d in gold.get("docs") or []:
        pres = (d.get("presence") or {}).get("机构")
        m, _ = load_pred(d.get("zone"), d.get("doc"))
        if m is None:
            continue
        orig = elements(m.get("affiliations"), True)
        kept = clean_list(orig)
        if kept != orig:
            changed += 1
        if orig and not kept:
            emptied.append((d["doc"], orig[:4]))
        gv = elements(d.get("affiliations_normalized") or d.get("affiliations"), True)
        for st, names in ((base, orig), (new, kept)):
            if names:
                st["n_pred"] += 1
            if pres == "present" and names:
                st["tp"] += 1
                st["vtot"] += 1
                if sorted(fold(x) for x in gv) == sorted(fold(x) for x in names):
                    st["vok"] += 1
            elif pres == "present" and not names:
                st["fn"] += 1
            elif pres in ("absent_in_source", "unknown") and names:
                st["fp"] += 1
    for tag, st in (("before", base), ("after ", new)):
        P = st["tp"] / float(st["tp"] + st["fp"]) if st["tp"] + st["fp"] else 0
        R = st["tp"] / float(st["tp"] + st["fn"]) if st["tp"] + st["fn"] else 0
        print("%s: pred=%d TP=%d FP=%d FN=%d | P=%.1f%% R=%.1f%% | value=%d/%d=%.1f%%" % (
            tag, st["n_pred"], st["tp"], st["fp"], st["fn"], 100 * P, 100 * R,
            st["vok"], st["vtot"], 100.0 * st["vok"] / st["vtot"] if st["vtot"] else 0))
    print("值变化的文档 %d 篇; 清空 %d 篇 %s" % (changed, len(emptied), [x[0] for x in emptied[:5]]))


if __name__ == "__main__":
    main()
