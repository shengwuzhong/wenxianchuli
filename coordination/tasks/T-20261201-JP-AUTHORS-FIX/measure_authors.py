# -*- coding: utf-8 -*-
"""T-20261201-JP-AUTHORS-FIX 量具: 机构串里的会员/学位标记残留。

两套口径(工单 §3.2 要求在 handoff 里写死用哪套):

  narrow = 词表内残留: 用 `metapy.common.has_jp_role_mark()` 判 —— 判据与清洗器**共用**
           同一套词表与右界, 不会出现"量具比清洗器宽"的假残留。
           代价: 词表外的形态(简体「会员」、`博（工）`)看不见, 所以它只能证明
           "词表内的都剥干净了", 不能证明"机构串干净了"。

  **本任务采用的口径 = narrow 且整条是机构**(`is_fake_affiliation` 为假的串才算):
  正文/表格误入机构串时, 串里的「修士」「会員」是正文的词, 不是附着在机构名上的身份标记,
  剥不剥都不该算"标记残留"——它们要由 `is_fake_affiliation` 整条丢掉(本轮已补三条判据)。
  这类串单独记在 `fake 串里命中词表的条数`, 不混进残留分子。

  wide   = 任意残片: 另写一条宽正则(`会[員员]` / `学士|修士|博士` / `[博修学]（学科缩写）`
           / `フェロー`), clean 之后仍命中即算。这条会暴露 narrow 看不见的形态。

四条来源都量: `affiliations` / `affiliations_normalized` / `authors[].affiliation` /
`authors[].affiliation_normalized`(后两者是同一串的另存, 用来确认改名没有绕开清洗)。

用法: python measure_authors.py [--json] [--docs a,b,c]
"""
import argparse
import collections
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, WT)

from metapy.common import (clean_affiliation_text, has_jp_role_mark,  # noqa: E402
                           is_fake_affiliation)

# 宽口径: 只用来"暴露", 不参与清洗。学科缩写限 1~2 字, 免得把作者名
# 「吉野 博（東北大学）」里的「博（東北大学）」也当成学位(那是作者行误入, 另案)。
WIDE = re.compile(u"会[員员]|学士|修士|博士|硕士|ﾌｪﾛｰ|フェロー|"
                  u"[博修学][（(][工学理農医薬文]{1,2}[）)]")


def _s(a):
    return a if isinstance(a, str) else ((a or {}).get("value") or "" if isinstance(a, dict) else "")


def scan_doc(dd):
    mp = os.path.join(dd, "metadata.json")
    if not os.path.isfile(mp):
        return None
    with io.open(mp, encoding="utf-8-sig") as f:
        m = json.load(f)
    rows = []
    for field in ("affiliations", "affiliations_normalized"):
        for v in (m.get(field) or []):
            rows.append((field, _s(v)))
    for au in (m.get("authors") or []):
        if not isinstance(au, dict):
            continue
        for field in ("affiliation", "affiliation_normalized"):
            if au.get(field):
                rows.append((field, au[field]))
    out = []
    for field, raw in rows:
        c = clean_affiliation_text(raw)
        fake = is_fake_affiliation(c)
        out.append({"field": field, "raw": raw, "clean": c, "fake": fake,
                    "narrow": (not fake) and has_jp_role_mark(c),
                    "wide": (not fake) and bool(WIDE.search(c)),
                    "fake_with_mark": fake and (has_jp_role_mark(c) or bool(WIDE.search(c)))})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--docs", default="")
    a = ap.parse_args()
    only = set(x.strip() for x in a.docs.split(",") if x.strip())
    stat = collections.Counter()
    docs_wide, docs_narrow = [], []
    detail = []
    for zone, base in (("A", os.path.join(WT, "out")),
                       ("B", os.path.join(WT, "zones", "zone_b", "out"))):
        if not os.path.isdir(base):
            continue
        for doc in sorted(os.listdir(base)):
            if only and doc not in only:
                continue
            if not os.path.isfile(os.path.join(base, doc, "metadata.json")):
                continue
            rows = scan_doc(os.path.join(base, doc)) or []
            stat["docs"] += 1
            stat["strings"] += len(rows)
            w = [r for r in rows if r["wide"]]
            n = [r for r in rows if r["narrow"]]
            stat["wide_str"] += len(w)
            stat["narrow_str"] += len(n)
            stat["fake_str"] += len([r for r in rows if r["fake_with_mark"]])
            if w:
                docs_wide.append([zone, doc])
                detail.append({"zone": zone, "doc": doc, "hits": w})
            if n:
                docs_narrow.append([zone, doc])
    res = {"分母(有 metadata 的篇)": stat["docs"],
           "机构串总数": stat["strings"],
           "wide 口径: 残留串 / 篇": [stat["wide_str"], len(docs_wide)],
           "narrow 口径: 残留串 / 篇": [stat["narrow_str"], len(docs_narrow)],
           "fake 串里命中词表的条数(整条该丢, 不算残留)": stat["fake_str"],
           "wide 篇明细": docs_wide,
           "narrow 篇明细": docs_narrow}
    if a.json:
        res["raw_hits"] = detail
        print(json.dumps(res, ensure_ascii=False, indent=1))
    else:
        for k, v in res.items():
            print("%-28s %s" % (k, json.dumps(v, ensure_ascii=False)))
        print("\n—— wide 命中明细 ——")
        for d in detail:
            for h in d["hits"]:
                print("  %s %-44s [%s] %r" % (d["zone"], d["doc"][:44], h["field"], h["clean"][:70]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
