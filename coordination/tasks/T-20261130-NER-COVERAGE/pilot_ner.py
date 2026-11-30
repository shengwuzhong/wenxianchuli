#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-20261130-NER-COVERAGE 试点: 抽 N 篇「未检测(规则版占位)」真跑 LLM, 量收益率与耗时。

只写临时目录 —— 不碰 out/ 与 out_llm_trial/。目的是给「是否全量补跑」提供数据:
  * 单篇平均耗时 / 批次数 → 全量 1864 篇的时间与 token 预估
  * 新增 records / admitted → 全量能换回多少实体
  * errors_network / 限流占比 → 批量跑会不会静默失败

用法:
    set KCI_ZJLAB_KEY=... && python coordination/tasks/T-20261130-NER-COVERAGE/pilot_ner.py --n 30 --seed 20261130
"""
from __future__ import print_function

import argparse
import io
import json
import os
import random
import shutil
import sys
import tempfile
import time

ROOT = "D:/处理工具/2/multidoc-ocr-compare-main"
WT = os.path.join(ROOT, ".worktrees", "workbuddy")
sys.path.insert(0, WT)

import ner_lite                                                     # noqa: E402
import pipeline                                                     # noqa: E402

ZR = (("A", "out"), ("B", os.path.join("zones", "zone_b", "out")))


def load(p):
    try:
        return json.load(io.open(p, encoding="utf-8-sig"))
    except Exception:
        return None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=30)
    ap.add_argument("--seed", type=int, default=20261130)
    args = ap.parse_args(argv)

    if not (os.environ.get("KCI_ZJLAB_KEY") or os.environ.get("KCI_LLM_KEY")):
        print(u"无 key, 退出")
        return 2

    pool = []
    for z, rel in ZR:
        base = os.path.join(ROOT, rel)
        nerd = os.path.join(os.path.dirname(base), "out_llm_trial", "fds_extract", "ner_lite")
        for d in sorted(os.listdir(base)):
            if not os.path.isfile(os.path.join(base, d, "metadata.json")):
                continue
            a = load(os.path.join(nerd, d, "ner_lite_audit.json")) or {}
            c = a.get("counts") or {}
            if a.get("model") is None and not c.get("batches"):
                pool.append((z, rel, d, (load(os.path.join(base, d, "metadata.json")) or {}).get("body") or ""))
    print(u"「未检测(规则版占位)」池 %d 篇, 抽 %d 篇 (seed=%d)" % (len(pool), args.n, args.seed))
    pick = random.Random(args.seed).sample(pool, min(args.n, len(pool)))

    cfg = (pipeline.load_cfg().get("llm") or {})
    model = ner_lite.make_model(cfg)
    print(u"model=%s" % getattr(model, "model_name", "?"))

    tmp = tempfile.mkdtemp(prefix="ner_pilot_")
    rows = []
    try:
        for i, (z, rel, doc, body) in enumerate(pick, 1):
            dst = os.path.join(tmp, doc)
            os.makedirs(dst)
            shutil.copytree(os.path.join(ROOT, rel, doc, "unified"), os.path.join(dst, "unified"))
            t0 = time.time()
            err = ""
            try:
                product, audit = ner_lite.run_doc(doc, model, echo=lambda s: None, out_root=tmp)
            except Exception as e:                                  # noqa: BLE001
                product, audit, err = None, {}, "%s: %s" % (type(e).__name__, e)
            dt = time.time() - t0
            c = (audit or {}).get("counts") or {}
            recs = len((product or {}).get("records") or [])
            kinds = {}
            for r in (product or {}).get("records") or []:
                kinds[r.get("kind")] = kinds.get(r.get("kind"), 0) + 1
            rows.append({"zone": z, "doc": doc, "sec": round(dt, 2), "chars": len(body),
                         "batches": c.get("batches", 0), "ok_batches": c.get("batches_succeeded", 0),
                         "fail_batches": c.get("batches_failed", 0), "net_err": c.get("errors_network", 0),
                         "in_chars": c.get("input_chars", 0), "recs": recs,
                         "kinds": kinds, "err": err})
            print(u"[%2d/%d] %-52s %5.1fs batches=%d/%d net=%d records=%d %s"
                  % (i, len(pick), doc[:52], dt, c.get("batches_succeeded", 0), c.get("batches", 0),
                     c.get("errors_network", 0), recs, err[:40]))
            shutil.rmtree(dst, ignore_errors=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    n = len(rows)
    tot_sec = sum(r["sec"] for r in rows)
    tot_in = sum(r["in_chars"] for r in rows)
    tot_rec = sum(r["recs"] for r in rows)
    with_rec = sum(1 for r in rows if r["recs"] > 0)
    net = sum(r["net_err"] for r in rows)
    pool_n = len(pool)
    print(u"\n试点 %d 篇: 总耗时 %.0fs (均 %.1fs/篇), 输入 %d 字符, 新增 records %d (有记录的篇数 %d=%.0f%%), 网络错误 %d"
          % (n, tot_sec, tot_sec / max(1, n), tot_in, tot_rec, with_rec,
             100.0 * with_rec / max(1, n), net))
    kind = {}
    for r in rows:
        for k, v in r["kinds"].items():
            kind[k] = kind.get(k, 0) + v
    print(u"records 按 kind: %s" % json.dumps(kind, ensure_ascii=False))
    print(u"\n全量外推(池 %d 篇): 顺序 %.1f 分钟; LLM 并发 2 路约 %.1f 分钟; 输入字符 %.1f 万"
          % (pool_n, tot_sec / 60.0 / max(1, n) * pool_n,
             tot_sec / 60.0 / max(1, n) * pool_n / 2.0, tot_in / max(1, n) * pool_n / 1e4))
    out = os.path.join(WT, "coordination", "tasks", "T-20261130-NER-COVERAGE", "pilot.json")
    with io.open(out, "w", encoding="utf-8") as fh:
        json.dump({"n": n, "pool": pool_n, "rows": rows}, fh, ensure_ascii=False, indent=1)
    print(u"[json] %s" % out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
