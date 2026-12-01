#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""修 golden.py run 的副作用: 它按元数据阶段链重跑样本, 链里不含 entity,
于是样本的 funding/software/datasets 被清空、extraction_mode 退回 rules_only。

现象(2026-11-30 20:47):
    check_consistency.py --all 由 1990/1990 掉到 5 篇不一致, 全部是
    「records 里有、metadata 里没有」: 00074 / 00170 / 2025_1 / 42_103 / 5_55。
    15 篇样本的差异键只有 {funding, software, datasets, generated}, 没有波及
    volume/issue/pages/author —— 所以不必整篇盖回 _metadata_pre_golden.json
    (那会把 golden 刚验证过的其他字段一起回退)。

修法: 对 15 篇样本重走 entity_doc(), 显式传入**现存的** LLM 产物与 audit
    (out_llm_trial/... 这两个文件 golden 不碰, 仍是 llm_completed=true 的原样),
    entity_doc 会 `audit = dict(llm_audit)` 保留 counts, 只重建三键与 body。
    这是生产代码路径, 不是手工改 json。

用法: python .../fix_golden_side_effect.py [--apply]
"""
from __future__ import print_function

import argparse
import glob
import io
import json
import os
import shutil
import sys

ROOT = "D:/处理工具/2/multidoc-ocr-compare-main"
WT = os.path.join(ROOT, ".worktrees", "workbuddy")
sys.path.insert(0, WT)
os.chdir(WT)

from metapy.entity import entity_doc, entity_product_paths   # noqa: E402


def L(p):
    try:
        with io.open(p, encoding="utf-8-sig") as fh:
            return json.load(fh)
    except Exception:
        return None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args(argv)

    ids = [os.path.basename(p)[:-5] for p in glob.glob(os.path.join(WT, "golden", "main", "*.json"))]
    print(u"golden 样本 %d 篇" % len(ids))
    fixed = 0
    for doc in sorted(ids):
        for rel in ("out", os.path.join("zones", "zone_b", "out")):
            out_root = os.path.join(ROOT, rel)
            ddir = os.path.join(out_root, doc)
            if not os.path.isdir(ddir):
                continue
            prod_fp, aud_fp = entity_product_paths(doc, out_root, None)
            prod, aud = L(prod_fp), L(aud_fp)
            if not prod or not aud:
                print(u"  ! %s 无 LLM 产物, 跳过" % doc)
                break
            meta = L(os.path.join(ddir, "metadata.json")) or {}
            n_meta = sum(len(meta.get(k) or []) for k in ("funding", "software", "datasets"))
            n_rec = len(prod.get("records") or [])
            if n_meta >= n_rec and (aud.get("extraction_mode") == "rules+llm"):
                print(u"  = %-40s 已一致(三键 %d / records %d), 跳过" % (doc[:40], n_meta, n_rec))
                break
            print(u"  %s %-40s 三键 %d -> records %d (mode=%s)"
                  % (u"[修]" if args.apply else u"[计划]", doc[:40], n_meta, n_rec,
                     aud.get("extraction_mode")))
            if not args.apply:
                fixed += 1
                break
            shutil.copy2(os.path.join(ddir, "metadata.json"),
                         os.path.join(ddir, "metadata.json.pre_entity_fix"))
            entity_doc(doc, out_root, ner_root=None, llm_product=prod, llm_audit=aud)
            fixed += 1
            break
    print(u"\n%s %d 篇" % (u"已修" if args.apply else u"待修", fixed))
    return 0


if __name__ == "__main__":
    sys.exit(main())
