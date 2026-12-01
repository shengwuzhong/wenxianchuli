# -*- coding: utf-8 -*-
"""值级抽检 20 篇(从 MANIFEST 等距取样): 打印新增机构, 并机械查地址/会员/联系方式残留。"""
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
T = os.path.join(ROOT, "coordination/tasks/T-20261202-JP-AFFIL-RECALL")
BK = os.path.join(ROOT, "coordination/backups/T-20261202-JP-AFFIL-RECALL")
BAD = re.compile(u"〒|\\d{3}-\\d{4}|正会員|学生会員|非会員|上級会員|TEL|Tel|FAX|@|E-mail", re.I)

man = json.load(io.open(os.path.join(BK, "MANIFEST.json"), encoding="utf-8"))
rows = sorted(man["files"], key=lambda x: (x["zone"], x["doc"]))
step = max(1, len(rows) // 20)
pick = [rows[i] for i in range(0, len(rows), step)][:20]
out = []
for r in pick:
    base = os.path.join(ROOT, "out" if r["zone"] == "A" else os.path.join("zones", "zone_b", "out"), r["doc"])
    cur = json.load(io.open(os.path.join(base, "metadata.json"), encoding="utf-8"))
    old = json.load(io.open(os.path.join(BK, r["zone"], r["doc"], "metadata.json"), encoding="utf-8"))
    new = [x for x in (cur.get("affiliations") or []) if x not in (old.get("affiliations") or [])]
    out.append({"zone": r["zone"], "doc": r["doc"], "before": old.get("affiliations") or [],
                "added": new, "bad": [x for x in new if BAD.search(x)]})
json.dump(out, io.open(os.path.join(T, "spotcheck20.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
nbad = sum(1 for x in out if x["bad"])
for x in out:
    print("%s %s" % (x["zone"], x["doc"]))
    print("   + %s" % json.dumps(x["added"], ensure_ascii=False)[:150])
    if x["bad"]:
        print("   !! %s" % json.dumps(x["bad"], ensure_ascii=False)[:120])
print("\n抽检 20 篇, 含地址/会员/联系方式残留 %d 篇" % nbad)
