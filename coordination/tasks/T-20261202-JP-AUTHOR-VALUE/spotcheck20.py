# -*- coding: utf-8 -*-
"""20 篇人工抽检: 每篇给「原名单 / 现名单 / 被删条目在首页原文里的出处行」。"""
import io
import json
import os
import sys

ROOT = r"D:\处理工具\2\multidoc-ocr-compare-main"
sys.path.insert(0, ROOT)
from metapy.common import _fold   # noqa: E402

rows = json.load(io.open(os.path.join(ROOT, "coordination", "backups",
                                      "T-20261202-JP-AUTHOR-VALUE", "MANIFEST.json"), encoding="utf-8"))
ZONES = {"A": os.path.join(ROOT, "out"), "B": os.path.join(ROOT, "zones", "zone_b", "out")}
docs = [x for x in rows["files"]]
step = max(1, len(docs) // 20)
pick = docs[::step][:20]
out = []
for x in pick:
    zone, doc = x["zone"], x["doc"]
    cur = json.load(io.open(os.path.join(ZONES[zone], doc, "metadata.json"), encoding="utf-8"))
    now = [a.get("name") for a in (cur.get("authors") or [])]
    # 备份里是回刷前
    bp = os.path.join(ROOT, "coordination", "backups", "T-20261202-JP-AUTHOR-VALUE", zone, doc, "metadata.json")
    old = json.load(io.open(bp, encoding="utf-8"))
    before = [a.get("name") for a in (old.get("authors") or [])]
    gone = [n for n in before if n not in now]
    p0 = os.path.join(ZONES[zone], doc, "unified", "page_0.json")
    lines = []
    if os.path.isfile(p0):
        j = json.load(io.open(p0, encoding="utf-8"))
        for u in j.get("unified") or []:
            for ln in (u.get("main_text") or "").split("\n"):
                lines.append(ln.strip())
    ev = []
    for g in gone:
        fg = _fold(g)
        hit = [ln for ln in lines if fg and fg in _fold(ln)]
        ev.append((g, hit[0][:90] if hit else "(首页无同串行)"))
    out.append(dict(zone=zone, doc=doc, before=before, after=now, evidence=ev))

md = ["# 作者回刷 20 篇人工抽检（T-20261202-JP-AUTHOR-VALUE）", ""]
for i, r in enumerate(out, 1):
    md.append("## %d. %s `%s`" % (i, r["doc"], r["zone"]))
    md.append("- 回刷前：%s" % " / ".join(x or "" for x in r["before"]))
    md.append("- 回刷后：%s" % " / ".join(x or "" for x in r["after"]))
    for g, e in r["evidence"]:
        md.append("  - 删除 `%s` ← 原文：`%s`" % (g, e))
    md.append("")
p = os.path.join(ROOT, "coordination", "tasks", "T-20261202-JP-AUTHOR-VALUE", "spotcheck20.md")
io.open(p, "w", encoding="utf-8", newline="\n").write("\n".join(md))
print("→", p, len(out), "篇")
