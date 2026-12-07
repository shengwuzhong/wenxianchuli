# -*- coding: utf-8 -*-
"""卷/期兜底的 dry-run：在内存里跑 collect_source + extract + _joint_fill，不写任何文件。

产出 coordination/eval/joint_fill_plan.json：
  - 会填多少篇（按来源 header_bare / filename）
  - 逐篇清单（doc/zone/field/old/new/source），供 apply 时举证与备份
"""
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from metapy import issue as I  # noqa: E402


def main():
    plan = []
    stat = {"docs": 0, "vol_header": 0, "vol_filename": 0, "iss_filename": 0,
            "both": 0, "errors": 0}
    for zone, rel in (("A", "out"), ("B", os.path.join("zones", "zone_b", "out"))):
        r = os.path.join(ROOT, rel)
        if not os.path.isdir(r):
            continue
        for doc in sorted(os.listdir(r)):
            dd = os.path.join(r, doc)
            if not os.path.isfile(os.path.join(dd, "metadata.json")):
                continue
            try:
                meta = json.load(io.open(os.path.join(dd, "metadata.json"), encoding="utf-8"))
            except Exception:
                continue
            if str((meta.get("document_type") or "article")) != "article":
                continue
            stat["docs"] += 1
            try:
                pages, pdata, source, page_values = I.collect_source(dd, meta)
                res = I.extract(source, len(pages), I.excluded_heads(meta))
                audit = res.pop("_audit")
                res.pop("_internal")
                old_v = (res.get("volume") or {}).get("value")
                old_i = (res.get("issue") or {}).get("value")
                res2, audit2 = I._joint_fill(doc, source, res, audit)
            except Exception as e:
                stat["errors"] += 1
                continue
            jf = (audit2 or {}).get("joint_fill") or {}
            if not jf:
                continue
            got = []
            if "volume" in jf:
                got.append(("volume", old_v, jf["volume"]["value"], jf["volume"]["source"]))
                stat["vol_header" if jf["volume"]["source"] == "header_bare" else "vol_filename"] += 1
            if "issue" in jf:
                got.append(("issue", old_i, jf["issue"]["value"], jf["issue"]["source"]))
                stat["iss_filename"] += 1
            if len(got) == 2:
                stat["both"] += 1
            plan.append({"doc": doc, "zone": zone, "fill": [
                {"field": f, "old": o, "new": n, "source": s} for f, o, n, s in got]})

    out = {"stat": stat, "plan": plan}
    p = os.path.join(ROOT, "coordination", "eval", "joint_fill_plan.json")
    with io.open(p, "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")
    print("dry-run: article=%d 会改=%d (卷/页眉 %d, 卷/文件名 %d, 期/文件名 %d, 双填 %d, 异常 %d)" % (
        stat["docs"], len(plan), stat["vol_header"], stat["vol_filename"],
        stat["iss_filename"], stat["both"], stat["errors"]))
    print("plan:", p)


if __name__ == "__main__":
    main()
