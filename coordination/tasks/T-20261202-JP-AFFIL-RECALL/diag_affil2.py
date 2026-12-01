# -*- coding: utf-8 -*-
"""84 个机构 FN 分三类: OCR未读 / 原文有但规则未选中 / 部分。并给「命中行」形态。"""
import io, json, os, re, sys, unicodedata
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)


def fold(s):
    s = unicodedata.normalize("NFKC", str(s or "")).lower()
    return re.sub(u"[\\s\u3000.,，、;；:：・·\\-—―‐–_/\\\\()\\[\\]{}<>「」『』（）【】〈〉《》“”\"'’‘*＊#＃]", "", s)


def load(zone, doc):
    rel = "out" if zone == "A" else os.path.join("zones", "zone_b", "out")
    fp = os.path.join(ROOT, rel, doc, "metadata.json")
    return (json.load(io.open(fp, encoding="utf-8")), os.path.join(ROOT, rel, doc)) if os.path.isfile(fp) else (None, None)


def lines_of(dd):
    out = []
    udir = os.path.join(dd, "unified")
    for n in sorted(os.listdir(udir)):
        if not re.match(r"page_\d+\.json$", n):
            continue
        j = json.load(io.open(os.path.join(udir, n), encoding="utf-8"))
        blocks = [u for u in j["unified"] if (u.get("main_text") or "").strip()]
        blocks.sort(key=lambda u: (u["box"][1], u["box"][0]))
        for u in blocks:
            for ln in (u["main_text"] or "").split("\n"):
                if ln.strip():
                    out.append((int(n[5:-5]), u.get("type"), ln.strip()))
    return out


def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination/eval/eval16_gold.json"), encoding="utf-8"))
    rows = []
    for d in gold["docs"]:
        if (d.get("presence") or {}).get("机构") != "present":
            continue
        m, dd = load(d["zone"], d["doc"])
        if m is None:
            continue
        pred = m.get("affiliations") or []
        if isinstance(pred, dict):
            pred = pred.get("value")
        if pred:
            continue
        gv = [g for g in (d.get("affiliations") or []) if g]
        ls = lines_of(dd)
        corp = fold("".join(x[2] for x in ls))
        hit = []
        for g in gv:
            # 取 gold 值的前 12 字做探针(去掉地址尾巴影响)
            probe = fold(g)[:12]
            ok = probe in corp if probe else False
            line = next((x for x in ls if probe and probe in fold(x[2])), None)
            hit.append({"gold": g[:60], "present": ok, "line": (line[1], line[2][:110]) if line else None})
        n_ok = sum(1 for h in hit if h["present"])
        cls = "rule_miss" if n_ok == len(gv) else ("ocr_miss" if n_ok == 0 else "partial")
        rows.append({"zone": d["zone"], "doc": d["doc"], "class": cls, "hits": hit})
    from collections import Counter
    print(Counter(r["class"] for r in rows))
    for c in ("rule_miss", "partial", "ocr_miss"):
        print("\n===", c)
        for r in [x for x in rows if x["class"] == c][:6]:
            print("%s %s" % (r["zone"], r["doc"]))
            for h in r["hits"]:
                print("   %s | %s | %s" % ("OK " if h["present"] else "MISS", h["gold"][:40], h["line"]))
    json.dump(rows, io.open(os.path.join(ROOT, "coordination/tasks/T-20261202-JP-AFFIL-RECALL/affil_class.json"),
                            "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
