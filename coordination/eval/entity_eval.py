# -*- coding: utf-8 -*-
"""实体(数据集/软件/基金)改动 A/B：临时根重跑 entity，只比这三类。

通过环境变量切换块集合：
  KCI_ENT_REF=1    数据集/软件也读 in_ref 页
  KCI_ENT_TYPES=1  数据集/软件块集合加 Picture / Section-header
"""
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
from metapy import entity as E  # noqa: E402

CLS = (("数据集", "datasets"), ("软件", "software"), ("基金", "funding"))


def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"), encoding="utf-8"))
    tmp = tempfile.mkdtemp(prefix="ent_eval_")
    stat = {c: [0, 0, 0] for c, _ in CLS}   # before, after, n
    gained, lost = [], []
    for d in gold.get("docs") or []:
        pres = d.get("presence") or {}
        if not any(pres.get(c) == "present" for c, _ in CLS):
            continue
        src = os.path.join(da.ROOTS[d["zone"]], d["doc"])
        if not os.path.isfile(os.path.join(src, "metadata.json")):
            continue
        dst = os.path.join(tmp, d["doc"])
        os.makedirs(dst, exist_ok=True)
        shutil.copy2(os.path.join(src, "metadata.json"), os.path.join(dst, "metadata.json"))
        for sub in ("unified", "merged", "pages"):
            s = os.path.join(src, sub)
            if os.path.isdir(s):
                subprocess.run(["cmd", "/c", "mklink", "/J", os.path.join(dst, sub), s],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            # 传入存量 LLM 产物，才能复现存量（否则重跑会丢 LLM 补的实体）
            _lroot = ("out_llm_trial" if d["zone"] == "A"
                      else os.path.join("zones", "zone_b", "out_llm_trial"))
            prod = os.path.join(ROOT, _lroot, "fds_extract", "ner_lite", d["doc"], "ner_lite.json")
            llm = json.load(io.open(prod, encoding="utf-8")) if os.path.isfile(prod) else None
            E.entity_doc(d["doc"], tmp, llm_product=llm)
        except Exception:
            continue
        old = json.load(io.open(os.path.join(src, "metadata.json"), encoding="utf-8"))
        new = json.load(io.open(os.path.join(dst, "metadata.json"), encoding="utf-8"))
        for cls, f in CLS:
            if pres.get(cls) != "present":
                continue
            gv = d.get(f)
            if not da.els(gv):
                continue
            st = stat[cls]
            st[2] += 1
            bo = da.same(cls, gv, da.val(old, f))
            ao = da.same(cls, gv, da.val(new, f))
            st[0] += bo
            st[1] += ao
            if not bo and ao:
                gained.append((cls, d["doc"]))
            elif bo and not ao:
                lost.append((cls, d["doc"]))
    for cls, _ in CLS:
        b, a, n = stat[cls]
        print("%s: 分母 %d | 存量对 %d | 重跑对 %d" % (cls, n, b, a))
    print("由错变对 %d: %s" % (len(gained), gained[:8]))
    print("由对变错 %d: %s" % (len(lost), lost[:8]))
    shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
