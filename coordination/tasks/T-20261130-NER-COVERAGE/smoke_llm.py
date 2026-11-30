#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-20261130-NER-COVERAGE 冒烟: 单篇真跑 ner_lite, 判断 key/网络是否可用（只写临时目录）。

用途: 决定「有没有 key 可补跑」。不写 out/、不写 out_llm_trial/ —— 把目标篇的 unified/
拷到 %TEMP% 下的临时 out 根, 在那里跑, 跑完只报计数。

用法:
    set KCI_ZJLAB_KEY=...  &&  python coordination/tasks/T-20261130-NER-COVERAGE/smoke_llm.py [--doc DOC] [--zone A]
"""
from __future__ import print_function

import argparse
import io
import json
import os
import shutil
import sys
import tempfile
import time

ROOT = "D:/处理工具/2/multidoc-ocr-compare-main"
WT = os.path.join(ROOT, ".worktrees", "workbuddy")
sys.path.insert(0, WT)

import ner_lite                                                     # noqa: E402
import pipeline                                                     # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--doc", default="")
    ap.add_argument("--zone", default="A", choices=["A", "B"])
    args = ap.parse_args(argv)

    key = os.environ.get("KCI_ZJLAB_KEY") or os.environ.get("KCI_LLM_KEY")
    print(u"env key: %s" % (u"有(len=%d)" % len(key) if key else u"无"))
    if not key:
        print(u"结论: 无 key, 无法补跑(三类一律记「未检测」)")
        return 0

    out_base = os.path.join(ROOT, "out" if args.zone == "A" else os.path.join("zones", "zone_b", "out"))
    doc = args.doc
    if not doc:
        # 取一篇「规则版占位」做样本: ner_lite_audit 里 batches=0 且 model=null
        nerd = os.path.join(os.path.dirname(out_base), "out_llm_trial", "fds_extract", "ner_lite")
        for d in sorted(os.listdir(out_base)):
            a = os.path.join(nerd, d, "ner_lite_audit.json")
            if not os.path.isfile(a):
                continue
            try:
                j = json.load(io.open(a, encoding="utf-8-sig"))
            except Exception:
                continue
            if j.get("model") is None and not (j.get("counts") or {}).get("batches"):
                doc = d
                break
    if not doc:
        print(u"没找到样本")
        return 1

    tmp = tempfile.mkdtemp(prefix="ner_smoke_")
    try:
        dst = os.path.join(tmp, doc)
        os.makedirs(dst)
        shutil.copytree(os.path.join(out_base, doc, "unified"), os.path.join(dst, "unified"))
        cfg = (pipeline.load_cfg().get("llm") or {})
        model = ner_lite.make_model(cfg)
        print(u"doc=%s model=%s" % (doc, getattr(model, "model_name", "?")))
        t0 = time.time()
        product, audit = ner_lite.run_doc(doc, model, echo=lambda s: print(u"  %s" % s),
                                          out_root=tmp)
        dt = time.time() - t0
        c = audit.get("counts") or {}
        print(u"\n耗时 %.1fs" % dt)
        print(u"counts: %s" % json.dumps(c, ensure_ascii=False))
        print(u"model=%s" % audit.get("model"))
        rec = len((product or {}).get("records") or [])
        print(u"records=%d" % rec)
        # 判据用**实际调用证据**(成功批次数 + 网络错误数), 不看 llm_completed ——
        # run_doc 返回的 audit 里没有这个键(它只进落盘的 ner_lite_audit.json)。
        ok = (c.get("batches_succeeded") or 0) > 0 and not c.get("errors_network")
        print(u"\n结论: %s" % (u"key 可用, 可补跑" if ok else u"key 不可用/网络不通 —— 只能记「未检测」"))
        return 0 if ok else 2
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
