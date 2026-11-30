#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-20261130-JP-KW 端到端 30 篇样本: 在临时 out 根上重跑元数据链, 声明 keywords_auto 差异。

工单验收: 「若改规则: keywords 非空率上升, 且复跑 30 篇端到端样本声明 keywords_auto 差异」。
这里对 30 篇（固定种子, 取自「落盘 keywords 空、当前规则能抽」的池子）复制 unified/ 到
临时 out 根, 按生产顺序跑 front → abs → issue → normalize, 再与原落盘值对照:
  keywords       —— 真关键词（原文抽出）
  keywords_auto  —— Sudachi 自动补的（ensure_keywords, 仅在 keywords 为空时填）
  keywords_source—— 'auto' 表示来自自动补

用法:
    python coordination/tasks/T-20261130-JP-KW/e2e_kw_sample.py [--sample 30] [--seed 20261130]
"""
from __future__ import print_function

import argparse
import collections
import io
import json
import os
import random
import shutil
import sys
import tempfile
import traceback

ROOT = "D:/处理工具/2/multidoc-ocr-compare-main"
WT = os.path.join(ROOT, ".worktrees", "workbuddy")
sys.path.insert(0, WT)

import metapy                                        # noqa: E402
from metapy.normalize_meta import normalize_doc      # noqa: E402

ZR = (("A", "out"), ("B", os.path.join("zones", "zone_b", "out")))
CHAIN = (("front", metapy.front_doc), ("abs", metapy.abstract_doc),
         ("issue", metapy.issue_doc))


def load(p):
    return json.load(io.open(p, encoding="utf-8"))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", type=int, default=30)
    ap.add_argument("--seed", type=int, default=20261130)
    args = ap.parse_args(argv)

    # 池子: 落盘 keywords 空(靠 auto 或什么都没有)
    pool = []
    for z, rel in ZR:
        base = os.path.join(ROOT, rel)
        for name in sorted(os.listdir(base)):
            mp = os.path.join(base, name, "metadata.json")
            if not os.path.isfile(mp) or not os.path.isdir(os.path.join(base, name, "unified")):
                continue
            m = load(mp)
            if not (m.get("keywords") or []):
                pool.append((z, rel, name))
    pick = random.Random(args.seed).sample(pool, min(args.sample, len(pool)))
    print(u"池 %d 篇, 抽 %d 篇（seed=%d）" % (len(pool), len(pick), args.seed))

    tmp = tempfile.mkdtemp(prefix="kw_e2e_")
    counts = collections.Counter()
    rows = []
    try:
        for z, rel, doc in pick:
            src_dir = os.path.join(ROOT, rel, doc)
            out_root = os.path.join(tmp, z)
            dst_dir = os.path.join(out_root, doc)
            if not os.path.isdir(dst_dir):
                os.makedirs(dst_dir)
                shutil.copytree(os.path.join(src_dir, "unified"),
                                os.path.join(dst_dir, "unified"))
            err = ""
            for label, fn in CHAIN:
                try:
                    fn(doc, out_root)
                except Exception as e:                   # noqa: BLE001
                    err = "%s: %s" % (label, type(e).__name__)
                    break
            if not err:
                try:
                    normalize_doc(doc, out_root)
                except Exception as e:                   # noqa: BLE001
                    err = "normalize: %s" % type(e).__name__
            old = load(os.path.join(src_dir, "metadata.json"))
            new = load(os.path.join(dst_dir, "metadata.json")) if os.path.isfile(
                os.path.join(dst_dir, "metadata.json")) else {}
            o_kw = old.get("keywords") or []
            n_kw = new.get("keywords") or []
            o_auto = len(old.get("keywords_auto") or [])
            n_auto = len(new.get("keywords_auto") or [])
            rows.append({"zone": z, "doc": doc, "err": err,
                         "old_kw": len(o_kw), "new_kw": len(n_kw),
                         "old_auto": o_auto, "new_auto": n_auto,
                         "src": str(new.get("keywords_source")),
                         "sample": u" / ".join(n_kw[:3])})
            counts["新抽出关键词" if n_kw else "仍为空"] += 1
            counts["auto_旧有" if o_auto else "auto_旧无"] += 1
            counts["auto_新有" if n_auto else "auto_新无"] += 1
            if err:
                counts["失败"] += 1
    finally:
        print(u"临时 out 根: %s（保留以便复核）" % tmp)

    print(u"\n| # | 文档 | 旧 kw | 新 kw | 旧 auto | 新 auto | keywords_source | 新值样例 | 错误 |")
    print(u"|---|------|-------|-------|---------|---------|-----------------|----------|------|")
    for i, r in enumerate(rows, 1):
        print(u"| %d | %s | %d | %d | %d | %d | %s | %s | %s |"
              % (i, r["doc"], r["old_kw"], r["new_kw"], r["old_auto"], r["new_auto"],
                 r["src"], r["sample"][:40].replace("|", "\\|") or u"—", r["err"] or u""))
    print(u"\n汇总: " + u", ".join(u"%s=%d" % (k, v) for k, v in counts.most_common()))
    n_kw = sum(1 for r in rows if r["new_kw"])
    n_auto_when_kw = sum(1 for r in rows if r["new_kw"] and r["new_auto"])
    print(u"新抽出的 %d 篇里, 同时带 keywords_auto 的 %d 篇（应为 0: 有真关键词就不该再补自动词）"
          % (n_kw, n_auto_when_kw))
    return 0


if __name__ == "__main__":
    sys.exit(main())
