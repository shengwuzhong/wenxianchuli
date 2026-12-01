#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-20261130-JP-AUTHORS 机构串清洗回刷: 用新的 clean_affiliations 重算 affiliations（只改该字段）。

背景: 日文机构行前后常挂「正会員/学生会員/技術フェロー/工修/工博/博士(工学)」这类学会身份
或学位, 被当成机构名的一部分落盘。`metapy.common.clean_affiliation_text` 已做四位置剥离
(HEAD/DOT/MID/TAIL) + `<sub>` 残留清理 + 折叠去重 + 伪机构(投稿规定整句)剔除, 但存量产物
要重算才会变 —— 这里只重跑**纯函数**, 不重抽、不跑 OCR、不碰 unified/。

安全:
  * 默认 dry-run, --apply 才写;
  * 逐篇备份三个 metadata*.json 到 coordination/backups/T-20261130-JP-AUTHORS/;
  * 写前三条不变量, 违反则跳过该篇:
      ① 除 affiliations 外 metadata.json 无字段差异;
      ② affiliations 条数只减不增;
      ③ 新串必须是旧串本身或旧串清洗后的结果(不许凭空造串)。
  * 只改 metadata.json 的 affiliations 与 metadata_normalized.json 的 fields.affiliations。

用法:
    python coordination/tasks/T-20261130-JP-AUTHORS/clean_affil.py [--apply] [--csv out.csv]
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

from metapy.common import (clean_affiliations, clean_affiliation_text,      # noqa: E402
                           has_jp_role_mark, is_fake_affiliation)

ZR = (("A", "out"), ("B", os.path.join("zones", "zone_b", "out")))
FILES = ("metadata.json", "metadata_normalized.json", "metadata_audit.json")


def load(fp):
    with io.open(fp, encoding="utf-8-sig") as fh:
        return json.load(fh)


def dump(fp, obj):
    tmp = fp + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, fp)


def reason(old, new):
    """为验收报告分桶: 标记剥离 / 折叠去重 / 伪机构 / <sub>或前导垃圾 / 空白折叠。"""
    if any(has_jp_role_mark(a) and not has_jp_role_mark(clean_affiliation_text(a))
           for a in old):
        return u"会员/学位标记"
    if len(new) < len(old) and any(is_fake_affiliation(clean_affiliation_text(a))
                                   for a in old):
        return u"伪机构(整句)"
    if len(new) < len(old):
        return u"折叠去重"
    if any(re.search(u"</?sub>", a) for a in old):
        return u"<sub>残留"
    if any(clean_affiliation_text(a).strip(u" \u3000，,、；;・·)")
           != a.strip(u" \u3000，,、；;・·") for a in old):
        return u"前导垃圾/空白折叠"
    return u"其它"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--csv", default="")
    ap.add_argument("--backup", default=os.path.join(
        WT, "coordination", "backups", "T-20261130-JP-AUTHORS"))
    args = ap.parse_args(argv)

    plan, total, before_bad = [], 0, 0
    for z, rel in ZR:
        base = os.path.join(ROOT, rel)
        for name in sorted(os.listdir(base)):
            mp = os.path.join(base, name, "metadata.json")
            if not os.path.isfile(mp):
                continue
            total += 1
            try:
                meta = load(mp)
            except Exception:
                continue
            old = meta.get("affiliations") or []
            if not any(isinstance(a, str) for a in old):
                continue
            mark = any(isinstance(a, str) and has_jp_role_mark(a) for a in old)
            before_bad += 1 if mark else 0
            new = clean_affiliations(old)
            if new == old:
                continue
            plan.append({"zone": z, "doc": name, "dir": os.path.join(base, name),
                         "old": old, "new": new, "mark": mark,
                         "why": reason(old, new)})

    print(u"语料 %d 篇; 机构串带会员/学位标记 %d 篇; 待重算 %d 篇（其中标记类 %d）"
          % (total, before_bad, len(plan), sum(1 for p in plan if p["mark"])))

    done, skip = [], []
    for p in plan:
        allowed = set(p["old"]) | set(clean_affiliation_text(a) for a in p["old"])
        if len(p["new"]) > len(p["old"]):
            skip.append((p["doc"], u"条数变多"))
            continue
        if any(n not in allowed for n in p["new"]):
            skip.append((p["doc"], u"出现凭空新串"))
            continue
        if not args.apply:
            done.append(p)
            continue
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
            if meta.get("affiliations") != p["old"]:
                skip.append((p["doc"], u"落盘值与计划不符(疑似并发写)"))
                continue
            before = json.dumps(meta, sort_keys=True, ensure_ascii=False)
            meta["affiliations"] = p["new"]
            after = json.loads(json.dumps(meta))
            after["affiliations"] = p["old"]
            if json.dumps(after, sort_keys=True, ensure_ascii=False) != before:
                skip.append((p["doc"], u"除 affiliations 外有字段差异"))
                continue
            dump(mp, meta)
            sp = os.path.join(d, "metadata_normalized.json")
            if os.path.isfile(sp):
                side = load(sp)
                f = side.get("fields") or {}
                if "affiliations" in f:
                    f["affiliations"] = p["new"]
                    side["fields"] = f
                    dump(sp, side)
            done.append(p)
        except Exception as e:                        # noqa: BLE001
            for fn in FILES:
                s = os.path.join(bk, fn)
                if os.path.isfile(s):
                    shutil.copy2(s, os.path.join(d, fn))
            skip.append((p["doc"], u"%s: %s" % (type(e).__name__, e)))

    if args.apply:
        print(u"已写 %d 篇, 跳过 %d 篇" % (len(done), len(skip)))
    else:
        print(u"(预览模式, 加 --apply 执行; 待改 %d 篇)" % len(plan))
    cnt = collections.Counter(p["why"] for p in (done or plan))
    for k in sorted(cnt):
        print(u"  %-12s %d 篇" % (k, cnt[k]))
    for s in skip[:10]:
        print(u"  [跳过] %s: %s" % s)
    if args.csv:
        with io.open(args.csv, "w", encoding="utf-8-sig", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["zone", "doc", "reason", "old", "new"])
            for p in (done or plan):
                w.writerow([p["zone"], p["doc"], p["why"],
                            u" ‖ ".join(p["old"]), u" ‖ ".join(p["new"])])
        print(u"[csv] %s" % args.csv)
    return 0


if __name__ == "__main__":
    sys.exit(main())
