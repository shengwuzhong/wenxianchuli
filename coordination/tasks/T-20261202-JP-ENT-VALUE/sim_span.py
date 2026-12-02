# -*- coding: utf-8 -*-
"""模拟 3：值 = 原文 span（records[].locations[].segments[].slice），折叠去重。

对应「原文原样优先」：名字取原文出现形态，而不是词典规范名。
"""
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)

from coordination.eval.eval_16class import fold  # noqa: E402


def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"),
                             encoding="utf-8"))
    res = {}
    for cls, f in (("基金", "funding"), ("软件", "software"), ("数据集", "datasets")):
        rows = []
        for d in gold.get("docs") or []:
            if (d.get("presence") or {}).get(cls) != "present":
                continue
            zone, doc = d.get("zone"), d.get("doc")
            base = os.path.join(ROOT, "out" if zone == "A" else os.path.join("zones", "zone_b", "out"))
            mp = os.path.join(base, doc, "metadata.json")
            if not os.path.isfile(mp):
                continue
            m = json.load(io.open(mp, encoding="utf-8"))
            recs = m.get(f) or []
            if not recs:
                continue
            vals = []
            for r in recs:
                sl = ""
                for loc in r.get("locations") or []:
                    for seg in loc.get("segments") or []:
                        if seg.get("slice"):
                            sl = seg["slice"]
                            break
                    if sl:
                        break
                vals.append(sl or r.get("name_model") or "")
            seen, uniq = set(), []
            for v in vals:
                k = fold(v)
                if k and k not in seen:
                    seen.add(k)
                    uniq.append(v)
            gs = [str(x) for x in (d.get(f + "_normalized") or d.get(f) or []) if str(x).strip()]
            ok = sorted(fold(x) for x in gs) == sorted(fold(x) for x in uniq)
            rows.append({"doc": doc, "ok": ok, "gold": gs, "vals": uniq})
        n = len(rows)
        k = sum(1 for r in rows if r["ok"])
        hit = sum(1 for r in rows if all(fold(g) in [fold(x) for x in r["vals"]] for g in r["gold"]))
        extra = sum(1 for r in rows if all(fold(g) in [fold(x) for x in r["vals"]] for g in r["gold"])
                    and len(r["vals"]) > len(r["gold"]))
        res[cls] = {"n": n, "ok": k, "all_hit": hit, "extra": extra,
                    "rate": round(k / float(n), 4) if n else None, "rows": rows}
        print("%s: 全等 %d/%d=%.1f%%; gold 全命中 %d (其中多产 %d)" % (
            cls, k, n, 100.0 * k / max(1, n), hit, extra))
    with io.open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "sim_span.json"),
                 "w", encoding="utf-8") as fh:
        json.dump(res, fh, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
