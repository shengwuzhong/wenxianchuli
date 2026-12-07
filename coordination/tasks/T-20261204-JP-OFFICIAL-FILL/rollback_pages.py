# -*- coding: utf-8 -*-
"""回滚 P1 的 pages 字段（作者/机构保留）。

原因（2026-12-04 实测）：J-STAGE 的 citation_firstpage 对一部分文献返回的是**文章 ID**
而不是页码 —— `Toc1` / `Cover3` / `L1_1` / `OS-4` / `611_157` / `3G4GS2i02`。
268 篇写过 pages 的篇里 91 篇属此类（fill 33/105，replace 58/163）。

做法：从 coordination/backups/T-20261204-JP-OFFICIAL-FILL 取回原 pages，写回当前 metadata；
其余字段一律不动（当前 metadata 里的 authors/affiliations 回填与 normalize 派生都保留）。

    python rollback_pages.py            # dry-run：列出会回滚的篇
    python rollback_pages.py --apply    # 执行
"""
import argparse
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
BK = os.path.join(ROOT, "coordination", "backups", "T-20261204-JP-OFFICIAL-FILL")
PLAN = os.path.join(HERE, "p1_plan.json")
ZONES = {"A": os.path.join(ROOT, "out"), "B": os.path.join(ROOT, "zones", "zone_b", "out")}


def newline_of(fp):
    with open(fp, "rb") as f:
        return "\r\n" if b"\r\n" in f.read(4096) else "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    plan = json.load(io.open(PLAN, encoding="utf-8"))
    targets = []
    for r in plan["rows"]:
        if any(a.get("field") == "pages" for a in (r.get("applied") or [])):
            targets.append((r["zone"], r["doc"]))
    print("需要回滚 pages 的篇: %d" % len(targets))
    done = skipped = 0
    for zone, doc in targets:
        base = ZONES[zone]
        bk = os.path.join(BK, zone, doc, "metadata.json")
        cur = os.path.join(base, doc, "metadata.json")
        if not (os.path.isfile(bk) and os.path.isfile(cur)):
            skipped += 1
            continue
        b = json.load(io.open(bk, encoding="utf-8-sig"))
        a = json.load(io.open(cur, encoding="utf-8-sig"))
        old = b.get("pages")
        if a.get("pages") == old:
            skipped += 1
            continue
        a["pages"] = old
        if args.apply:
            nl = newline_of(cur)
            s = json.dumps(a, ensure_ascii=False, indent=1)
            if nl == "\r\n":
                s = s.replace("\n", "\r\n")
            tmp = cur + ".tmp"
            with io.open(tmp, "w", encoding="utf-8", newline="") as f:
                f.write(s)
            os.replace(tmp, cur)
            try:
                from metapy.normalize_meta import normalize_doc
                normalize_doc(doc, base)
            except Exception:
                pass
            try:
                import qc
                qc.clear_cache(doc)
            except Exception:
                pass
        done += 1
        if done <= 5:
            print("  %s -> %s" % (doc, (old or {}).get("value") if isinstance(old, dict) else old))
    print("%s: 回滚 %d 篇，跳过 %d 篇" % ("apply" if args.apply else "dry-run", done, skipped))
    return 0


if __name__ == "__main__":
    sys.exit(main())
