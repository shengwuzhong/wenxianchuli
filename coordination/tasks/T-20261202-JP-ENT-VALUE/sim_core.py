# -*- coding: utf-8 -*-
"""模拟 4：基金值 = 「资助声明核心短语」（整句去掉叙述性引导 + 致谢动词尾巴）。

用于测上限：gold 里既有整句（本研究の一部は…の助成を受けた。）也有核心短语
（JSPS 科研費 JP20K04351），本脚本试核心短语口径能对多少篇。
"""
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)

from metapy import entity as E  # noqa: E402
from coordination.eval.eval_16class import fold  # noqa: E402

_JA_LEAD = (u"(?:本研究|本論文|本稿|本報|本調査|本プロジェクト|本研究課題)"
            u"(?:の一部)?(?:は|が|も)?[、，,]?\\s*")
_EN_LEAD = (u"(?:This (?:work|study|research|paper)|The present (?:study|work|research))"
            u"(?:\\s+(?:was|were|is|are|has been|have been))?"
            u"(?:\\s+(?:partially|partly|in part))?"
            u"(?:\\s+(?:supported|funded|carried out|conducted|made possible))?"
            u"(?:\\s+(?:in part))?"
            u"(?:\\s+(?:by|under|with|from|through|as part of|a|an))?"
            u"\\s*")
LEAD = re.compile(u"^(?:なお|また|さらに)?[、，,]?\\s*(?:" + _JA_LEAD + u"|"
                  + _EN_LEAD + u")?", re.I)

TRAIL = re.compile(
    u"(?:[、，,]?\\s*(?:の|による)?\\s*(?:助成|支援|補助|交付|研究費|grant|support)"
    u"[^。]{0,30}?(?:受けた|受けて|受け|うけた|受けてなされた|なされた|行われた|実施した|"
    u"による|である|ものです|もの|した|うけている)"
    u"|\\s+(?:was|were)\\s+(?:supported|funded)\\s+by\\s*$"
    u"|\\s+from\\s*$)"
    u"[。．.\\s]*$", re.I)


def core(sent):
    s = sent.strip()
    s = LEAD.sub("", s)
    prev = None
    while prev != s:
        prev = s
        s = TRAIL.sub("", s).strip()
    s = re.sub(u"^[、，,\\s]+|[、，,\\s。．.]+$", "", s)
    return s or sent.strip()


def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"),
                             encoding="utf-8"))
    rowsk = []
    for d in gold.get("docs") or []:
        if (d.get("presence") or {}).get("基金") != "present":
            continue
        zone, doc = d.get("zone"), d.get("doc")
        base = os.path.join(ROOT, "out" if zone == "A" else os.path.join("zones", "zone_b", "out"))
        mp = os.path.join(base, doc, "metadata.json")
        if not os.path.isfile(mp):
            continue
        m = json.load(io.open(mp, encoding="utf-8"))
        recs = m.get("funding") or []
        if not recs:
            continue
        bidx = {b["uid"]: b["text"] for b in E.load_body_blocks(doc, base, include_ref=True)}
        vals = []
        for r in recs:
            s = None
            for loc in r.get("locations") or []:
                for seg in loc.get("segments") or []:
                    t = bidx.get(seg.get("uid"))
                    sl = seg.get("slice") or ""
                    if not t or not sl:
                        continue
                    i = t.find(sl)
                    if i < 0:
                        continue
                    starts = [0] + [mm.end() for mm in re.finditer(u"[。．！？!?\\n]", t)]
                    st = max([x for x in starts if x <= i] or [0])
                    ends = [mm.start() for mm in re.finditer(u"[。．！？!?\\n]", t[i:])]
                    en = i + ends[0] + 1 if ends else len(t)
                    s = t[st:en].strip()
                    break
                if s:
                    break
            vals.append(core(s) if s else (r.get("name_model") or ""))
        seen, uniq = set(), []
        for v in vals:
            k = fold(v)
            if k and k not in seen:
                seen.add(k)
                uniq.append(v)
        gs = [str(x) for x in (d.get("funding_normalized") or d.get("funding") or []) if str(x).strip()]
        ok = sorted(fold(x) for x in gs) == sorted(fold(x) for x in uniq)
        rowsk.append({"doc": doc, "ok": ok, "gold": gs, "vals": uniq})
    n = len(rowsk)
    k = sum(1 for r in rowsk if r["ok"])
    hit = sum(1 for r in rowsk if all(fold(g) in [fold(v) for v in r["vals"]] for g in r["gold"]))
    print("funding core-phrase: %d/%d = %.1f%%; gold 全命中 %d" % (k, n, 100.0 * k / max(1, n), hit))
    with io.open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "sim_core.json"),
                 "w", encoding="utf-8") as fh:
        json.dump(rowsk, fh, ensure_ascii=False, indent=1)
    for r in rowsk:
        if not r["ok"]:
            print(" -", r["doc"], "\n   G", [x[:60] for x in r["gold"]][:3],
                  "\n   C", [x[:60] for x in r["vals"]][:3])


if __name__ == "__main__":
    main()
