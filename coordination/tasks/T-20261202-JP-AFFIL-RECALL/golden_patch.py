# -*- coding: utf-8 -*-
"""只把本任务允许变化的字段(affiliations / affiliations_normalized)从现值同步进 golden 快照。"""
import io
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
ALLOWED = ("affiliations", "affiliations_normalized")

for doc in sys.argv[1:]:
    sfp = os.path.join(ROOT, "golden", "main", doc + ".json")
    mfp = os.path.join(ROOT, "out", doc, "metadata.json")
    snap = json.load(io.open(sfp, encoding="utf-8"))
    cur = json.load(io.open(mfp, encoding="utf-8"))
    old = snap["metadata"]
    changed = []
    for k in ALLOWED:
        if old.get(k) != cur.get(k):
            changed.append(k)
            old[k] = cur.get(k)
    if not changed:
        print("%-40s 无变化" % doc)
        continue
    snap["patched_at"] = time.strftime("%Y-%m-%d %H:%M")
    snap["patch_note"] = ("T-20261202-JP-AFFIL-RECALL: 机构补齐(<sup>＊</sup>标记的脚注机构行)"
                          " —— 该篇原文 3 个单位此前全空")
    io.open(sfp, "w", encoding="utf-8").write(json.dumps(snap, ensure_ascii=False, indent=1))
    print("%-40s 同步 %s" % (doc, changed))
