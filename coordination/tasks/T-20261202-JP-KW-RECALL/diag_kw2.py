# -*- coding: utf-8 -*-
"""KW FN 诊断 v2: 对每篇 FN, 找疑似关键词行, 用 _kw_parse 试探, 记录失败原因。"""
import io, json, os, re, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)
from metapy.issue import _kw_parse, KW_EXT, scan_keywords, collect_source

LOOSE = re.compile(u"キー\\s*ワード|キーワーズ|キイ\\s*ワード|鍵\\s*語|Key\\s*words?|Keywords?|索引用語|索引語|키\\s*워드|중심\\s*어|핵심\\s*어|주요\\s*어|주제\\s*어", re.I)

def load_pred(zone, doc):
    rel = "out" if zone == "A" else os.path.join("zones", "zone_b", "out")
    fp = os.path.join(ROOT, rel, doc, "metadata.json")
    return (json.load(io.open(fp, encoding="utf-8")), os.path.join(ROOT, rel, doc)) if os.path.isfile(fp) else (None, None)

def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination/eval/eval16_gold.json"), encoding="utf-8"))
    out = []
    for d in gold["docs"]:
        if (d.get("presence") or {}).get("关键词") != "present":
            continue
        m, dd = load_pred(d["zone"], d["doc"])
        if m is None:
            continue
        kw = m.get("keywords")
        if isinstance(kw, dict):
            kw = kw.get("value")
        if kw:
            continue
        pages, pdata, source, pv = collect_source(dd, m)
        cands = []
        for p in pages:
            j = pdata[p]
            blocks = [u for u in j["unified"] if (u.get("main_text") or "").strip()]
            blocks.sort(key=lambda u: (u["box"][1], u["box"][0]))
            plines, puids = [], []
            for u in blocks:
                for ln in (u["main_text"] or "").split("\n"):
                    if ln.strip():
                        plines.append(ln.strip()); puids.append(u.get("uid"))
            for i, ln in enumerate(plines):
                if not LOOSE.search(ln):
                    continue
                if KW_EXT.match(ln):
                    got = _kw_parse(ln, plines, i)
                    st = "parse_none" if got is None else ("items_empty" if not got[1] else "OK")
                    cands.append(dict(page=p+1, line=ln[:120], strict=st,
                                      nxt=[plines[k][:80] for k in range(i+1, min(len(plines), i+3))]))
                else:
                    cands.append(dict(page=p+1, line=ln[:120], strict="head_reject",
                                      nxt=[plines[k][:80] for k in range(i+1, min(len(plines), i+3))]))
        got2 = scan_keywords(pdata, pages)
        out.append(dict(doc=d["doc"], zone=d["zone"], gold=d.get("keywords"), scan=got2[0], cands=cands))
    json.dump(out, io.open(os.path.join(ROOT, "coordination/tasks/T-20261202-JP-KW-RECALL/fn_kw2.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    from collections import Counter
    c = Counter()
    for r in out:
        if not r["cands"]:
            c["no_candidate_line"] += 1
        for x in r["cands"]:
            c[x["strict"]] += 1
    print("FN:", len(out))
    for k, v in c.most_common():
        print(v, k)
    print("\n--- no candidate samples ---")
    n = 0
    for r in out:
        if not r["cands"]:
            print(r["doc"], r["gold"]); n += 1
            if n >= 15: break
    print("\n--- head_reject samples ---")
    n = 0
    for r in out:
        for x in r["cands"]:
            if x["strict"] == "head_reject":
                print(r["doc"], "|", repr(x["line"]), "| next:", x["nxt"]); n += 1
                break
        if n >= 20: break
    print("\n--- items_empty samples ---")
    n = 0
    for r in out:
        for x in r["cands"]:
            if x["strict"] == "items_empty":
                print(r["doc"], "|", repr(x["line"]), "| next:", x["nxt"]); n += 1
                break
        if n >= 20: break

if __name__ == "__main__":
    main()
