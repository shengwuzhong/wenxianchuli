#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-20261130-JP-AUTHORS 定性: 「作者空但正文非空」415 篇的四类归因（60 篇样本）。

只读（只写临时目录）。对每篇在临时 out 根上重跑 front 阶段, 看**当前规则**能否抽出作者:
  A 规则漏抽/存量漂移 —— 现在能抽出（原文有, 旧产物没有）
  B OCR 未读         —— 首页文本里连疑似作者行都没有, 且正文开头的 OCR 内容明显残缺
  C 原文无           —— 首页确实没有作者行(匿名报道/抄録/表紙)
  D 歧义             —— 有疑似行但规则判不出(人名不像人名 / 中英混排 / 只剩机构)

用法:
    python coordination/tasks/T-20261130-JP-AUTHORS/diag_authors.py [--sample 60] [--seed 20261130]
"""
from __future__ import print_function

import argparse
import io
import json
import os
import random
import re
import shutil
import sys
import tempfile

ROOT = "D:/处理工具/2/multidoc-ocr-compare-main"
WT = os.path.join(ROOT, ".worktrees", "workbuddy")
sys.path.insert(0, WT)

import metapy  # noqa: E402

ZR = (("A", "out"), ("B", os.path.join("zones", "zone_b", "out")))
# 疑似作者行: 2~8 个汉/假名字 + 空白分隔, 或拉丁姓 首字母大写 ≥2 词
SUSPECT = re.compile(u"^[\\u4e00-\\u9fff\\u3040-\\u30ff\\s·・]{4,40}$|"
                     u"^[A-Z][a-z]+\\s+[A-Z][A-Za-z\\.\\-]+(?:[,\\s]+[A-Z][a-z]+\\s+[A-Z][A-Za-z\\.\\-]+)*$")
ORG = re.compile(u"(大学|学院|研究所|学会|協会|会社|センター|大学院|Dept|Institute|University|Laborator)")


def page0_lines(base, doc):
    fp = os.path.join(base, doc, "unified", "page_0.json")
    if not os.path.isfile(fp):
        return []
    try:
        j = json.load(io.open(fp, encoding="utf-8"))
    except Exception:
        return []
    out = []
    for u in j.get("unified") or []:
        for ln in (u.get("main_text") or "").split("\n"):
            if ln.strip():
                out.append(ln.strip())
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", type=int, default=60)
    ap.add_argument("--seed", type=int, default=20261130)
    args = ap.parse_args(argv)

    pool = []
    for z, rel in ZR:
        base = os.path.join(ROOT, rel)
        for name in sorted(os.listdir(base)):
            mp = os.path.join(base, name, "metadata.json")
            if not os.path.isfile(mp) or not os.path.isdir(os.path.join(base, name, "unified")):
                continue
            m = json.load(io.open(mp, encoding="utf-8"))
            body = (m.get("body") or "")
            if (m.get("authors") or []) or not (body.strip() or len(body) > 0):
                continue
            pool.append((z, rel, name))
    pick = random.Random(args.seed).sample(pool, min(args.sample, len(pool)))
    print(u"池 %d 篇（作者空、正文非空）, 抽 %d 篇（seed=%d）" % (len(pool), len(pick), args.seed))

    tmp = tempfile.mkdtemp(prefix="authors_e2e_")
    rows = []
    try:
        for z, rel, doc in pick:
            src = os.path.join(ROOT, rel, doc)
            out_root = os.path.join(tmp, z)
            dst = os.path.join(out_root, doc)
            if not os.path.isdir(dst):
                os.makedirs(dst)
                shutil.copytree(os.path.join(src, "unified"), os.path.join(dst, "unified"))
            err = ""
            try:
                metapy.front_doc(doc, out_root)
            except Exception as e:                    # noqa: BLE001
                err = "%s: %s" % (type(e).__name__, e)
            got = []
            mp = os.path.join(dst, "metadata.json")
            if os.path.isfile(mp):
                got = json.load(io.open(mp, encoding="utf-8")).get("authors") or []
            lines = page0_lines(os.path.join(ROOT, rel), doc)
            susp = [ln for ln in lines[:25] if SUSPECT.match(ln) and not ORG.search(ln)]
            if got:
                cls = u"A 规则漏抽/存量漂移"
            elif err:
                cls = u"B OCR 未读(阶段异常)"
            elif susp:
                cls = u"D 歧义"
            else:
                cls = u"C 原文无"
            rows.append({"zone": z, "doc": doc, "cls": cls, "n": len(got),
                         "susp": susp[0] if susp else "", "err": err})
    finally:
        print(u"临时 out 根: %s" % tmp)

    names = sorted(set(r["cls"] for r in rows))
    import collections
    cnt = collections.Counter(r["cls"] for r in rows)
    print(u"\n| # | 文档 | 类别 | 抽出作者数 | 首页疑似作者行 |")
    print(u"|---|------|------|-----------|----------------|")
    for i, r in enumerate(rows, 1):
        print(u"| %d | %s | %s | %d | %s |" % (i, r["doc"], r["cls"], r["n"],
                                               r["susp"][:50].replace("|", "\\|") or u"—"))
    print(u"\n样本分布: " + u", ".join(u"%s=%d" % (k, cnt[k]) for k in sorted(cnt)))
    a = cnt.get(u"A 规则漏抽/存量漂移", 0)
    print(u"「规则漏抽」占样本 %.1f%%（工单门槛: ≥30%% 才要求修复后该类下降 ≥50%%）"
          % (100.0 * a / max(1, len(rows))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
