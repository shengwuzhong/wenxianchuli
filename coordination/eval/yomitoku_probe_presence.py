# -*- coding: utf-8 -*-
"""对比两种 OCR 文本对金标四字段的"存在度"。

存在度 = 金标字符串切成 16 字(机构 8 字)滑窗后, 能在给定文本里精确命中的窗比例。
它衡量"字有没有被认出来", 与"规则有没有选中"是两件事。

用法:
  py probe_presence.py <source_dir>     # source_dir 下 <imgstem>.json 或 .txt
"""
import io
import json
import os
import re
import sys
import unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# YomiToku 中间产物目录原本写死为仓库的兄弟目录; 保留同名默认, 可用 KCI_YOMITOKU_WORK 覆盖
WORK = os.environ.get("KCI_YOMITOKU_WORK") or os.path.join(os.path.dirname(ROOT), "yomitoku_work")
PUNCT = re.compile(r"[\s\u3000.,;:!?，。；：！？、·・\-—―‐–_/\\()\[\]{}<>「」『』（）【】〈〉《》“”\"'’‘*＊]+")
ACCENT = re.compile(r"[\u0300-\u036f]")


def fold(s):
    s = unicodedata.normalize("NFKC", str(s or "")).lower()
    s = unicodedata.normalize("NFD", s)
    s = ACCENT.sub("", s)
    return PUNCT.sub("", s)


def presence(gold, corpus, win=16):
    g = fold(gold)
    if not g:
        return 1.0
    if len(g) < win:
        return 1.0 if g in corpus else 0.0
    ws = [g[i:i + win] for i in range(0, len(g) - win + 1)]
    return sum(1 for w in ws if w in corpus) / len(ws)


def field_presence(items, corpus, win):
    if not items:
        return None
    vals = []
    for it in items:
        if isinstance(it, str):
            vals.append(presence(it, corpus, win))
    return sum(vals) / len(vals) if vals else None


def unified_text(doc):
    d = os.path.join(ROOT, "out", doc, "unified")
    if not os.path.isdir(d):
        return ""
    out = []
    for f in sorted(os.listdir(d)):
        if re.match(r"page_\d+\.json$", f):
            j = json.load(io.open(os.path.join(d, f), encoding="utf-8"))
            blocks = j.get("unified") or j.get("blocks") or []
            txt = " ".join((b.get("main_text") or b.get("text") or "")
                           for b in blocks if isinstance(b, dict))
            out.append(txt)
    return "\n".join(out)


def yomitoku_text(doc):
    import glob
    pats = [os.path.join(WORK, "out", "imgs_named_%s_p1.json" % doc),
            os.path.join(WORK, "out", doc + ".json")]
    fp = next((p for p in pats if os.path.exists(p)), None)
    if fp is None:
        hits = glob.glob(os.path.join(WORK, "out", "*%s*_p1.json" % doc))
        fp = hits[0] if hits else None
    if fp is None:
        return None
    j = json.load(io.open(fp, encoding="utf-8"))
    buf = []
    if isinstance(j, dict):
        for p in sorted(j.get("paragraphs") or [], key=lambda x: x.get("order", 0)):
            if p.get("contents"):
                buf.append(p["contents"])
        if not buf:
            for w in j.get("words") or []:
                if w.get("content"):
                    buf.append(w["content"])
    return "\n".join(buf)


def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination/eval/ja_blind30_gold.json"),
                             encoding="utf-8"))
    rows = []
    for d in gold["docs"]:
        if d.get("skip_all"):
            continue
        doc = d["doc"]
        ut = fold(unified_text(doc))
        yt = yomitoku_text(doc)
        ytf = fold(yt) if yt else ""
        row = {"doc": doc}
        for key, win in (("title", 16), ("journal", 8), ("authors", 8), ("affiliations", 8)):
            g = d.get(key)
            items = g if isinstance(g, list) else ([g] if g else [])
            if key in (d.get("skip") or []):
                row[key] = {"unified": None, "yomitoku": None}
                continue
            row[key] = {
                "unified": field_presence(items, ut, win),
                "yomitoku": field_presence(items, ytf, win) if yt is not None else None,
            }
        rows.append(row)

    # 汇总
    print("%-46s %-22s %-22s" % ("doc", "unified T/J/A/F", "yomitoku T/J/A/F"))
    sums = {k: {"u": [], "y": []} for k in ("title", "journal", "authors", "affiliations")}
    for r in rows:
        cells_u, cells_y = [], []
        for k in ("title", "journal", "authors", "affiliations"):
            v = r[k]
            for src, cell in (("u", cells_u), ("y", cells_y)):
                x = v["unified" if src == "u" else "yomitoku"]
                if x is None:
                    cell.append("  - ")
                else:
                    cell.append("%.2f" % x)
                    sums[k][src].append(x)
        print("%-46s %s  %s" % (r["doc"], " ".join(cells_u), " ".join(cells_y)))

    print()
    for k in ("title", "journal", "authors", "affiliations"):
        u = sums[k]["u"]
        y = sums[k]["y"]
        mu = sum(u) / len(u) if u else float("nan")
        my = sum(y) / len(y) if y else float("nan")
        print("%-13s unified=%.3f (n=%d)   yomitoku=%.3f (n=%d)" % (k, mu, len(u), my, len(y)))

    out = os.path.join(WORK, "presence.json")
    io.open(out, "w", encoding="utf-8").write(json.dumps(rows, ensure_ascii=False, indent=1))
    print("written", out)


if __name__ == "__main__":
    sys.exit(main())
