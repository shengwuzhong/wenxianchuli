# -*- coding: utf-8 -*-
"""KW FN 诊断: 列出 gold keywords present 但 pred 空的篇, 并在 unified 里找关键词行形态。"""
import io, json, os, re, sys, unicodedata
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)

def fold(s):
    s = unicodedata.normalize("NFKC", str(s or "")).lower()
    return re.sub(u"[\\s\u3000]", "", s)

def load_pred(zone, doc):
    rel = "out" if zone == "A" else os.path.join("zones", "zone_b", "out")
    fp = os.path.join(ROOT, rel, doc, "metadata.json")
    if not os.path.isfile(fp):
        return None, None
    return json.load(io.open(fp, encoding="utf-8")), os.path.join(ROOT, rel, doc)

def unified_lines(dd):
    udir = os.path.join(dd, "unified")
    out = []
    if not os.path.isdir(udir):
        return out
    for n in sorted(os.listdir(udir), key=lambda x: int(re.match(r"page_(\d+)", x).group(1)) if re.match(r"page_(\d+)", x) else 0):
        if not (n.startswith("page_") and n.endswith(".json")):
            continue
        j = json.load(io.open(os.path.join(udir, n), encoding="utf-8"))
        pno = int(re.match(r"page_(\d+)", n).group(1))
        blocks = [u for u in j["unified"] if (u.get("main_text") or "").strip()]
        blocks.sort(key=lambda u: (u["box"][1], u["box"][0]))
        for u in blocks:
            for ln in (u["main_text"] or "").split("\n"):
                if ln.strip():
                    out.append((pno, u.get("type"), ln.strip()))
    return out

def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination/eval/eval16_gold.json"), encoding="utf-8"))
    rows = []
    for d in gold["docs"]:
        pres = d.get("presence") or {}
        if pres.get("关键词") != "present":
            continue
        m, dd = load_pred(d["zone"], d["doc"])
        if m is None:
            continue
        kw = m.get("keywords")
        if isinstance(kw, dict):
            kw = kw.get("value")
        if kw:
            continue
        gv = d.get("keywords") or []
        lines = unified_lines(dd)
        # 找 gold 首个词条在 unified 里的位置
        probe = fold((gv[0] if gv else "").split(u"，")[0].split(u"、")[0])[:12]
        ctx = []
        hit = -1
        for i, (pno, ty, ln) in enumerate(lines):
            if probe and probe in fold(ln):
                hit = i
                break
        if hit >= 0:
            lo, hi = max(0, hit-3), min(len(lines), hit+4)
            ctx = lines[lo:hi]
        rows.append(dict(doc=d["doc"], zone=d["zone"], gold=gv, hit=hit,
                         probe=probe, ctx=[(p, t, l) for p, t, l in ctx]))
    json.dump(rows, io.open(os.path.join(ROOT, "coordination/tasks/T-20261202-JP-KW-RECALL/fn_kw.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("FN total:", len(rows), "with_ctx:", sum(1 for r in rows if r["hit"] >= 0))
    from collections import Counter
    c = Counter()
    for r in rows:
        if r["hit"] < 0:
            c["probe_miss"] += 1
            continue
        l = r["ctx"][3][2] if len(r["ctx"]) > 3 else ""
        t = re.sub(u"[0-9A-Za-z\\u3040-\\u30ff\\u4e00-\\u9fff가-힣]", "X", l)
        c[t[:40]] += 1
    for k, v in c.most_common(30):
        print(v, repr(k))

if __name__ == "__main__":
    main()
