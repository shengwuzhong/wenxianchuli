# -*- coding: utf-8 -*-
"""T-20261202-JP-CITE-UNLINKED 抽检：20 篇未链接标记的上下文，供人工判误报率。

输出每篇的标记 + 所在句（截 120 字），以及「该编号是否 <= gold 最大编号」（弱信号，
只用于排序，不作判定）。
"""
import io
import json
import os
import random
import re

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))


def L(p):
    with io.open(p, encoding="utf-8-sig") as f:
        return json.load(f)


def main():
    g = L(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"))
    G = {d["doc"]: d for d in g["docs"]}
    rows = []
    for d in g["docs"]:
        if (d.get("presence") or {}).get("引文句") != "present":
            continue
        z, doc = d["zone"], d["doc"]
        base = os.path.join(ROOT, "out" if z == "A" else os.path.join("zones", "zone_b", "out"))
        mp = os.path.join(base, doc, "metadata.json")
        if not os.path.isfile(mp):
            continue
        m = L(mp)
        unl = m.get("citation_markers_unlinked") or []
        if not unl:
            continue
        texts = {}
        udir = os.path.join(base, doc, "unified")
        for f in sorted(os.listdir(udir)):
            if re.match(r"page_\d+\.json$", f):
                j = L(os.path.join(udir, f))
                for u in j.get("unified") or []:
                    texts[u.get("uid")] = u.get("main_text") or ""
        items = []
        for x in unl:
            t = texts.get(x.get("uid")) or ""
            raw = x.get("raw") or ""
            i = t.find(raw)
            ctx = t[max(0, i - 60):i + 60].replace("\n", " ") if i >= 0 else ""
            items.append({"raw": raw, "kind": x.get("kind"), "ctx": ctx})
        rows.append({"doc": doc, "zone": z, "n": len(unl),
                     "gold": [str(y) for y in (d.get("citation_spans") or [])],
                     "items": items})
    random.seed(20261202)
    random.shuffle(rows)
    pick = rows[:20]
    out = os.path.join(os.path.dirname(__file__), "spotcheck20.json")
    json.dump(pick, io.open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    for r in pick:
        print("== %s (%d 条) gold=%s" % (r["doc"], r["n"], r["gold"][:4]))
        for it in r["items"][:5]:
            print("   [%s] %s | %s" % (it["kind"], it["raw"], it["ctx"][:100]))
    print("written", out)


if __name__ == "__main__":
    main()
