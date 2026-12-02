# -*- coding: utf-8 -*-
"""全库扫描: journal/journal_en 里还残留多少「会议录/予稿集」类名字。

用途: T-20261202-JP-HYGIENE 第 3 项 —— 确认 gold 判 absent 的篇目里没有会议录名残留。

判据分两层:
  1) gate  —— 现行闸门 metapy.doc_quality.is_proceedings_name() 命中(线上口径);
  2) diag  —— 诊断用宽口径(讲演要旨/大会志/学術大会/梗概集/Proceedings/Meeting...),
              只用于找漏网的, 不代表都要清。

输出: coordination/tasks/T-20261202-JP-HYGIENE/scan_journal_residue.json
用法: python coordination/tasks/T-20261202-JP-HYGIENE/scan_journal_residue.py
"""
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)

from metapy.doc_quality import is_proceedings_name  # noqa: E402

ZONES = [("A", os.path.join(ROOT, "out")),
         ("B", os.path.join(ROOT, "zones", "zone_b", "out"))]

DIAG = re.compile(
    u"講演要旨|要旨集|予稿|梗概集|抄録|大会誌|学術大会|大会要旨|研究発表会|"
    u"Proceedings|Meeting|Conference|Congress|Symposium|Abstracts", re.I)


def _v(obj):
    if isinstance(obj, dict):
        return (obj.get("value") or ""), ((obj.get("confidence") or {}).get("source") or "")
    return (obj or ""), ""


def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"), encoding="utf-8"))
    pres = {}
    for d in gold.get("docs") or []:
        pres[(d.get("zone"), d.get("doc"))] = (d.get("presence") or {}).get("期刊")

    rows, gate_hits, diag_hits, absent_residue = [], [], [], []
    for zone, base in ZONES:
        if not os.path.isdir(base):
            continue
        for doc in sorted(os.listdir(base)):
            fp = os.path.join(base, doc, "metadata.json")
            if not os.path.isfile(fp):
                continue
            try:
                m = json.load(io.open(fp, encoding="utf-8-sig"))
            except Exception as e:
                print("WARN", doc, e)
                continue
            jv, js = _v(m.get("journal"))
            ev, es = _v(m.get("journal_en"))
            g = pres.get((zone, doc), "-")
            gate = bool(jv and is_proceedings_name(jv)) or bool(ev and is_proceedings_name(ev))
            diag = bool((jv and DIAG.search(jv)) or (ev and DIAG.search(ev)))
            if gate or diag:
                r = {"zone": zone, "doc": doc, "journal": jv, "journal_src": js,
                     "journal_en": ev, "journal_en_src": es, "gold_journal": g,
                     "gate_hit": gate, "diag_hit": diag,
                     "flags": m.get("quality_flags") or []}
                rows.append(r)
                if gate:
                    gate_hits.append(r)
                else:
                    diag_hits.append(r)
                if g in ("absent_in_source", "unknown"):
                    absent_residue.append(r)

    out = {"scanned_docs": sum(len([d for d in os.listdir(b) if os.path.isfile(os.path.join(b, d, "metadata.json"))])
                               for _, b in ZONES if os.path.isdir(b)),
           "gate_hits": len(gate_hits), "diag_only_hits": len(diag_hits),
           "gold_absent_residue": len(absent_residue),
           "rows": rows, "absent_rows": absent_residue}
    dst = os.path.join(os.path.dirname(os.path.abspath(__file__)), "scan_journal_residue.json")
    with io.open(dst, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("scanned", out["scanned_docs"], "gate", out["gate_hits"], "diag_only", out["diag_only_hits"],
          "gold_absent_residue", out["gold_absent_residue"])
    for r in rows:
        if r["gate_hit"] or r["gold_journal"] in ("absent_in_source", "unknown"):
            print("%-6s %-45s gold=%-16s gate=%s | %s (%s) | en=%s" %
                  (r["zone"], r["doc"][:45], r["gold_journal"], r["gate_hit"],
                   r["journal"][:40], r["journal_src"], r["journal_en"][:30]))


if __name__ == "__main__":
    main()
