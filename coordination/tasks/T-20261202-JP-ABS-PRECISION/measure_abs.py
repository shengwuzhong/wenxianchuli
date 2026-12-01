# -*- coding: utf-8 -*-
"""摘要验收: 隔离目录重跑 abs.abstract_doc, 按存在性口径算 P/R/非空率。"""
import io
import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)
from metapy import abs as absmod


def zroot(z):
    return os.path.join(ROOT, "out" if z == "A" else os.path.join("zones", "zone_b", "out"))


def run(z, doc):
    src = os.path.join(zroot(z), doc)
    tmp = tempfile.mkdtemp(prefix="bf_abs_")
    try:
        dst = os.path.join(tmp, doc)
        shutil.copytree(src, dst, ignore=shutil.ignore_patterns("*.pdf", "images", "figs", "*.png", "*.jpg"))
        buf, old = io.StringIO(), sys.stdout
        sys.stdout = buf
        try:
            absmod.abstract_doc(doc, tmp)
        finally:
            sys.stdout = old
        m = json.load(io.open(os.path.join(dst, "metadata.json"), encoding="utf-8"))
        a = (m.get("abstract") or {})
        return (a.get("value") if isinstance(a, dict) else a) or ""
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    g = json.load(io.open(os.path.join(ROOT, "coordination/eval/eval16_gold.json"), encoding="utf-8"))
    tp = fn = fp_ = 0
    fns, fps = [], []
    for d in g["docs"]:
        if not os.path.isfile(os.path.join(zroot(d["zone"]), d["doc"], "metadata.json")):
            continue
        pres = (d.get("presence") or {}).get("摘要")
        a = run(d["zone"], d["doc"])
        if pres == "present" and a:
            tp += 1
        elif pres == "present":
            fn += 1
            fns.append(d["doc"])
        elif pres in ("absent_in_source", "unknown") and a:
            fp_ += 1
            fps.append(d["doc"])
    P = 100.0 * tp / max(1, tp + fp_)
    R = 100.0 * tp / max(1, tp + fn)
    print("present=%d TP=%d FP=%d FN=%d" % (tp + fn, tp, fp_, fn))
    print("P=%.1f%% R=%.1f%% F1=%.1f%%" % (P, R, 2 * P * R / max(1e-9, P + R)))
    print("FN:", len(fns))
    json.dump({"tp": tp, "fp": fp_, "fn": fn, "P": P, "R": R, "fns": fns, "fps": fps},
              io.open(os.path.join(ROOT, "coordination/tasks/T-20261202-JP-ABS-PRECISION/measure_after.json"),
                      "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
