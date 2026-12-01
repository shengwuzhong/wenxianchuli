# -*- coding: utf-8 -*-
"""生成"盲评视图": 只含 OCR 文本 + 块 uid + 页图路径, **不含 metadata.json**。

工单 §2 的关键约束: 标注时不能看到预测值, 否则锚定。这里做两件事:
  ① 视图文件里物理不出现 metadata 的任何字段(不是"渲染时隐藏", 是压根不读);
  ② 文本按页内块序拼, 每块前置 `[p<页>:<uid>]` 标号, 标注员写 evidence 时照抄。

读者/标注员输入只有:
    <doc>/pages/page_N.jpg   —— 页图(目视核对用)
    <doc>/unified/page_N.json —— OCR 文本(经本脚本裁成纯文本视图)

用法:
    python blind_view.py --doc 00005_jjsrt_46_4_46_400 --zone A
    python blind_view.py --sample     # 按 sample.csv 批量生成到 blind/
"""
from __future__ import print_function

import argparse
import csv
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
CSV = os.path.join(HERE, "sample.csv")
BLIND = os.path.join(HERE, "blind")
ZPATH = {"A": "out", "B": os.path.join("zones", "zone_b", "out")}

# 只保留这几类块参与正文阅读; 页眉页脚单独标出, 便于判"标题"时排除 running head
HEADERISH = ("Page-header", "Page-footer", "Page-number", "Footnote")


def build(zone, doc):
    base = os.path.join(WT, ZPATH[zone], doc)
    ud = os.path.join(base, "unified")
    if not os.path.isdir(ud):
        return None
    pages = []
    for fn in os.listdir(ud):
        if fn.startswith("page_") and fn.endswith(".json"):
            try:
                pages.append(int(fn[5:-5]))
            except ValueError:
                pass
    pages.sort()

    blocks, lines = [], []
    for pno in pages:
        with io.open(os.path.join(ud, "page_%d.json" % pno), encoding="utf-8-sig") as f:
            d = json.load(f)
        blocks.append({"page": pno, "kind": "page_break",
                       "uid": None, "type": None, "text": ""})
        lines.append(u"\n───── p%d ─────\n" % pno)
        for b in (d.get("unified") or []):
            t = b.get("main_text")
            if not t:
                rs = b.get("readings") or []
                t = (rs[0].get("text") if rs else "") or ""
            t = (t or "").strip()
            if not t:
                continue
            uid = b.get("uid")
            typ = b.get("type") or ""
            blocks.append({"page": pno, "kind": "block", "uid": uid,
                           "type": typ, "text": t})
            lines.append(u"[p%d:%s] %s%s\n" % (
                pno, uid, u"{%s} " % typ if typ in HEADERISH else u"", t))

    imgs = []
    pd = os.path.join(base, "pages")
    if os.path.isdir(pd):
        imgs = [os.path.join(pd, fn) for fn in sorted(os.listdir(pd))
                if fn.lower().endswith((".jpg", ".png", ".jpeg"))]

    return {"doc": doc, "zone": zone, "n_pages": len(pages),
            "page_images": imgs, "blocks": blocks,
            "text": u"".join(lines)}


def dump(zone, doc, outdir=BLIND):
    v = build(zone, doc)
    if v is None:
        return None
    od = os.path.join(outdir, zone)
    if not os.path.isdir(od):
        os.makedirs(od)
    p = os.path.join(od, doc + ".json")
    with io.open(p, "w", encoding="utf-8", newline="\n") as f:
        json.dump(v, f, ensure_ascii=False, indent=1)
    return p


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--doc")
    ap.add_argument("--zone", default="A")
    ap.add_argument("--sample", action="store_true")
    a = ap.parse_args(argv)

    if a.doc:
        p = dump(a.zone, a.doc)
        print(p or "未生成(缺 unified/)")
        return 0 if p else 1

    rows = list(csv.DictReader(io.open(CSV, encoding="utf-8")))
    ok = miss = 0
    for r in rows:
        p = dump(r["zone"], r["doc"])
        if p:
            ok += 1
        else:
            miss += 1
            print("缺 unified/:", r["zone"], r["doc"])
    print("盲视图 %d 篇 -> %s (缺 %d)" % (ok, BLIND, miss))
    return 0


if __name__ == "__main__":
    sys.exit(main())
