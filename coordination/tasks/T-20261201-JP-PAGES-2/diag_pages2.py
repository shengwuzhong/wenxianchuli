# -*- coding: utf-8 -*-
"""T-20261201-JP-PAGES-2 量具: 24 篇「pages 像年份区间」逐篇列出**驱动 offset 的那一行**。

上一轮 `diag_pages.py`(T-20261130-JP-PAGES)只给了 pages_derived 的 first/last/offset,
判不出「这一行到底印的是年份还是页码」。本脚本按 `issue.collect_source()` 的**完全相同**
口径重建 page_values, 并把每页命中的 Page-number / STRUCT 行原文打出来, 供逐篇定性:

  * 行是纯四位年份(`2015`)、页眉写着 `Vol.47 No.8 (2011)` 之类 -> 年号, 该拒
  * 行是四位数连续页码(`2036`)、且文件名尾号/正文印着同一区间     -> 真页码, 该留

用法: python diag_pages2.py [--json]
"""
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, WT)

import metapy.issue as I  # noqa: E402

# 上一轮逐篇定性的 24 篇(4 真页码 + 8 假区间 + 12 年号)
REAL = ["02355_matertrans_47_8_47_8_2038", "30_11_30_11_2031",
        "00267_bpb_30_11_30_11_2031", "00715_aijs_75_657_75_657_1991"]
DEGEN = ["00033_jje_47_1_47_Cover1", "00819_jksna_2001_236_2001_KJ00001484784",
         "01495_jjacg_36_4_36_KJ00006254273", "01507_jpssuppl_WCP2018_0_WCP2018_OS-4",
         "02277_jcs_83_2_83_173", "01116_jpsgaiyo_70.2_0_70.2_2018",
         "02045_circrep_3_2_3_CR-3-Content2", "47_1_47_Cover1"]
YEARISH = ["00185_circj_79_9_79_CJ-15-0811", "00485_gee_53_8_53_8_2036",
           "00524_jsmemag_114_1109_114_KJ00007143385", "00877_jscap_60_1_60_143",
           "01708_itetr_40.14_0_40.14_37", "02339_mscom_73_0_73_KJ00005006352",
           "00927_jpsgaiyo_71.1_0_71.1_2054", "01002_driftological_11_0_11_7",
           "01134_aps_28_1_28_iii", "01966_toxpt_50.1_0_50.1_P2-178",
           "02469_jibi_63_Suppl.1_63_S1", "79_9_79_CJ-15-0811"]
GROUPS = (("真页码", REAL), ("假区间", DEGEN), ("年号", YEARISH))
ZR = (("A", os.path.join(WT, "out")), ("B", os.path.join(WT, "zones", "zone_b", "out")))


def _L(p):
    with io.open(p, encoding="utf-8-sig") as f:
        return json.load(f)


def _pages_line(doc_dir, p):
    """复现 collect_source 的取号顺序, 返回 (值, 行原文, 来源类型)。"""
    udir = os.path.join(doc_dir, "unified")
    j = _L(os.path.join(udir, "page_%d.json" % p))
    for u in j["unified"]:
        if u["type"] == "Page-number":
            for ln in (u["main_text"] or "").split("\n"):
                v = I._pageno_of(ln)
                if v is not None:
                    return v, ln.strip(), "Page-number"
    for u in j["unified"]:
        if u["type"] not in I.STRUCT_TYPES:
            continue
        for ln in (u["main_text"] or "").split("\n"):
            v = I._pageno_of(ln)
            if v is not None:
                return v, ln.strip(), u["type"]
    return None, "", ""


def main():
    as_json = "--json" in sys.argv[1:]
    out = []
    for gname, docs in GROUPS:
        for doc in docs:
            for zone, base in ZR:
                dd = os.path.join(base, doc)
                if not os.path.isdir(dd):
                    continue
                meta = _L(os.path.join(dd, "metadata.json"))
                pv = meta.get("pages") or {}
                audit = _L(os.path.join(dd, "metadata_audit.json")) \
                    if os.path.isfile(os.path.join(dd, "metadata_audit.json")) else {}
                der = (audit.get("issue") or {}).get("pages_derived") or {}
                pages, pdata, source, page_values = I.collect_source(dd, meta)
                rows = []
                for p in sorted(page_values):
                    v, ln, kind = _pages_line(dd, p)
                    rows.append({"p": p, "v": page_values[p], "line": ln[:70],
                                 "kind": kind})
                out.append({"group": gname, "zone": zone, "doc": doc,
                            "pages": pv.get("value"), "conf": pv.get("confidence"),
                            "year": (meta.get("year") or {}).get("value"),
                            "derived": der, "rows": rows,
                            "n_pages": len(page_values)})
                break
    if as_json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return 0
    for g in ("真页码", "假区间", "年号"):
        print("\n" + "=" * 80)
        print("## " + g)
        for r in out:
            if r["group"] != g:
                continue
            d = r["derived"] or {}
            print("-" * 74)
            print("%s %s | pages=%s conf=%s year=%s | 物理页 %d"
                  % (r["zone"], r["doc"], r["pages"],
                     (r["conf"] or {}).get("level"), r["year"], r["n_pages"]))
            print("  derived: first=%s last=%s offset=%s support=%s"
                  % (d.get("first"), d.get("last"), d.get("offset"), d.get("support")))
            for x in r["rows"]:
                print("    p%-3d v=%-6s [%s] %s" % (x["p"], x["v"], x["kind"], x["line"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
