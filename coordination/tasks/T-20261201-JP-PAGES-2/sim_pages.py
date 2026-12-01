# -*- coding: utf-8 -*-
"""T-20261201-JP-PAGES-2 模拟: 用**改后**的 issue.py 重算全库 pages, 与现值逐篇比。

不写盘 —— 只复现 `issue_doc()` 里「页」这一段:
    res = extract(source, n_pages, excluded_heads(meta))
    value 为空时 -> _derive_pages(page_values) 兜底

输出:
  * 24 篇目标篇的前后对照(工单 §5 要求给 4 篇真页码的 doc id + pages 前后)
  * 全库: 页码非空 前/后、变化分类(清空 / 改值 / 新增 / 不变)

用法: python sim_pages.py [--json] [--only-24]
"""
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, WT)

import metapy.issue as I  # noqa: E402

TARGET = {
    "真页码": ["02355_matertrans_47_8_47_8_2038", "30_11_30_11_2031",
               "00267_bpb_30_11_30_11_2031", "00715_aijs_75_657_75_657_1991"],
    "假区间": ["00033_jje_47_1_47_Cover1", "00819_jksna_2001_236_2001_KJ00001484784",
               "01495_jjacg_36_4_36_KJ00006254273", "01507_jpssuppl_WCP2018_0_WCP2018_OS-4",
               "02277_jcs_83_2_83_173", "01116_jpsgaiyo_70.2_0_70.2_2018",
               "02045_circrep_3_2_3_CR-3-Content2", "47_1_47_Cover1"],
    "年号": ["00185_circj_79_9_79_CJ-15-0811", "00485_gee_53_8_53_8_2036",
             "00524_jsmemag_114_1109_114_KJ00007143385", "00877_jscap_60_1_60_143",
             "01708_itetr_40.14_0_40.14_37", "02339_mscom_73_0_73_KJ00005006352",
             "00927_jpsgaiyo_71.1_0_71.1_2054", "01002_driftological_11_0_11_7",
             "01134_aps_28_1_28_iii", "01966_toxpt_50.1_0_50.1_P2-178",
             "02469_jibi_63_Suppl.1_63_S1", "79_9_79_CJ-15-0811"],
}
FLAT = {d: g for g, ds in TARGET.items() for d in ds}
ZR = (("A", os.path.join(WT, "out")), ("B", os.path.join(WT, "zones", "zone_b", "out")))


def _L(p):
    with io.open(p, encoding="utf-8-sig") as f:
        return json.load(f)


def _val(meta):
    pg = meta.get("pages")
    if isinstance(pg, dict):
        return pg.get("value")
    return pg


def calc(dd, meta):
    pages, pdata, source, page_values = I.collect_source(dd, meta)
    res = I.extract(source, len(pages), I.excluded_heads(meta))
    v = res["pages"]["value"]
    der = None
    if v is None:
        d = I._derive_pages(page_values)
        if d:
            first, last, support, offset = d
            v = ("%d" % first) if first == last else "%d-%d" % (first, last)
            der = {"first": first, "last": last, "support": support, "offset": offset}
    return v, der, page_values


def main():
    args = sys.argv[1:]
    as_json = "--json" in args
    only24 = "--only-24" in args
    rows, stats = [], {"分母": 0, "前非空": 0, "后非空": 0}
    for zone, base in ZR:
        if not os.path.isdir(base):
            continue
        for doc in sorted(os.listdir(base)):
            dd = os.path.join(base, doc)
            mp = os.path.join(dd, "metadata.json")
            if not os.path.isfile(mp) or not os.path.isdir(os.path.join(dd, "unified")):
                continue
            if only24 and doc not in FLAT:
                stats["分母"] += 1
                m = _L(mp)
                if _val(m):
                    stats["前非空"] += 1
                continue
            stats["分母"] += 1
            meta = _L(mp)
            before = _val(meta)
            if before:
                stats["前非空"] += 1
            try:
                after, der, pv = calc(dd, meta)
            except Exception as ex:      # noqa: BLE001
                rows.append({"zone": zone, "doc": doc, "before": before,
                             "after": before, "err": str(ex)[:80]})
                if before:
                    stats["后非空"] += 1
                continue
            if after:
                stats["后非空"] += 1
            if before != after:
                rows.append({"zone": zone, "doc": doc, "before": before, "after": after,
                             "group": FLAT.get(doc), "derived": der,
                             "per_page": {str(k): v for k, v in pv.items()}})
    stats["变化篇"] = len(rows)
    stats["清空"] = sum(1 for r in rows if r["before"] and not r["after"])
    stats["改值"] = sum(1 for r in rows if r["before"] and r["after"])
    stats["新增"] = sum(1 for r in rows if not r["before"] and r["after"])
    stats["报错"] = sum(1 for r in rows if r.get("err"))
    d = stats["分母"]
    out = dict(stats)
    out["前非空率"] = "%.2f%%" % (100.0 * stats["前非空"] / d) if d else "n/a"
    out["后非空率"] = "%.2f%%" % (100.0 * stats["后非空"] / d) if d else "n/a"
    if as_json:
        out["明细"] = rows
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return 0
    for k, v in out.items():
        print("%-10s %s" % (k, v))
    print("\n目标 24 篇前后:")
    for g in ("真页码", "假区间", "年号"):
        print("  ## " + g)
        for r in rows:
            if r.get("group") == g:
                print("    %s %-42s %-10s -> %-10s" %
                      (r["zone"], r["doc"][:42], r["before"], r["after"] or "(空)"))
    print("\n非目标篇的变化(前 30):")
    n = 0
    for r in rows:
        if r.get("group"):
            continue
        n += 1
        if n <= 30:
            print("  %s %-42s %-10s -> %-10s" %
                  (r["zone"], r["doc"][:42], r["before"], r["after"] or "(空)"))
    print("  … 共 %d 篇" % n)
    return 0


if __name__ == "__main__":
    sys.exit(main())
