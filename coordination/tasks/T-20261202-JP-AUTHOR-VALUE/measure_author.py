# -*- coding: utf-8 -*-
"""作者值级测量：用当前 metapy/front 在隔离目录复算 285 篇 eval 文档的作者列表，
按 eval_16class 同口径算 P/R/value-strict（只算作者一栏，不动主库）。

用法: python measure_author.py [--all]   # --all 连全库一起统计作者条目变化
"""
import argparse
import io
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
ROOT = WT.split(os.sep + ".worktrees" + os.sep)[0]
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
from metapy import front            # noqa: E402
from eval_16class import fold      # noqa: E402


def _L(p):
    with io.open(p, encoding="utf-8-sig") as f:
        return json.load(f)


def run_front(doc, src):
    tmp = tempfile.mkdtemp(prefix="ms_auth_")
    try:
        dst = os.path.join(tmp, doc)
        os.makedirs(os.path.join(dst, "unified"))
        shutil.copy(os.path.join(src, "metadata.json"), dst)
        shutil.copy(os.path.join(src, "unified", "page_0.json"), os.path.join(dst, "unified"))
        buf, old = io.StringIO(), sys.stdout
        sys.stdout = buf
        try:
            front.front_doc(doc, tmp)
        finally:
            sys.stdout = old
        return (_L(os.path.join(dst, "metadata.json")).get("authors") or [])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gold", default=os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"))
    ap.add_argument("--json", default="")
    a = ap.parse_args()
    zone_root = {"A": os.path.join(ROOT, "out"), "B": os.path.join(ROOT, "zones", "zone_b", "out")}
    gold = _L(a.gold)
    n_gold = n_pred = tp = fp = fn = vok = vtot = 0
    diffs = []
    for d in gold.get("docs") or []:
        pres = (d.get("presence") or {}).get("作者")
        src = os.path.join(zone_root.get(d.get("zone"), zone_root["A"]), d["doc"])
        if not os.path.isfile(os.path.join(src, "metadata.json")):
            continue
        old = _L(os.path.join(src, "metadata.json"))
        onames = [x.get("name") for x in (old.get("authors") or []) if isinstance(x, dict)]
        na = run_front(d["doc"], src)
        nnames = [x.get("name") for x in na if isinstance(x, dict)]
        if nnames != onames:
            diffs.append((d["doc"], onames, nnames))
        if pres == "present":
            n_gold += 1
        if nnames:
            n_pred += 1
        if pres == "present" and nnames:
            tp += 1
            vtot += 1
            gv = d.get("authors_normalized") or d.get("authors") or []
            if sorted(fold(x) for x in gv if fold(x)) == sorted(fold(x) for x in nnames if fold(x)):
                vok += 1
        elif pres == "present" and not nnames:
            fn += 1
        elif pres in ("absent_in_source", "unknown") and nnames:
            fp += 1
    P = tp / float(tp + fp) if tp + fp else 0
    R = tp / float(tp + fn) if tp + fn else 0
    print("作者: gold=%d pred=%d TP=%d FP=%d FN=%d | P=%.1f%% R=%.1f%% | value=%d/%d = %.1f%%"
          % (n_gold, n_pred, tp, fp, fn, 100 * P, 100 * R, vok, vtot, 100.0 * vok / vtot if vtot else 0))
    print("作者列表有变化的文档 %d 篇" % len(diffs))
    for doc, o, n in diffs[:40]:
        print("  %-40s %s -> %s" % (doc, o[:6], n[:6]))
    if a.json:
        io.open(a.json, "w", encoding="utf-8").write(json.dumps(diffs, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
