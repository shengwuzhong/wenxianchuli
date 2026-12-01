# -*- coding: utf-8 -*-
"""T-20261201-JP-KW-FIX 锚点验收: audit.issue.keywords.source.uid 能不能定位到块。

viewer 的「点击跳到原文关键词块」用 `audit["issue"]["keywords"]["source"]["uid"]`
+ `keywords_lines` 做 jumpToUid。删 uid 后退化成「只在第 1 页文本回找」,
第 2 页及以后必然落空。这里按 viewer 的用法复算:
  ① uid 能不能在该页 unified 里找到;
  ② 该块文本里有没有 keywords_lines 那一行(或首个关键词)。

默认只测**非首页**的关键词(评审要求抽 5 篇), --all 测全库。
用法: python check_anchor.py [--n 5] [--all]
"""
import argparse
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
ZONES = (("A", os.path.join(WT, "out")),
         ("B", os.path.join(WT, "zones", "zone_b", "out")))


def _L(p):
    with io.open(p, encoding="utf-8-sig") as f:
        return json.load(f)


def check(doc_dir, meta, audit):
    src = ((audit.get("issue") or {}).get("keywords") or {}).get("source") or {}
    uid, page = src.get("uid"), src.get("page")
    if not uid:
        return False, "no_uid", None
    fp = os.path.join(doc_dir, "unified", "page_%d.json" % ((page or 1) - 1))
    if not os.path.isfile(fp):
        return False, "no_page_file", uid
    blocks = {u.get("uid"): (u.get("main_text") or "") for u in _L(fp).get("unified") or []}
    if uid not in blocks:
        return False, "uid_not_found", uid
    txt = blocks[uid]
    lines = meta.get("keywords_lines") or []
    # 与 viewer._kw_raw(False) 完全同构: 取第一条「不以 Key words 开头」的行
    probe = ""
    for ln in lines:
        if not re.match(r"(?i)\s*key[-\s]*words?\b", ln):
            probe = ln
            break
    if not probe:
        probe = lines[0] if lines else ""
    if probe and probe not in txt:
        # 行可能被块切分, 退一步用首个关键词做证据
        kws = meta.get("keywords") or []
        if kws and str(kws[0]) not in txt:
            return False, "text_mismatch", uid
    return True, "ok", uid


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=5)
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--json", default="")
    a = ap.parse_args()
    rows = []
    for zone, base in ZONES:
        if not os.path.isdir(base):
            continue
        for d in sorted(os.listdir(base)):
            dd = os.path.join(base, d)
            mp = os.path.join(dd, "metadata.json")
            if not os.path.isfile(mp):
                continue
            meta = _L(mp)
            if not meta.get("keywords"):
                continue
            ap_ = os.path.join(dd, "metadata_audit.json")
            if not os.path.isfile(ap_):
                continue
            audit = _L(ap_)
            src = ((audit.get("issue") or {}).get("keywords") or {}).get("source") or {}
            ok, why, uid = check(dd, meta, audit)
            rows.append({"zone": zone, "doc": d, "page": src.get("page"),
                         "uid": uid, "ok": ok, "why": why})
    non_p1 = [r for r in rows if (r.get("page") or 1) > 1]
    sel = rows if a.all else non_p1[:a.n]
    hit = sum(1 for r in sel if r["ok"])
    print("有 keywords 篇数 %d; 非首页关键词 %d 篇; 全库锚点命中 %d/%d"
          % (len(rows), len(non_p1), sum(1 for r in rows if r["ok"]), len(rows)))
    print("本次验证 %d 篇, 命中 %d (阈值: 抽 5 篇 ≥4)" % (len(sel), hit))
    for r in sel:
        print("  %-4s %-46s p%-3s uid=%-8s %s %s"
              % (r["zone"], r["doc"][:46], r["page"], r["uid"], "OK " if r["ok"] else "MISS",
                 "" if r["ok"] else r["why"]))
    if a.json:
        io.open(a.json, "w", encoding="utf-8").write(json.dumps(
            {"rows": rows, "non_p1": len(non_p1)}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
