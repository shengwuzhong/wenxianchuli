# -*- coding: utf-8 -*-
"""T-20261201-JP-CITE-BLOCK 量具: 双空池 + 「正文有括号年份引用但没抽 span」这类有多少篇。

双空 = `citation_spans` 空 **且** `footnote_refs` 空(与上一轮 diag_cite.py 同定义)。
分母 = `out/` + `zones/zone_b/out/` 下有 `metadata.json` 的目录。

对池内每篇, 用与 `metapy/cspan.cspan_doc` **同口径**的正文收集(排除 in_ref 页、
排除 cross_page.role=head、只取 Text 块)重扫一遍, 只统计 `_paren_hits()` 的命中数,
不跑 cspan_doc、不写盘。据此把池分成:

  无 references      -> cspan_doc 第一条就 `return None`, span 永远为空(结构性双空)
  有 refs + 括号年份 -> **本任务要修的那一类**
  有 refs + 无括号   -> 数字式/叙述式或原文本来就没有(A 类里的另一支)

用法: python probe_cite.py [--json] [--docs a,b]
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

from metapy.cspan import (NUM_LOOSE, SUP_LOOSE, _paren_hits, _ref_pages,  # noqa: E402
                          _sentences)

# 「N)」型(半角/全角右括号编号): cspan 的三形态里**没有这一支**, 是上一轮归因表
# A 类(34/60=56.7%)里出现最多的形态。这里只做统计, 不当生产规则。
PAREN_NUM = re.compile(u"(?<![\\dA-Za-z])(\\d{1,3})[)）]")


def _L(p):
    with io.open(p, encoding="utf-8-sig") as f:
        return json.load(f)


def scan(dd, meta):
    """按 cspan_doc 的口径收集正文并数四种形态的命中 → dict"""
    udir = os.path.join(dd, "unified")
    if not os.path.isdir(udir):
        return None
    pages = sorted(int(m.group(1)) for m in
                   (re.match(r"page_(\d+)\.json$", f) for f in os.listdir(udir)) if m)
    pdata = {p: _L(os.path.join(udir, "page_%d.json" % p)) for p in pages}
    ref_pages = set(_ref_pages(pdata, pages))
    n_refs = len(meta.get("references") or [])
    st = collections.Counter()
    sample = []
    for p in pages:
        if p in ref_pages:
            continue
        for u in pdata[p].get("unified") or []:
            if (u.get("cross_page") or {}).get("role") == "head":
                continue
            if u.get("type") != "Text":
                continue
            t = (u.get("main_text") or "").strip()
            if not t:
                continue
            for sent in _sentences(t):
                st["sent"] += 1
                st["paren"] += len(_paren_hits(sent))
                st["bracket"] += len(NUM_LOOSE.findall(sent))
                st["sup"] += len(SUP_LOOSE.findall(sent))
                nums = [int(x) for x in PAREN_NUM.findall(sent)]
                ok = [x for x in nums if 1 <= x <= max(n_refs, 1)]
                st["paren_num"] += len(ok)
                if ok and len(sample) < 3:
                    sample.append(sent[:80])
    return st, sample


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--docs", default="")
    a = ap.parse_args()
    only = set(x.strip() for x in a.docs.split(",") if x.strip())
    stat = collections.Counter()
    pool = []
    for zone, base in (("A", os.path.join(WT, "out")),
                       ("B", os.path.join(WT, "zones", "zone_b", "out"))):
        if not os.path.isdir(base):
            continue
        for doc in sorted(os.listdir(base)):
            if only and doc not in only:
                continue
            dd = os.path.join(base, doc)
            if not os.path.isfile(os.path.join(dd, "metadata.json")):
                continue
            m = _L(os.path.join(dd, "metadata.json"))
            stat["docs"] += 1
            spans = m.get("citation_spans") or []
            frefs = m.get("footnote_refs") or []
            if spans or frefs:
                continue
            stat["pool"] += 1
            refs = m.get("references") or []
            if not refs:
                stat["no_refs"] += 1
                continue
            stat["has_refs"] += 1
            got = scan(dd, m)
            if got is None:
                stat["no_unified"] += 1
                continue
            st, sample = got
            for k in ("paren", "paren_num", "bracket", "sup"):
                if st[k]:
                    stat["hit_" + k] += 1
                    stat["n_" + k] += st[k]
            if st["paren"] or st["bracket"] or st["sup"] or st["paren_num"]:
                pool.append({"zone": zone, "doc": doc, "n_refs": len(refs),
                             "paren": st["paren"], "paren_num": st["paren_num"],
                             "bracket": st["bracket"], "sup": st["sup"],
                             "sample": sample})
            else:
                stat["no_mark"] += 1
    out = {"分母(有 metadata 的篇)": stat["docs"],
           "双空池": stat["pool"],
           "双空率": "%.2f%%" % (100.0 * stat["pool"] / stat["docs"]) if stat["docs"] else "n/a",
           "池内 无 references(cspan 直接跳过)": stat["no_refs"],
           "池内 有 references": stat["has_refs"],
           "  有括号年份(括注式) 篇/条": [stat["hit_paren"], stat["n_paren"]],
           "  有 [n] 方括号 篇/条": [stat["hit_bracket"], stat["n_bracket"]],
           "  有 ^{n} 上标 篇/条": [stat["hit_sup"], stat["n_sup"]],
           "  有 N) 数字括号 篇/条(<=len(refs))": [stat["hit_paren_num"], stat["n_paren_num"]],
           "  四种形态都没有": stat["no_mark"],
           "命中篇明细": pool}
    if a.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
    else:
        for k, v in out.items():
            if k == "命中篇明细":
                continue
            print("%-34s %s" % (k, v))
        print("\n命中篇(前 15):")
        for x in pool[:15]:
            print("  %s %-42s refs=%-3d paren=%d parennum=%d bracket=%d sup=%d | %s" %
                  (x["zone"], x["doc"][:42], x["n_refs"], x["paren"], x["paren_num"],
                   x["bracket"], x["sup"], (x["sample"][0][:40] if x["sample"] else "")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
