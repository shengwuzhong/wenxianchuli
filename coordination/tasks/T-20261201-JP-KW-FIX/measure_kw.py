# -*- coding: utf-8 -*-
"""T-20261201-JP-KW-FIX 量具: keywords 非空率(同分母两区) + 新规则可补篇数(只读)。

用法:
  python measure_kw.py                # 现状落盘口径
  python measure_kw.py --rescan       # 用当前 issue.scan_keywords 重算(不写盘)
  python measure_kw.py --json out.json
"""
import argparse
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, ROOT)

from metapy import issue  # noqa: E402

ZONES = (("A", os.path.join(ROOT, "out")),
         ("B", os.path.join(ROOT, "zones", "zone_b", "out")))


def _docs(base):
    for d in sorted(os.listdir(base)):
        p = os.path.join(base, d, "metadata.json")
        if os.path.isfile(p):
            yield d, p


def _load_pages(dd):
    udir = os.path.join(dd, "unified")
    if not os.path.isdir(udir):
        return None, None
    pages = sorted(int(f[5:-5]) for f in os.listdir(udir)
                   if f.startswith("page_") and f.endswith(".json"))
    if not pages:
        return None, None
    pdata = {}
    for p in pages:
        try:
            pdata[p] = json.load(io.open(os.path.join(udir, "page_%d.json" % p),
                                        encoding="utf-8"))
        except (OSError, ValueError):
            return None, None
    return pages, pdata


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rescan", action="store_true", help="用当前规则重算(只读)")
    ap.add_argument("--json", default="")
    a = ap.parse_args()

    tot = cur_ja = cur_any = 0
    new_ja = new_any = 0
    would_fill = []
    no_pages = 0
    for zone, base in ZONES:
        if not os.path.isdir(base):
            continue
        for d, mp in _docs(base):
            tot += 1
            m = json.load(io.open(mp, encoding="utf-8-sig"))
            k_ja = bool(m.get("keywords"))
            k_en = bool(m.get("keywords_en"))
            if k_ja:
                cur_ja += 1
            if k_ja or k_en:
                cur_any += 1
            if not a.rescan:
                if k_ja or k_en:
                    new_ja += 1 if k_ja else 0
                    new_any += 1
                continue
            pages, pdata = _load_pages(os.path.join(base, d))
            if pages is None:
                no_pages += 1
                new_ja += 1 if k_ja else 0
                new_any += 1 if (k_ja or k_en) else 0
                continue
            ks, ksen, raw, rawen, loc, locen = issue.scan_keywords(pdata, pages)
            got_ja = bool(ks) or k_ja
            got_any = bool(ks) or bool(ksen) or k_ja or k_en
            if ks and not k_ja:
                would_fill.append((zone, d, len(ks), (loc or {}).get("page")))
            new_ja += 1 if got_ja else 0
            new_any += 1 if got_any else 0

    out = {"total": tot,
           "keywords_非空": cur_ja, "keywords_非空_率": round(100.0 * cur_ja / tot, 2),
           "ja或en非空": cur_any, "ja或en非空_率": round(100.0 * cur_any / tot, 2),
           "重算后keywords": new_ja, "重算后_rate": round(100.0 * new_ja / tot, 2),
           "重算后ja或en": new_any, "重算后ja或en_rate": round(100.0 * new_any / tot, 2),
           "重算可补篇数": len(would_fill), "缺unified": no_pages}
    print(json.dumps(out, ensure_ascii=False, indent=1))
    if would_fill:
        print("可补样本(前 10):")
        for r in would_fill[:10]:
            print("   %s %-46s kws=%d page=%s" % r)
    if a.json:
        io.open(a.json, "w", encoding="utf-8").write(
            json.dumps({"summary": out, "would_fill": would_fill},
                       ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
