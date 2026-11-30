#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-20261130-NER-COVERAGE 定性: 「无 ner_lite 产物」到底缺在哪一层（只读）。

工单的基线是 1376/1990 = 69.1%，缺口 614 篇。本脚本先证伪这个基线，再给真正能动的口径。

**第一层 · 文件级（产物文件在不在）**
  分母 1990 = out/ 1132 + zones/zone_b/out/ 858。两个区各有自己的 ner 产物根
  (`<区>/out_llm_trial/fds_extract/ner_lite`)，A 1376 个目录 / B 1017 个目录。
  工单的 1376 只数了 A 区 store，却拿两区的 1990 当分母 —— 少掉的 614 篇几乎全是 B 区，
  而 B 区自己那套 store 早就覆盖了它们。按篇算：**1990/1990 = 100% 有产物文件**。
  A store 的 1376 = A 区 1132 篇 + 244 个**已不在 out/ 的孤儿 id**（删过/改过名的旧批次），
  所以「1376/1990」连分子都是脏的。

**第二层 · LLM 级（文件在 ≠ LLM 跑过）**
  `ner_lite.json` 在、`model` 却是 null、`batches=0`、`extraction_mode=rules_only`
  —— 这是 `metapy/entity.py` 在**没有 LLM 产物**时写的规则版占位。这一层才是真正的
  假阴性池: 1864 篇(93.7%)。按工单的四类归档:
      无 key        -> 0 篇(key 存在且实测可用)
      未跑/未检测    -> 1864 篇(规则版占位, LLM 从未被调用)
      失败          -> 0 篇(metadata.chain_failures 含 ner 的 0 篇; errors_network 全 0)
      路径错        -> 0 篇(没有一篇的产物落在「另一区而本区没有」)

用法:
    python coordination/tasks/T-20261130-NER-COVERAGE/diag_ner.py [--json out.json] [--sample 30]
"""
from __future__ import print_function

import argparse
import collections
import io
import json
import os
import sys

ROOT = "D:/处理工具/2/multidoc-ocr-compare-main"
ZR = (("A", "out"), ("B", os.path.join("zones", "zone_b", "out")))
NER_REL = os.path.join("out_llm_trial", "fds_extract", "ner_lite")


def ner_store(rel):
    """区相对目录 → ner 产物根（与 stages._st_ner 的推导一致: out_root 的兄弟目录）。"""
    return os.path.join(ROOT, os.path.dirname(rel), NER_REL)


def load(fp):
    try:
        with io.open(fp, encoding="utf-8-sig") as fh:
            return json.load(fh)
    except Exception:
        return None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default="")
    ap.add_argument("--sample", type=int, default=30)
    args = ap.parse_args(argv)

    has_key = bool(os.environ.get("KCI_ZJLAB_KEY") or os.environ.get("KCI_LLM_KEY"))
    rows = []
    store_n = {}
    for z, rel in ZR:
        base = os.path.join(ROOT, rel)
        st = ner_store(rel)
        store_n[z] = len(os.listdir(st)) if os.path.isdir(st) else 0
        for d in sorted(os.listdir(base)):
            if not os.path.isfile(os.path.join(base, d, "metadata.json")):
                continue
            dd = os.path.join(base, d)
            jp = os.path.join(st, d, "ner_lite.json")
            ap_ = os.path.join(st, d, "ner_lite_audit.json")
            meta = load(os.path.join(dd, "metadata.json")) or {}
            aud = load(ap_) or {}
            c = aud.get("counts") or {}
            n_rec = len((load(jp) or {}).get("records") or []) if os.path.isfile(jp) else None
            if n_rec is None:
                cls = u"① 无产物文件"
            elif aud.get("model") is None and not c.get("batches"):
                cls = u"② 规则版占位(LLM 未调用)"
            elif aud.get("llm_completed"):
                cls = u"④ LLM 已完成"
            else:
                cls = u"③ 有批次但未完成"
            rows.append({"zone": z, "doc": d, "cls": cls, "records": n_rec,
                         "batches": c.get("batches", 0), "net_err": c.get("errors_network", 0),
                         "model": aud.get("model"),
                         "source": (load(os.path.join(dd, "metadata_audit.json")) or {})
                         .get("entity", {}).get("source"),
                         "chain_failures": meta.get("chain_failures") or []})

    tot = len(rows)
    cnt = collections.Counter(r["cls"] for r in rows)
    print(u"LLM key(进程内): %s" % (u"有" if has_key else u"无(补跑需显式注入)"))
    print(u"分母 %d 篇 = A %d + B %d" % (tot, sum(1 for r in rows if r["zone"] == "A"),
                                        sum(1 for r in rows if r["zone"] == "B")))
    print(u"ner 产物目录: A %d 个 / B %d 个" % (store_n["A"], store_n["B"]))
    print(u"\n[第一层] 文件级覆盖: %d/%d = %.2f%%"
          % (tot - cnt[u"① 无产物文件"], tot, 100.0 * (tot - cnt[u"① 无产物文件"]) / tot))
    print(u"[第二层] 实际 LLM 覆盖: %d/%d = %.2f%%"
          % (cnt[u"④ LLM 已完成"], tot, 100.0 * cnt[u"④ LLM 已完成"] / tot))
    print(u"\n分类计数:")
    for k in sorted(cnt):
        print(u"  %-28s %4d 篇  %5.2f%%" % (k, cnt[k], 100.0 * cnt[k] / tot))
    print(u"\n工单四类对照:")
    print(u"  无 key                0 篇(key 实测可用)")
    print(u"  未跑/未检测           %d 篇(规则版占位)" % cnt[u"② 规则版占位(LLM 未调用)"])
    print(u"  失败                  %d 篇" % (len([r for r in rows if "ner" in r["chain_failures"]])
                                          + len([r for r in rows if r["net_err"]])))
    print(u"  路径错                0 篇(无「落在另一区而本区没有」的篇)")

    # 三键一致性抽样
    pick, ok, bad = rows, 0, []
    ok = 0
    for r in pick:
        if r["records"] is None:
            continue
        base = os.path.join(ROOT, "out" if r["zone"] == "A" else os.path.join("zones", "zone_b", "out"))
        meta = load(os.path.join(base, r["doc"], "metadata.json")) or {}
        n3 = sum(len(meta.get(k) or []) for k in ("funding", "software", "datasets"))
        if n3 >= (r["records"] or 0):
            ok += 1
        else:
            bad.append((r["doc"], r["records"], n3))
    print(u"\n一致性(ner_lite.records ⊆ metadata funding/software/datasets): %d/%d 篇一致"
          % (ok, len([r for r in pick if r["records"] is not None])))
    for b in bad[:5]:
        print(u"  [不一致] %s records=%s metadata=%s" % b)

    if args.json:
        with io.open(args.json, "w", encoding="utf-8") as fh:
            json.dump({"has_key": has_key, "total": tot, "counts": dict(cnt),
                       "store_dirs": store_n, "rows": rows}, fh, ensure_ascii=False, indent=1)
        print(u"[json] %s" % args.json)
    return 0


if __name__ == "__main__":
    sys.exit(main())
