#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-20261130-JP-AUDIT 定点回刷: 只重算 volume/issue 并写审计证据, 不碰其他字段。

为什么需要回刷: `volume_source` 是 issue 阶段新产出的审计键, 存量产物里没有。
「132 篇目标 100% 有 volume_source」只能靠重算这 132 篇落地; 同时把 VOL 规则
的修正写进 metadata.json, 否则指标快照(pages 之外的 12 项 bug 指标读落盘值)
永远看不到改善。

为什么不跑 issue_doc 整段: 那会连带重写 journal/journal_en/keywords/pages ——
journal 会被 JSTAGE 兜底前的空值覆盖(见 tools/jname_rerun.py 的 ALLOW 注释),
keywords 属 T-JP-KW 的判定范围。这里**只**写 volume/issue 两个字段与 audit.issue
里的卷号证据键, 其余字节不动。

安全性:
  * 默认 dry-run, 加 --apply 才写;
  * 逐篇备份 metadata*.json 三个文件到 coordination/backups/T-20261130-JP-AUDIT/(已存在不覆盖);
  * 写前逐个断言「除 volume/issue 外无字段差异」, 违反则该篇跳过并记 violation;
  * 逐篇异常隔离。

用法:
  python coordination/tasks/T-20261130-JP-AUDIT/refresh_vol.py            # 预览
  python coordination/tasks/T-20261130-JP-AUDIT/refresh_vol.py --apply --csv /tmp/audit.csv
"""
from __future__ import print_function

import argparse
import collections
import csv
import io
import json
import os
import re
import shutil
import sys

ROOT = "D:/处理工具/2/multidoc-ocr-compare-main"
WT = os.path.join(ROOT, ".worktrees", "workbuddy")
sys.path.insert(0, WT)
sys.path.insert(0, os.path.join(WT, "tools"))

import metapy.issue as issue          # noqa: E402
from jname_diag import build_source  # noqa: E402

PID = re.compile(r"^(\d+)_([A-Za-z][A-Za-z0-9\.\-]{2,})_(\d+)_(\d+)_")
ZONES = (("A", "out"), ("B", os.path.join("zones", "zone_b", "out")))
FILES = ("metadata.json", "metadata_normalized.json", "metadata_audit.json")
VOL_KEYS = ("volume", "issue")


def val(m, k):
    v = m.get(k)
    return (v.get("value") if isinstance(v, dict) else v)


def load(fp):
    with io.open(fp, encoding="utf-8-sig") as fh:
        return json.load(fh)


def dump(fp, obj):
    tmp = fp + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, fp)


def collect(root):
    """返回 [(zone, rel, doc, meta_path)]。"""
    out = []
    for zid, rel in ZONES:
        d = os.path.join(root, rel)
        if not os.path.isdir(d):
            continue
        for name in sorted(os.listdir(d)):
            mp = os.path.join(d, name, "metadata.json")
            if os.path.isfile(mp):
                out.append((zid, rel, name, mp))
    return out


def targets(rows):
    """132 篇「把期当卷」目标: 卷写成了期号且不等于目录卷。"""
    t = set()
    for _z, _rel, doc, mp in rows:
        pm = PID.match(doc)
        if not pm:
            continue
        try:
            meta = load(mp)
        except Exception:
            continue
        v, i = str(val(meta, "volume") or ""), str(val(meta, "issue") or "")
        if v and v != pm.group(3) and v == pm.group(4):
            t.add(doc)
    return t


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=ROOT)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--csv", default="")
    ap.add_argument("--set", dest="scope", default="targets+fill",
                    choices=("targets", "targets+fill", "diff"),
                    help="targets=只回刷 132 篇把期当卷目标; "
                         "targets+fill=再加「原卷为空、新卷非空」的补空篇(默认, 只加不覆盖, "
                         "是卷非空率不再下降的必要条件); "
                         "diff=只要重算值与落盘值不同就回刷(会连带把 11-24 之后其它规则"
                         "的漂移一起落盘, 未逐篇核过, 慎用)")
    ap.add_argument("--backup", default=os.path.join(
        WT, "coordination", "backups", "T-20261130-JP-AUDIT"))
    args = ap.parse_args(argv)

    rows = collect(args.root)
    tgt = targets(rows)
    print(u"语料 %d 篇; 「把期当卷」目标 %d 篇" % (len(rows), len(tgt)))

    plan, skipped, viol = [], [], []
    for zid, rel, doc, mp in rows:
        doc_dir = os.path.join(args.root, rel, doc)
        src, npages = build_source(doc_dir)
        if not src:
            skipped.append((doc, "无 unified 行"))
            continue
        try:
            res = issue.extract(src, npages, set())
        except Exception as e:                       # noqa: BLE001
            skipped.append((doc, "%s: %s" % (type(e).__name__, e)))
            continue
        audit = res.pop("_audit")
        res.pop("_internal", None)
        new_v = (res["volume"] or {}).get("value")
        new_i = (res["issue"] or {}).get("value")
        meta = load(mp)
        old_v, old_i = val(meta, "volume"), val(meta, "issue")
        need = (doc in tgt)
        if not need and args.scope in ("targets+fill", "diff"):
            pm = PID.match(doc)
            agree = bool(pm) and str(new_v) == pm.group(3)
            # 补空只加不覆盖, 且要有第二个独立信源: 目录名里的卷号与重算值一致才补。
            # 否则空白换成一个没根据的数字, 比留空更糟(工单: 填充错了比留空更糟)。
            need = ((args.scope == "diff" and (new_v, new_i) != (old_v, old_i))
                    or (new_v is not None and old_v is None and agree))
        if not need:
            continue
        plan.append({"zone": zid, "rel": rel, "doc": doc, "dir": doc_dir,
                     "old_v": old_v, "old_i": old_i, "new_v": new_v, "new_i": new_i,
                     "vol": res["volume"], "iss": res["issue"], "audit": audit})

    print(u"待回刷 %d 篇（其余 %d 篇跳过）" % (len(plan), len(skipped)))
    cnt = collections.Counter()
    for p in plan:
        cnt["改变卷值" if p["new_v"] != p["old_v"] else "卷不变"] += 1
        cnt["volume_source=" + str(p["audit"].get("volume_source"))] += 1
        if p["audit"].get("volume_conflict") is not None:
            cnt["有 volume_conflict"] += 1
    for k in sorted(cnt):
        print(u"  %-28s %d" % (k, cnt[k]))

    if not args.apply:
        print(u"(预览模式, 加 --apply 执行)")
        return 0

    done = []
    for p in plan:
        d = p["dir"]
        bk = os.path.join(args.backup, p["zone"], p["doc"])
        if not os.path.isdir(bk):
            os.makedirs(bk)
            for fn in FILES:
                s = os.path.join(d, fn)
                if os.path.isfile(s):
                    shutil.copy2(s, os.path.join(bk, fn))
        try:
            mp = os.path.join(d, "metadata.json")
            meta = load(mp)
            before = dict(meta)
            meta["volume"] = p["vol"]
            meta["issue"] = p["iss"]
            diff = [k for k in set(before) | set(meta)
                    if json.dumps(before.get(k), sort_keys=True, ensure_ascii=False)
                    != json.dumps(meta.get(k), sort_keys=True, ensure_ascii=False)]
            extra = [k for k in diff if k not in VOL_KEYS]
            if extra:                            # 只允许 volume/issue 变
                viol.append((p["doc"], ",".join(extra)))
                continue
            dump(mp, meta)

            sp = os.path.join(d, "metadata_normalized.json")
            if os.path.isfile(sp):
                side = load(sp)
                f = side.get("fields") or {}
                if f:
                    for k, field in (("volume", p["vol"]), ("issue", p["iss"])):
                        if k in f:
                            if isinstance(f[k], dict):
                                f[k]["value"] = field.get("value")
                                f[k]["confidence"] = field.get("confidence")
                            else:
                                f[k] = field.get("value")
                    side["fields"] = f
                    dump(sp, side)

            ap_ = os.path.join(d, "metadata_audit.json")
            audit = load(ap_) if os.path.isfile(ap_) else {}
            seg = audit.get("issue") if isinstance(audit.get("issue"), dict) else {}
            for k in ("volume_source", "volume_conflict", "volume_candidates",
                      "issue_candidates", "issue_dropped_same_as_volume"):
                seg[k] = p["audit"].get(k)
            audit["issue"] = seg
            dump(ap_, audit)
            done.append(p)
        except Exception as e:                   # noqa: BLE001  单篇失败整篇回滚
            for fn in FILES:
                s = os.path.join(bk, fn)
                if os.path.isfile(s):
                    shutil.copy2(s, os.path.join(d, fn))
            viol.append((p["doc"], "%s: %s" % (type(e).__name__, e)))

    print(u"已写 %d 篇, 跳过 %d 篇, 违例 %d 篇" % (len(done), len(skipped), len(viol)))
    for v in viol[:10]:
        print(u"  [违例] %s: %s" % v)
    if args.csv:
        with io.open(args.csv, "w", encoding="utf-8-sig", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["zone", "doc", "old_vol", "new_vol", "old_issue", "new_issue",
                        "volume_source", "volume_conflict"])
            for p in done:
                w.writerow([p["zone"], p["doc"], p["old_v"], p["new_v"], p["old_i"],
                            p["new_i"], p["audit"].get("volume_source"),
                            p["audit"].get("volume_conflict")])
        print(u"[csv] %s" % args.csv)
    return 0 if not viol else 1


if __name__ == "__main__":
    sys.exit(main())
