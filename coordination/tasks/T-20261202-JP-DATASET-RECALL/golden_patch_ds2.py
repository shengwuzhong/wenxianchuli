# -*- coding: utf-8 -*-
"""只把 datasets 从现值同步进 golden 快照（二轮：强弱后缀 + 表格块）。"""
import io
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
for doc in sys.argv[1:]:
    sfp = os.path.join(ROOT, "golden", "main", doc + ".json")
    mfp = os.path.join(ROOT, "out", doc, "metadata.json")
    snap = json.load(io.open(sfp, encoding="utf-8"))
    cur = json.load(io.open(mfp, encoding="utf-8"))
    old = snap["metadata"]
    if old.get("datasets") == cur.get("datasets"):
        print("%-12s 无变化" % doc)
        continue
    old["datasets"] = cur.get("datasets")
    snap["patched_at"] = time.strftime("%Y-%m-%d %H:%M")
    snap["patch_note"] = ("T-20261202-JP-DATASET-RECALL 二轮: 资料名强弱后缀 + 表格块 + 名字清洗；"
                          "新增项均已在原文核对（40_10569 脳卒中データバンク / 42_103 登録施設年報 /"
                          " 5_55 PDB 位置随表格块变化）")
    io.open(sfp, "w", encoding="utf-8", newline="\n").write(
        json.dumps(snap, ensure_ascii=False, indent=1))
    print("%-12s 同步 datasets" % doc)
