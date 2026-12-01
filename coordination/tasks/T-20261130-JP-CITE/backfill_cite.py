# -*- coding: utf-8 -*-
"""T-20261130-JP-CITE 阶段2：引文回刷（AGENTS §5.1 定点回刷）。

默认 dry-run；--apply 才写。
只处理「citation_spans 与 footnote_refs 都为空」的篇（双空），只改 citation_spans 一个字段，
其余字段（含 generated）逐字节保持原值，违例整篇放弃。

用法：
  python backfill_cite.py                 # dry-run，只报数
  python backfill_cite.py --apply         # 真写（先备份到 coordination/backups/<任务ID>/）
  python backfill_cite.py --limit 20      # 只跑前 20 篇（抽样）
"""
from __future__ import print_function

import argparse
import hashlib
import io
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, WT)

TASK = "T-20261201-JP-CITE"
BK = os.path.join(WT, "coordination", "backups", TASK)
ZROOT = [("A", os.path.join(WT, "out")), ("B", os.path.join(WT, "zones", "zone_b", "out"))]

# 2026-12-01 去重：A 区 00074_jslis_71_1_71_18 与 B 区 71_1_71_18 是同一篇
# （题名/刊/71(1)/18 页/32 条文献全同，正文仅全半角标点差 3 字；A 的 raw 产物生成于
#  11-20 晚于 B 的 11-19，且 A 带标准 00074_ docid 并已入 golden 基线），按「取最新
#  那篇」保留 A，B 的副本不回刷（否则同一篇在库里被计两次）。
SKIP = {("B", "71_1_71_18"): "duplicate_of A/00074_jslis_71_1_71_18"}


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 16), b""):
            h.update(b)
    return h.hexdigest()


def scan():
    out = []
    for z, root in ZROOT:
        if not os.path.isdir(root):
            continue
        for md in sorted(os.listdir(root)):
            fp = os.path.join(root, md, "metadata.json")
            if not os.path.isfile(fp):
                continue
            try:
                d = json.load(io.open(fp, encoding="utf-8"))
            except Exception:
                continue
            if (d.get("citation_spans") or []) or (d.get("footnote_refs") or []):
                continue          # 只做双空篇
            if not (d.get("references") or []):
                continue          # 无文献表则对号无目标
            if (z, md) in SKIP:
                continue          # 跨区重复篇，保留另一区那份
            out.append((z, md, fp))
    return out


def run_one(z, doc, fp):
    """在隔离目录跑一遍 cspan_doc，取它产出的 citation_spans（不碰原文件）。"""
    from metapy import cspan
    src = os.path.dirname(fp)
    tmp = tempfile.mkdtemp(prefix="bf_")
    try:
        dst = os.path.join(tmp, doc)
        os.makedirs(dst)
        shutil.copy(fp, dst)
        shutil.copytree(os.path.join(src, "unified"), os.path.join(dst, "unified"))
        before = json.load(io.open(fp, encoding="utf-8"))
        buf = io.StringIO()
        old = sys.stdout
        sys.stdout = buf
        try:
            cspan.cspan_doc(doc, tmp)
        finally:
            sys.stdout = old
        after = json.load(io.open(os.path.join(dst, "metadata.json"), encoding="utf-8"))
        spans = after.get("citation_spans") or []
        # 违例检查：除 citation_spans/generated 外任何字段变化 -> 整篇放弃
        ALLOWED = ("citation_spans", "footnote_refs", "generated")
        diff = [k for k in before if k not in ALLOWED and before.get(k) != after.get(k)]
        added = [k for k in after if k not in before]
        if added:
            diff.append("+新增字段:%s" % ",".join(added))
        return spans, diff
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--restore", action="store_true", help="按 MANIFEST 把备份盖回 out/")
    a = ap.parse_args(argv)

    if a.restore:
        man = json.load(io.open(os.path.join(BK, "MANIFEST.json"), encoding="utf-8"))
        zr = {"A": os.path.join(WT, "out"), "B": os.path.join(WT, "zones", "zone_b", "out")}
        n = 0
        for x in man["files"]:
            src = os.path.join(BK, x["zone"], x["doc"], "metadata.json")
            dst = os.path.join(zr[x["zone"]], x["doc"], "metadata.json")
            if os.path.isfile(src):
                shutil.copy(src, dst)
                n += 1
        print("已恢复 %d 篇 -> %s" % (n, WT))
        return 0

    pool = scan()
    if a.limit:
        pool = pool[:a.limit]
    print("双空篇候选 %d 篇（有 references）" % len(pool))

    hits, empty, viol = [], 0, []
    for i, (z, doc, fp) in enumerate(pool, 1):
        spans, diff = run_one(z, doc, fp)
        if diff:
            viol.append((z, doc, diff[:3]))
            continue
        if spans:
            hits.append((z, doc, fp, spans))
        else:
            empty += 1
        if i % 100 == 0:
            print("  ... %d/%d  命中 %d 违例 %d" % (i, len(pool), len(hits), len(viol)))

    if SKIP:
        print("去重跳过 %d 篇：%s" % (len(SKIP), "; ".join("%s/%s(%s)" % (z, d, why)
                                                     for (z, d), why in sorted(SKIP.items()))))
    print("\n命中（能救回）%d 篇；仍空 %d 篇；违例放弃 %d 篇"
          % (len(hits), empty, len(viol)))
    if viol:
        for z, doc, d in viol[:10]:
            print("   违例 %s/%s: %s" % (z, doc, d))

    if not a.apply:
        print("\n[dry-run] 未写入。加 --apply 真写。")
        return 0

    # ---- 备份 ----
    man = []
    for z, doc, fp, spans in hits:
        rel = "%s/%s/metadata.json" % (z, doc)
        bp = os.path.join(BK, z, doc)
        os.makedirs(bp, exist_ok=True)
        shutil.copy(fp, os.path.join(bp, "metadata.json"))
        man.append({"zone": z, "doc": doc, "path": rel,
                    "sha_before": sha256(fp),
                    "modified": os.path.getmtime(fp)})
    with io.open(os.path.join(BK, "MANIFEST.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump({"task": TASK, "count": len(man), "files": man}, f,
                  ensure_ascii=False, indent=1)

    # ---- 写回（只改 citation_spans）----
    wrote = 0
    for z, doc, fp, spans in hits:
        d = json.load(io.open(fp, encoding="utf-8"))
        d["citation_spans"] = spans
        with io.open(fp, "w", encoding="utf-8", newline="\n") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        wrote += 1
    print("\n[apply] 已写 %d 篇，备份 -> %s" % (wrote, BK))
    print("恢复：python coordination/tasks/T-20261130-JP-CITE/backfill_cite.py --restore")
    return 0


if __name__ == "__main__":
    sys.exit(main())
