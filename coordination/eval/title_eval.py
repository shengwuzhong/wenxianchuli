# -*- coding: utf-8 -*-
"""标题规则 A/B 测量：对指定文档重跑 front 阶段，只比「标题」。

用法：python coordination/eval/title_eval.py [--all]
  --all: 跑 title_rule_targets.csv 里的 34 篇；否则跑 6 篇 M4/M8 样例。
通过环境变量切换规则：KCI_TITLE_ZONE / KCI_BAD_TITLE_MAX。
"""
import argparse
import csv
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
from metapy import front as F  # noqa: E402

SIX = ("00057_jjca1963_43_2_43_2_AP3", "00228_sanjigen_12_0_12_181",
       "00481_jpsgaiyo_63.2.4_0_63.2.4_604_4", "00889_thpt_22_0_22_0_28",
       "01207_jact_7_3_7_3_327", "01281_fms_56_1_56_1_1")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--sample", type=int, default=0, help="随机抽 N 篇 gold 标题 present 的文档")
    a = ap.parse_args()
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"), encoding="utf-8"))
    gmap = {d["doc"]: d for d in gold.get("docs") or []}
    docs = []
    if a.sample:
        import random
        pool = [d["doc"] for d in gold.get("docs") or []
                if (d.get("presence") or {}).get("标题") == "present" and da.els(d.get("title"))]
        random.seed(11)
        docs = random.sample(pool, min(a.sample, len(pool)))
    elif a.all:
        p = os.path.join(ROOT, "coordination", "eval", "tasks_inputs", "title_rule_targets.csv")
        docs = [r["doc"] for r in csv.DictReader(io.open(p, encoding="utf-8-sig"))]
    else:
        docs = list(SIX)
    tmp = tempfile.mkdtemp(prefix="title_eval_")
    ok = zero = n = 0
    bad = []
    for doc in docs:
        z = (gmap.get(doc) or {}).get("zone", "A")
        src = os.path.join(da.ROOTS[z], doc)
        if not os.path.isfile(os.path.join(src, "metadata.json")):
            continue
        dst = os.path.join(tmp, doc)
        os.makedirs(dst, exist_ok=True)
        shutil.copy2(os.path.join(src, "metadata.json"), os.path.join(dst, "metadata.json"))
        for sub in ("unified", "merged", "pages"):
            s = os.path.join(src, sub)
            if os.path.isdir(s):
                subprocess.run(["cmd", "/c", "mklink", "/J", os.path.join(dst, sub), s],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            F.front_doc(doc, tmp)
        except Exception as ex:
            print("  ! %s 失败 %s" % (doc, str(ex)[:50]))
            continue
        cur = json.load(io.open(os.path.join(dst, "metadata.json"), encoding="utf-8"))
        gv = (gmap.get(doc) or {}).get("title")
        pv = da.val(cur, "title")
        n += 1
        if da.same("标题", gv, pv):
            ok += 1
        else:
            zero += 1
            if len(bad) < 8:
                bad.append((doc, str(pv)[:40]))
    print("标题: 分母 %d | 对 %d | 错 %d" % (n, ok, zero))
    for doc, pv in bad:
        print("   错 %-38s pred=%s" % (doc[:38], pv))
    shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
