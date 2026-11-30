# -*- coding: utf-8 -*-
"""区域可达性: 只用"落在期望版面区域内的文本", 金标字段能被还原多少。

它衡量"分区是否把正确的字圈进来了", 与规则是否选中无关:
  title        : 页面上部 y < 0.35
  authors      : 0.05 <= y <= 0.50
  journal      : y < 0.12 或 y > 0.88 (页眉/页脚带)
  affiliations : y > 0.55 (脚注区)

两个来源: out/<doc>/unified/page_0.json 的块; YomiToku 的 paragraphs。
区域文本按 y,x 拼接后, 用 8 字滑窗命中率衡量。
"""
import glob
import io
import json
import os
import re
import sys

# 2026-11-30: 原为 `from probe_presence import ...`, 而仓库里没有 probe_presence.py
# (实际文件名是 yomitoku_probe_presence.py) —— 该脚本一直无法运行。
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from yomitoku_probe_presence import fold, presence  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# YomiToku 中间产物目录原本写死为仓库的兄弟目录; 保留同名默认, 可用 KCI_YOMITOKU_WORK 覆盖
WORK = os.environ.get("KCI_YOMITOKU_WORK") or os.path.join(os.path.dirname(ROOT), "yomitoku_work")
ZONES = {
    "title": lambda y: y < 0.35,
    "authors": lambda y: 0.05 <= y <= 0.50,
    "journal": lambda y: y < 0.12 or y > 0.88,
    "affiliations": lambda y: y > 0.55,
}


def unified_blocks(doc):
    fp = os.path.join(ROOT, "out", doc, "unified", "page_0.json")
    if not os.path.exists(fp):
        return [], 1.0
    j = json.load(io.open(fp, encoding="utf-8"))
    h = float(j.get("h") or 1.0)
    out = []
    for b in j.get("unified") or []:
        box = b.get("box") or [0, 0, 0, 0]
        cy = ((box[1] + box[3]) / 2.0) / h if h else 0
        out.append((cy, box[0], b.get("main_text") or b.get("text") or "", b.get("type")))
    return out, h


def yomitoku_blocks(doc):
    hits = glob.glob(os.path.join(WORK, "out", "*%s*_p1.json" % doc))
    if not hits:
        return []
    j = json.load(io.open(hits[0], encoding="utf-8"))
    paras = j.get("paragraphs") or []
    if not paras and j.get("words"):
        paras = [{"box": [min(p[0] for p in w["points"]), min(p[1] for p in w["points"]),
                          max(p[0] for p in w["points"]), max(p[1] for p in w["points"])],
                  "contents": w.get("content", ""), "order": i}
                 for i, w in enumerate(j["words"])]
    h = max((p["box"][3] for p in paras if p.get("box")), default=1) or 1
    # 用整页高度更稳: 取图片高度
    img = os.path.join(WORK, "imgs_named", doc + ".png")
    if os.path.exists(img):
        from PIL import Image
        h = Image.open(img).size[1]
    out = []
    for p in paras:
        box = p.get("box") or [0, 0, 0, 0]
        cy = ((box[1] + box[3]) / 2.0) / h
        out.append((cy, box[0], p.get("contents") or ""))
    return out


def zone_text(blocks, pred):
    sel = [(y, x, t) for (y, x, t, *_) in blocks if t and pred(y)]
    sel.sort(key=lambda r: (round(r[0], 3), r[1]))
    return fold(" ".join(t for _, _, t in sel))


def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination/eval/ja_blind30_gold.json"),
                             encoding="utf-8"))
    sums = {k: {"u": [], "y": []} for k in ZONES}
    rows = []
    for d in gold["docs"]:
        if d.get("skip_all"):
            continue
        doc = d["doc"]
        skip = set(d.get("skip") or [])
        ub, _ = unified_blocks(doc)
        yb = yomitoku_blocks(doc)
        row = {"doc": doc}
        for field, pred in ZONES.items():
            if field in skip:
                row[field] = None
                continue
            g = d.get(field)
            items = g if isinstance(g, list) else ([g] if g else [])
            win = 16 if field == "title" else 8
            zu = zone_text(ub, pred)
            zy = zone_text(yb, pred)
            pu = sum(presence(x, zu, win) for x in items) / len(items) if items else None
            py = sum(presence(x, zy, win) for x in items) / len(items) if items else None
            row[field] = {"unified": pu, "yomitoku": py}
            sums[field]["u"].append(pu)
            sums[field]["y"].append(py)
        rows.append(row)

    for field in ZONES:
        u, y = sums[field]["u"], sums[field]["y"]
        mu = sum(u) / len(u) if u else float("nan")
        my = sum(y) / len(y) if y else float("nan")
        print("%-13s unified=%.3f (n=%d)   yomitoku=%.3f (n=%d)" % (field, mu, len(u), my, len(y)))

    os.makedirs(WORK, exist_ok=True)
    with io.open(os.path.join(WORK, "zone.json"), "w", encoding="utf-8") as f:
        f.write(json.dumps(rows, ensure_ascii=False, indent=1))
    print("written zone.json")


if __name__ == "__main__":
    main()
