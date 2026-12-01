# -*- coding: utf-8 -*-
"""机构验收: 在隔离目录重跑 front_doc, 按存在性口径算 P/R, 并列出 FN/FP。"""
import io, json, os, shutil, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)
from metapy import front


def zone_root(zone):
    return os.path.join(ROOT, "out" if zone == "A" else os.path.join("zones", "zone_b", "out"))


def run(zone, doc):
    src = os.path.join(zone_root(zone), doc)
    tmp = tempfile.mkdtemp(prefix="bf_aff_")
    try:
        dst = os.path.join(tmp, doc)
        os.makedirs(dst)
        shutil.copy(os.path.join(src, "metadata.json"), dst)
        os.makedirs(os.path.join(dst, "unified"))
        shutil.copy(os.path.join(src, "unified", "page_0.json"), os.path.join(dst, "unified"))
        buf = io.StringIO()
        old = sys.stdout
        sys.stdout = buf
        try:
            front.front_doc(doc, tmp)
        finally:
            sys.stdout = old
        m = json.load(io.open(os.path.join(dst, "metadata.json"), encoding="utf-8"))
        return m.get("affiliations") or []
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination/eval/eval16_gold.json"), encoding="utf-8"))
    tp = fn = fp_ = 0
    fns, fps = [], []
    for d in gold["docs"]:
        pres = (d.get("presence") or {}).get("机构")
        if not os.path.isfile(os.path.join(zone_root(d["zone"]), d["doc"], "metadata.json")):
            continue
        pred = run(d["zone"], d["doc"])
        if pres == "present" and pred:
            tp += 1
        elif pres == "present":
            fn += 1
            fns.append(d["doc"])
        elif pres in ("absent_in_source", "unknown") and pred:
            fp_ += 1
            fps.append((d["doc"], pred[:3]))
    P = 100.0 * tp / max(1, tp + fp_)
    R = 100.0 * tp / max(1, tp + fn)
    print("present=%d TP=%d FP=%d FN=%d" % (tp + fn, tp, fp_, fn))
    print("P=%.1f%% R=%.1f%% F1=%.1f%%" % (P, R, 2 * P * R / max(1e-9, P + R)))
    print("FN:", len(fns), fns[:40])
    print("FP:", len(fps), fps[:10])
    json.dump({"tp": tp, "fp": fp_, "fn": fn, "P": P, "R": R, "fns": fns, "fps": fps},
              io.open(os.path.join(ROOT, "coordination/tasks/T-20261202-JP-AFFIL-RECALL/measure_after.json"),
                      "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
