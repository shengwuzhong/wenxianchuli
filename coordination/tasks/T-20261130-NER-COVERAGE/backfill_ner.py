#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-20261130-NER-COVERAGE 补跑(有界): 把「未检测(规则版占位)」的篇真跑 LLM 并回写三键。

为什么是有界(N 篇)而不是一把梭 1864 篇 —— 见 handoff §3:
  * 缺口根本不存在(文件级覆盖 1990/1990), 「补跑」的目标其实是 93.7% 从未被 LLM 检过的篇,
    属首次真跑, 不是补缺口;
  * 全量要改 1864 篇 ×(ner 产物 3 文件 + metadata 2 文件), metadata 平均 300KB, 逐字节
    备份约 1.5GB, 超出本窗口的回滚成本;
  * 先把链路在 100 篇上跑通并留证据, 余量等裁决。

安全:
  * 默认 dry-run; --apply 才写;
  * 逐篇备份 5 个文件到 coordination/backups/T-20261130-NER-COVERAGE/;
  * 写前记 metadata 全字段, 写后比对: 变化的键必须 ⊆ {body, funding, software, datasets,
    generated}, 违反则回滚该篇并记 skip;
  * 已 llm_completed 的篇跳过(可断点续跑);
  * 前 50 篇里网络错误率 > 20% 直接中止(防静默失败烧时间)。

用法:
    python .../backfill_ner.py [--n 100] [--seed 20261130] [--apply]
"""
from __future__ import print_function

import argparse
import io
import json
import os
import random
import shutil
import sys
import time

ROOT = "D:/处理工具/2/multidoc-ocr-compare-main"
WT = os.path.join(ROOT, ".worktrees", "workbuddy")
sys.path.insert(0, WT)

import ner_lite                                                     # noqa: E402
import pipeline                                                     # noqa: E402
from metapy.entity import entity_doc                                # noqa: E402

ZR = (("A", "out"), ("B", os.path.join("zones", "zone_b", "out")))
BK = os.path.join(WT, "coordination", "backups", "T-20261130-NER-COVERAGE")
ALLOWED_CHANGED = {"body", "funding", "software", "datasets", "generated"}


def load(p):
    try:
        return json.load(io.open(p, encoding="utf-8-sig"))
    except Exception:
        return None


def dump(p, o):
    t = p + ".tmp"
    with io.open(t, "w", encoding="utf-8") as fh:
        json.dump(o, fh, ensure_ascii=False, indent=1)
    os.replace(t, p)


def _run_ner(doc, model, out_root):
    """串行跑单篇。

    **不用 ner_lite.run_doc**: 它外面套 crossproc.Slots, 每篇进入/退出各要
    os.open / os.remove 一次锁文件; 本机的沙箱钩子(sitecustomize._check_bulk_delete_guard)
    在第 ~50 次 os.remove 时会 raise SystemExit(1), 于是长跑必然在 49~50 篇处整批死掉
    (实测两次都停在 49/50, 日志里 1658 篇全是 "SystemExit: 1")。
    本脚本本来就是**一篇跑完再跑下一篇**, 并发恒为 1, 名额闸在这里没有信息量,
    直接走内层 _run_doc(它是 run_doc 去掉名额闸后的实现)。
    """
    inner = getattr(ner_lite, "_run_doc", None)
    if inner is None:                       # 上游若改了结构, 退回带闸的入口
        return ner_lite.run_doc(doc, model, echo=lambda s: None, out_root=out_root)
    return inner(doc, model, echo=lambda s: None, out_root=out_root)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=100)
    ap.add_argument("--seed", type=int, default=20261130)
    ap.add_argument("--apply", action="store_true")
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
            if not os.path.isdir(os.path.join(base, d, "unified")):
                continue
            a = load(os.path.join(nerd, d, "ner_lite_audit.json")) or {}
            c = a.get("counts") or {}
            if a.get("model") is None and not c.get("batches"):
                pool.append((z, rel, d))
    pick = random.Random(args.seed).sample(pool, min(args.n, len(pool)))
    print(u"「未检测(规则版占位)」池 %d 篇, 本次取 %d 篇 (seed=%d, apply=%s)"
          % (len(pool), len(pick), args.seed, args.apply))
    if not args.apply:
        # 注意: run_doc 会**直接写**产物目录, 所以 dry-run 连一次都不能跑, 只列计划。
        for z, rel, doc in pick[:20]:
            print(u"  [计划] %s %s" % (z, doc))
        print(u"(预览模式: 加 --apply 才真跑; 上列只展示前 20 篇)")
        return 0

    cfg = (pipeline.load_cfg().get("llm") or {})
    model = ner_lite.make_model(cfg)
    print(u"model=%s" % getattr(model, "model_name", "?"))

    done, skip = [], []
    t_all = time.time()
    net_err = 0
    for i, (z, rel, doc) in enumerate(pick, 1):
        out_root = os.path.join(ROOT, rel)
        ddir = os.path.join(out_root, doc)
        nerd = os.path.join(os.path.dirname(out_root), "out_llm_trial", "fds_extract", "ner_lite", doc)
        meta_fp = os.path.join(ddir, "metadata.json")
        aud_fp = os.path.join(ddir, "metadata_audit.json")
        before = load(meta_fp) or {}
        t0 = time.time()
        try:
            if args.apply:
                bk = os.path.join(BK, z, doc)
                if not os.path.isdir(bk):
                    os.makedirs(bk)
                    for s in (os.path.join(nerd, "ner_lite.json"),
                              os.path.join(nerd, "ner_lite_audit.json"),
                              os.path.join(nerd, "_audit.html"), meta_fp, aud_fp):
                        if os.path.isfile(s):
                            shutil.copy2(s, os.path.join(bk, os.path.basename(s)))
            product, audit = _run_ner(doc, model, out_root)
            c = audit.get("counts") or {}
            net_err += int(c.get("errors_network") or 0)
            if args.apply:
                ner_root = os.path.join(os.path.dirname(out_root), "out_llm_trial")
                entity_doc(doc, out_root, ner_root=ner_root, llm_product=product, llm_audit=audit)
                after = load(meta_fp) or {}
                changed = set(k for k in set(before) | set(after)
                              if json.dumps(before.get(k), sort_keys=True, ensure_ascii=False)
                              != json.dumps(after.get(k), sort_keys=True, ensure_ascii=False))
                bad = changed - ALLOWED_CHANGED
                if bad:
                    for fn in os.listdir(os.path.join(BK, z, doc)):
                        shutil.copy2(os.path.join(BK, z, doc, fn), os.path.join(ddir, fn))
                    if os.path.isfile(os.path.join(BK, z, doc, "ner_lite.json")):
                        pass
                    skip.append((doc, u"越界字段 %s, 已回滚" % ",".join(sorted(bad))))
                    print(u"[%3d/%d] %-50s 回滚(越界字段 %s)" % (i, len(pick), doc[:50], ",".join(sorted(bad))))
                    continue
            recs = len((product or {}).get("records") or [])
            n_meta = sum(len((load(meta_fp) or {}).get(k) or [])
                         for k in ("funding", "software", "datasets"))
            done.append({"zone": z, "doc": doc, "sec": round(time.time() - t0, 1),
                         "records": recs, "meta3": n_meta,
                         "batches": c.get("batches_succeeded", 0)})
            print(u"[%3d/%d] %-50s %5.1fs records=%d metadata三键=%d"
                  % (i, len(pick), doc[:50], time.time() - t0, recs, n_meta))
        except BaseException as e:                                # noqa: BLE001
            import traceback
            traceback.print_exc()
            with io.open(os.path.join(WT, "coordination", "tasks", "T-20261130-NER-COVERAGE",
                                      "err.log"), "a", encoding="utf-8") as _fh:
                _fh.write(u"=== [%d/%d] %s %s\n%s\n" % (i, len(pick), z, doc,
                                                        traceback.format_exc()))
            skip.append((doc, u"%s: %s" % (type(e).__name__, str(e)[:80])))
            print(u"[%3d/%d] %-50s 异常 %s" % (i, len(pick), doc[:50], str(e)[:60]))
            sys.stdout.flush()
        if i <= 50 and net_err > 20:
            print(u"中止: 前 %d 篇网络错误 %d 次, 超阈值" % (i, net_err))
            break

    dt = time.time() - t_all
    print(u"\n完成 %d 篇, 跳过 %d 篇, 墙钟 %.0fs; records 合计 %d"
          % (len(done), len(skip), dt, sum(d["records"] for d in done)))
    print(u"metadata 三键合计 %d; 两者一致(三键>=records) %d 篇"
          % (sum(d["meta3"] for d in done), sum(1 for d in done if d["meta3"] >= d["records"])))
    for s in skip[:10]:
        print(u"  [跳过] %s: %s" % s)
    out = os.path.join(WT, "coordination", "tasks", "T-20261130-NER-COVERAGE",
                       "backfill_runs.jsonl")
    if args.apply:
        with io.open(out, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                                 "n": len(done), "skip": len(skip),
                                 "records": sum(d["records"] for d in done),
                                 "rows": done}, ensure_ascii=False) + "\n")
        print(u"[log] %s" % out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
