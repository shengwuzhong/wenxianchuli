# -*- coding: utf-8 -*-
"""模拟：用当前代码重跑 issue（只算、不写），看 FN 里有多少是「产物陈旧」。

对每篇 gold present 的文档，比较 现有 metadata 的 volume/issue 与 当前 extract() 的结果。
"""
import io
import json
import os
import sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)

from metapy import issue as I  # noqa: E402


def val(m, k):
    v = m.get(k)
    return v.get("value") if isinstance(v, dict) else v


def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"),
                             encoding="utf-8"))
    rows = []
    for d in gold.get("docs") or []:
        zone, doc = d.get("zone"), d.get("doc")
        base = os.path.join(ROOT, "out" if zone == "A" else os.path.join("zones", "zone_b", "out"))
        mp = os.path.join(base, doc, "metadata.json")
        if not os.path.isfile(mp):
            continue
        m = json.load(io.open(mp, encoding="utf-8"))
        pages, pdata, source, pv = I.collect_source(os.path.join(base, doc), m)
        try:
            res = I.extract(source, len(pages), I.excluded_heads(m))
        except Exception as e:
            print("FAIL", doc, e)
            continue
        res.pop("_audit", None)
        res.pop("_internal", None)
        rows.append({"doc": doc, "zone": zone,
                     "old_vol": val(m, "volume"), "old_iss": val(m, "issue"),
                     "new_vol": res["volume"]["value"], "new_iss": res["issue"]["value"],
                     "gold_vol": d.get("volume_normalized") or d.get("volume"),
                     "gold_iss": d.get("issue_normalized") or d.get("issue"),
                     "pres_vol": (d.get("presence") or {}).get("卷"),
                     "pres_iss": (d.get("presence") or {}).get("期")})
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sim_rerun_issue.json")
    with io.open(out, "w", encoding="utf-8") as fh:
        json.dump(rows, fh, ensure_ascii=False, indent=1)

    for cls, k_old, k_new, k_gold, k_pres in (
            ("卷", "old_vol", "new_vol", "gold_vol", "pres_vol"),
            ("期", "old_iss", "new_iss", "gold_iss", "pres_iss")):
        c = Counter()
        for r in rows:
            g = str(r[k_gold] or "").strip()
            if not g or r[k_pres] != "present":
                continue
            old, new = r[k_old], r[k_new]
            if old is None and new is not None:
                c["FN->fixed"] += 1
            elif old is None and new is None:
                c["FN->still"] += 1
            elif old is not None and new != old:
                c["has-value-changed"] += 1
            elif old is not None and new is None:
                c["has-value-would-drop"] += 1
            else:
                c["unchanged"] += 1
        print(cls, dict(c))
    # FN->fixed 明细
    for r in rows:
        if (r["pres_vol"] == "present" and r["old_vol"] is None and r["new_vol"] is not None):
            pass
    print("written", out)


if __name__ == "__main__":
    main()
