# -*- coding: utf-8 -*-
"""值级抽检 20 篇(从 MANIFEST 等距取样, 可复现): 打印回刷后的关键词与原文命中行。"""
import io, json, os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)

T = os.path.join(ROOT, "coordination/tasks/T-20261202-JP-KW-RECALL")
man = json.load(io.open(os.path.join(ROOT, "coordination/backups/T-20261202-JP-KW-RECALL/MANIFEST.json"),
                        encoding="utf-8"))
rows = sorted(man["files"], key=lambda x: (x["zone"], x["doc"]))
step = max(1, len(rows) // 20)
pick = [rows[i] for i in range(0, len(rows), step)][:20]
out = []
for r in pick:
    base = os.path.join(ROOT, "out" if r["zone"] == "A" else os.path.join("zones", "zone_b", "out"), r["doc"])
    meta = json.load(io.open(os.path.join(base, "metadata.json"), encoding="utf-8"))
    seg = (((json.load(io.open(os.path.join(base, "metadata_audit.json"), encoding="utf-8"))
             .get("issue") or {}).get("keywords")) or {})
    src = seg.get("source") or {}
    line = ""
    if src.get("page"):
        pj = json.load(io.open(os.path.join(base, "unified", "page_%d.json" % (src["page"] - 1)), encoding="utf-8"))
        for u in pj["unified"]:
            if u.get("uid") == src.get("uid"):
                line = (u.get("main_text") or "").replace("\n", " / ")
    out.append({"zone": r["zone"], "doc": r["doc"], "keywords": meta.get("keywords"),
                "source": src, "raw_line": line[:200]})
json.dump(out, io.open(os.path.join(T, "spotcheck20.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
for x in out:
    print("%s %s" % (x["zone"], x["doc"]))
    print("   kw : %s" % json.dumps(x["keywords"], ensure_ascii=False)[:140])
    print("   raw: %s" % x["raw_line"][:120])
