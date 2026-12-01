# -*- coding: utf-8 -*-
"""T-20261201-JP-CITE-BLOCK: 为什么这 6 篇闸门开了却没有 span?

逐块打印「含上标候选」的 Text 块 + `_author_block` 判定 + 该块所在的页/是否 ref 页,
用来区分三种成因:
  A 作者块过滤(上标本就是机构序号)   -> 块被 _author_block 判 True
  B 公式句过滤(数学指数)              -> 句里命中 _MATH_SENT
  C 对号失败(编号超文献表)            -> 块/句都放行, 但 n0 > max_num 或无 ref_no
用法: python diag_zero.py
"""
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, WT)

from metapy.cspan import (_MATH_SENT, SUP_LOOSE, _author_block, _ref_pages,  # noqa: E402
                          _sentences)

DOCS = [("A", "00485_gee_53_8_53_8_2036"),
        ("A", "00577_jssdj_55_2_55_KJ00005019714"),
        ("A", "02323_tjsass_60_2_60_T-16-26"),
        ("B", "00635_railwayengineering_28_1_28_21"),
        ("B", "00945_jsmecmd_2011.24_0_2011.24_532"),
        ("B", "01381_pscjspe_2017A_0_2017A_733")]


def _L(p):
    with io.open(p, encoding="utf-8-sig") as f:
        return json.load(f)


def main():
    for zone, doc in DOCS:
        base = os.path.join(WT, "out") if zone == "A" \
            else os.path.join(WT, "zones", "zone_b", "out")
        dd = os.path.join(base, doc)
        udir = os.path.join(dd, "unified")
        pages = sorted(int(m.group(1)) for m in
                       (re.match(r"page_(\d+)\.json$", f) for f in os.listdir(udir)) if m)
        pdata = {p: _L(os.path.join(udir, "page_%d.json" % p)) for p in pages}
        rp = set(_ref_pages(pdata, pages))
        meta = _L(os.path.join(dd, "metadata.json"))
        print("=" * 78)
        print("%s %s | refs=%d | ref_pages=%s" %
              (zone, doc, len(meta.get("references") or []), sorted(rp)[:6]))
        for p in pages:
            if p in rp:
                continue
            for u in pdata[p].get("unified") or []:
                if (u.get("cross_page") or {}).get("role") == "head":
                    continue
                if u.get("type") != "Text":
                    continue
                t = (u.get("main_text") or "").strip()
                if not t or not SUP_LOOSE.search(t):
                    continue
                blk = _author_block(t, len(SUP_LOOSE.findall(t)))
                ms = [s for s in _sentences(t) if _MATH_SENT.search(s)]
                print("  p%-3d author_blk=%-5s sup=%d math_sent=%d | %s" %
                      (p, blk, len(SUP_LOOSE.findall(t)), len(ms),
                       t[:150].replace("\n", " ")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
