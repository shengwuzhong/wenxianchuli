# -*- coding: utf-8 -*-
"""只把本任务允许变化的字段同步进 golden 快照（逐键、可审计）。

允许键：abstract / quality_flags / quality
- 2025_1 / 52_230302 / 52_230725：abstract 本来就空(abstract_from_en)，新增 abstract_en_only 标记
- 00619：abstract 实为「I. はじめに」下的正文首段，按路线 A 清空(+abstract_missing)

用法：python golden_patch.py <doc> [...]
"""
import io
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
ALLOWED = ("abstract", "quality_flags", "quality")

for doc in sys.argv[1:]:
    sfp = os.path.join(ROOT, "golden", "main", doc + ".json")
    mfp = os.path.join(ROOT, "out", doc, "metadata.json")
    snap = json.load(io.open(sfp, encoding="utf-8"))
    cur = json.load(io.open(mfp, encoding="utf-8"))
    old = snap["metadata"]
    changed = []
    for k in ALLOWED:
        if old.get(k) != cur.get(k):
            changed.append((k, old.get(k), cur.get(k)))
            old[k] = cur.get(k)
    if not changed:
        print("%-44s 无变化" % doc)
        continue
    snap["patched_at"] = time.strftime("%Y-%m-%d %H:%M")
    snap["patch_note"] = ("T-20261202-JP-ABS-PRECISION: 摘要结构闸门(路线 A)。"
                          "abstract_en_only=只有英文摘要的标记; 00619 的 abstract 实为"
                          "「I. はじめに」下的正文首段，按新口径清空。")
    io.open(sfp, "w", encoding="utf-8", newline="\n").write(
        json.dumps(snap, ensure_ascii=False, indent=1))
    print("%-44s 同步 %s" % (doc, [c[0] for c in changed]))
    for k, b, a in changed:
        print("    %-14s %s -> %s" % (k, json.dumps(b, ensure_ascii=False)[:70],
                                      json.dumps(a, ensure_ascii=False)[:70]))
