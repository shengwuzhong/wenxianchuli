# -*- coding: utf-8 -*-
"""干跑审计: 列出本次会新增的关键词, 并逐条核「词条是否真在原文里」(折叠包含)。"""
import io, json, os, re, sys, unicodedata
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)
from metapy import issue


def fold(s):
    s = unicodedata.normalize("NFKC", str(s or "")).lower()
    return re.sub(u"[\\s\u3000.,，、;；:：・·\\-—_()（）\\[\\]【】「」/]", "", s)


def pages_of(dd):
    udir = os.path.join(dd, "unified")
    pages = sorted(int(f[5:-5]) for f in os.listdir(udir)
                   if f.startswith("page_") and f.endswith(".json"))
    pdata = {p: json.load(io.open(os.path.join(udir, "page_%d.json" % p), encoding="utf-8")) for p in pages}
    return pages, pdata


def main():
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    rows = []
    for zone, base in (("A", os.path.join(ROOT, "out")), ("B", os.path.join(ROOT, "zones", "zone_b", "out"))):
        for doc in sorted(os.listdir(base)):
            mp = os.path.join(base, doc, "metadata.json")
            if not os.path.isfile(mp):
                continue
            meta = json.load(io.open(mp, encoding="utf-8"))
            cur = list(meta.get("keywords") or [])
            if meta.get("keywords_source") == "auto":
                cur = []
            if cur:
                continue
            pages, pdata = pages_of(os.path.join(base, doc))
            if not pages:
                continue
            kws, kws_en = issue.scan_keywords(pdata, pages)[:2]
            if not kws:
                continue
            corp = fold("".join((u.get("main_text") or "") for p in pages for u in pdata[p]["unified"]))
            miss = [x for x in kws if fold(x) not in corp]
            rows.append({"zone": zone, "doc": doc, "n": len(kws), "en": bool(kws_en),
                         "items": kws, "miss": miss})
    print("待补 %d 篇; 词条不能原文回找的 %d 篇" % (len(rows), sum(1 for r in rows if r["miss"])))
    for r in rows[:limit] if limit else rows:
        print("%-4s %-46s en=%d n=%d miss=%s" % (r["zone"], r["doc"][:46], r["en"], r["n"], r["miss"][:2]))
        print("      %s" % json.dumps(r["items"], ensure_ascii=False)[:160])
    json.dump(rows, io.open(os.path.join(ROOT, "coordination/tasks/T-20261202-JP-KW-RECALL/new_kw_audit.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
