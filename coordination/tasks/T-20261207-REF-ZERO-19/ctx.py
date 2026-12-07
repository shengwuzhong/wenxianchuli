# -*- coding: utf-8 -*-
"""打印指定文档文献标题行前后上下文，供人工判定（只读）。"""
import io
import json
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
RE_HEAD_LOOSE = re.compile(
    r"(参考文献|引用文献|主要文献|参考資料|文献一覧|References|Bibliography|Literature\s+Cited)", re.I)


def blocks(doc):
    for base in (os.path.join(ROOT, "out", doc), os.path.join(ROOT, "zones", "zone_b", "out", doc)):
        udir = os.path.join(base, "unified")
        if os.path.isdir(udir):
            break
    out = []
    names = [n for n in os.listdir(udir) if re.match(r"page_\d+\.json$", n)]
    for name in sorted(names, key=lambda n: int(re.findall(r"\d+", n)[0])):
        with io.open(os.path.join(udir, name), encoding="utf-8") as f:
            d = json.load(f)
        for b in d.get("unified") or []:
            out.append((d["page"], b.get("uid"), b.get("type"), (b.get("main_text") or "").strip()))
    return out


def main(doc, back=2, fwd=25):
    rows = blocks(doc)
    idx = [i for i, r in enumerate(rows) if r[3] and len(r[3]) < 30 and RE_HEAD_LOOSE.search(r[3])]
    print("doc", doc, "blocks", len(rows), "heads", [(rows[i][0], rows[i][1], rows[i][3]) for i in idx])
    if not idx:
        print("--- last 12 blocks ---")
        for p, uid, typ, t in rows[-12:]:
            print("p%-2d %-8s %-14s %s" % (p, uid, typ, t.replace("\n", " ")[:160]))
        return
    i0 = idx[0]
    for i in range(max(0, i0 - back), min(len(rows), i0 + fwd)):
        p, uid, typ, t = rows[i]
        mark = ">>" if i == i0 else "  "
        print("%s p%-2d %-8s %-16s %s" % (mark, p, uid, typ, t.replace("\n", " ")[:170]))


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 2, int(sys.argv[3]) if len(sys.argv) > 3 else 25)
