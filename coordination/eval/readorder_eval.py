# -*- coding: utf-8 -*-
"""阅读序实验：unify 的页内排序改为「先左栏后右栏」，测参考文献与正文指标。

用法: python coordination/eval/readorder_eval.py [--limit N]
env: KCI_UNIFY_COLS=1 开启栏序(默认关闭)，基线用 0。
"""
import argparse
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
import direct_accuracy as da  # noqa: E402
from metapy import refs as R  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--failing", action="store_true", help="只取参考文献当前判错的篇")
    a = ap.parse_args()
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"), encoding="utf-8"))
    docs = []
    for d in gold.get("docs") or []:
        pres = d.get("presence") or {}
        if pres.get("参考文献") != "present" and pres.get("正文") != "present":
            continue
        src = os.path.join(da.ROOTS[d["zone"]], d["doc"])
        if not os.path.isfile(os.path.join(src, "metadata.json")):
            continue
        if not os.path.isdir(os.path.join(src, "merged")):
            continue
        if a.failing:
            m0 = json.load(io.open(os.path.join(src, "metadata.json"), encoding="utf-8"))
            if da.same("参考文献", d.get("references"), da.val(m0, "references")):
                continue
        docs.append((d, src))
        if a.limit and len(docs) >= a.limit:
            break
    import unify as U
    tmp = tempfile.mkdtemp(prefix="readorder_")
    stats = {"参考文献": [0, 0, 0], "正文": [0, 0, 0]}
    gained, lost = [], []
    for d, src in docs:
        doc = d["doc"]
        dst = os.path.join(tmp, doc)
        os.makedirs(dst, exist_ok=True)
        for sub in ("merged", "pages"):
            s = os.path.join(src, sub)
            if os.path.isdir(s):
                subprocess.run(["cmd", "/c", "mklink", "/J", os.path.join(dst, sub), s],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            U.unify_doc(doc, tmp)
        except Exception as ex:
            print("  ! unify %s: %s" % (doc, str(ex)[:50]))
            continue
        try:
            R.refs_doc(doc, tmp)
        except Exception:
            pass
        new = json.load(io.open(os.path.join(dst, "metadata.json"), encoding="utf-8")) \
            if os.path.isfile(os.path.join(dst, "metadata.json")) else {}
        old = json.load(io.open(os.path.join(src, "metadata.json"), encoding="utf-8"))
        for cls, f in (("参考文献", "references"), ("正文", "body")):
            if (d.get("presence") or {}).get(cls) != "present":
                continue
            gv = d.get(f)
            if not da.els(gv):
                continue
            st = stats[cls]
            st[2] += 1
            st[0] += da.same(cls, gv, da.val(old, f))
            st[1] += da.same(cls, gv, da.val(new, f))
    for cls, v in stats.items():
        print("%s: 分母 %d | 存量对 %d | 重跑对 %d" % (cls, v[2], v[0], v[1]))
    shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
