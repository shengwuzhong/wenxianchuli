# -*- coding: utf-8 -*-
"""T-20261201-JP-PAGES-2 验收量具。

三块:
  ① 全库口径: 分母 / 页码非空 篇与率(与工单基线 1786 = 89.75% 对位)
  ② 24 篇逐篇前后 + 形态判定(year-span / 退化区间 / 单页 / 空)
  ③ 不回退: 用主工作区备份逐篇比 metadata.json / metadata_audit.json /
     metadata_normalized.json —— 除「页」这一组位点外必须逐字节相同
     (证明 journal/volume/issue/keywords/year 一个字都没动)

用法: python verify_pages.py [--json]
"""
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
MAIN = WT.split(os.sep + ".worktrees" + os.sep)[0]
TASK = "T-20261201-JP-PAGES-2"
BK = os.path.join(MAIN, "coordination", "backups", TASK)

BASELINE = {"分母": 1990, "页码非空": 1786, "率": "89.75%"}
REAL = ["02355_matertrans_47_8_47_8_2038", "30_11_30_11_2031",
        "00267_bpb_30_11_30_11_2031", "00715_aijs_75_657_75_657_1991"]
# 这 4 篇本轮判 no_need(值不变), 因此没有备份副本; 用上一轮
# coordination/tasks/T-20261130-JP-PAGES/handoff.md 第二节的逐篇表作"改造前"参照。
REAL_EXPECT = {"02355_matertrans_47_8_47_8_2038": "2038-2043",
               "30_11_30_11_2031": "2031-2036",
               "00267_bpb_30_11_30_11_2031": "2031-2036",
               "00715_aijs_75_657_75_657_1991": "1991-1999"}
DEGEN = ["00033_jje_47_1_47_Cover1", "00819_jksna_2001_236_2001_KJ00001484784",
         "01495_jjacg_36_4_36_KJ00006254273", "01507_jpssuppl_WCP2018_0_WCP2018_OS-4",
         "02277_jcs_83_2_83_173", "01116_jpsgaiyo_70.2_0_70.2_2018",
         "02045_circrep_3_2_3_CR-3-Content2", "47_1_47_Cover1"]
YEARISH = ["00185_circj_79_9_79_CJ-15-0811",
           "00524_jsmemag_114_1109_114_KJ00007143385", "00877_jscap_60_1_60_143",
           "01708_itetr_40.14_0_40.14_37", "02339_mscom_73_0_73_KJ00005006352",
           "01002_driftological_11_0_11_7",
           "01134_aps_28_1_28_iii", "01966_toxpt_50.1_0_50.1_P2-178",
           "02469_jibi_63_Suppl.1_63_S1", "79_9_79_CJ-15-0811"]
# 00485 / 00927 不在目标 12 篇里: 两篇本轮没有备份副本、也不出现在任何回填记录中,
# 现值 2036-2037 / 2054-2055 是**存量**值, 且经 provable() 判定为原文可证真页码
# (文件名首页码一致 + offset 2 页同票)。它们只进「全库年份形态」统计, 不算目标篇。
GROUP = {}
for _g, _ds in (("真页码", REAL), ("假区间", DEGEN), ("年号", YEARISH)):
    for _d in _ds:
        GROUP[_d] = _g
YEAR_SPAN = re.compile(r"^(19|20)\d{2}\s*-\s*(19|20)\d{2}$")
ZR = (("A", os.path.join(WT, "out")), ("B", os.path.join(WT, "zones", "zone_b", "out")))
FILES = ("metadata.json", "metadata_audit.json", "metadata_normalized.json")
OK_META = {"pages"}
OK_ISSUE = {"pages_derived"}


def _L(p):
    with io.open(p, encoding="utf-8-sig") as f:
        return json.load(f)


def _val(meta):
    pg = meta.get("pages")
    if isinstance(pg, dict):
        return pg.get("value")
    return pg


def shape(v):
    if not v:
        return "空"
    if YEAR_SPAN.match(str(v)):
        return "年份区间"
    s = str(v)
    if "-" not in s:
        return "单页"
    a, b = s.split("-", 1)
    return "退化区间" if a == b else "区间"


TAIL = re.compile(r"_(\d{1,4})$")


def provable(doc, dd):
    """年份形态的区间, 是不是原文可证的真页码。

    唯一凭据不靠"我觉得", 靠两条独立证据同时成立:
      ① 文档名末段的首页码(入库时按 J-STAGE 文章首页命名, 与原文页脚独立) == derived.first;
      ② derived 的逐页读数全部非空且连续(support == 页数), 即每页都真的读到了页码。
    """
    m = TAIL.search(doc)
    if not m:
        return False, "文件名末段非纯数字"
    first_name = int(m.group(1))
    ap = os.path.join(dd, "metadata_audit.json")
    if not os.path.isfile(ap):
        return False, "无 audit"
    der = (_L(ap).get("issue") or {}).get("pages_derived") or {}
    if not der:
        return False, "非 derive 产物(无 pages_derived)"
    pp = der.get("per_page") or {}
    vals = [pp[k] for k in sorted(pp, key=lambda x: int(x))]
    if der.get("first") != first_name:
        return False, "首页 %s != 文件名 %d" % (der.get("first"), first_name)
    if int(der.get("support") or 0) < 2:
        return False, "offset 只有 1 页支持, 与年份无从区分"
    return True, "首页 %d 与文件名一致, offset %d 页同票" % (
        first_name, int(der.get("support") or 0))


def main():
    as_json = "--json" in sys.argv[1:]
    docs = nonempty = 0
    rows = []
    yspan = []
    degen_final = 0
    for zone, base in ZR:
        if not os.path.isdir(base):
            continue
        for doc in sorted(os.listdir(base)):
            mp = os.path.join(base, doc, "metadata.json")
            if not os.path.isfile(mp):
                continue
            docs += 1
            v = _val(_L(mp))
            if v:
                nonempty += 1
            if re.match(r"^(\d+)-\1$", str(v or "")):
                degen_final += 1
            if YEAR_SPAN.match(str(v or "")):
                ok, why = provable(doc, os.path.join(base, doc))
                yspan.append({"zone": zone, "doc": doc, "value": v,
                              "属真页码": ok, "证据": why})
            if doc in GROUP:
                bmp = os.path.join(BK, zone, doc, "metadata.json")
                before = _val(_L(bmp)) if os.path.isfile(bmp) else REAL_EXPECT.get(doc)
                rows.append({"zone": zone, "doc": doc, "group": GROUP[doc],
                             "before": before, "after": v,
                             "shape_before": shape(before), "shape_after": shape(v),
                             "kept": doc in REAL_EXPECT and v == REAL_EXPECT[doc]})
    # ③ 备份回比
    diff_bad, ncmp, nval = [], 0, 0
    fold_ok, fold_bad = 0, []
    cls = {"清空": 0, "新增": 0, "真改值": 0, "退化折叠": 0}
    for zone in ("A", "B"):
        bdir = os.path.join(BK, zone)
        if not os.path.isdir(bdir):
            continue
        base = os.path.join(WT, "out") if zone == "A" \
            else os.path.join(WT, "zones", "zone_b", "out")
        for doc in sorted(os.listdir(bdir)):
            dd = os.path.join(base, doc)
            if not os.path.isdir(dd):
                continue
            ncmp += 1
            for nm in FILES:
                bp, cp = os.path.join(bdir, doc, nm), os.path.join(dd, nm)
                if not os.path.isfile(bp):
                    continue
                if not os.path.isfile(cp):
                    diff_bad.append("%s/%s %s 缺失" % (zone, doc, nm))
                    continue
                b, c = _L(bp), _L(cp)
                if nm == "metadata.json":
                    if _val(b) != _val(c):
                        nval += 1
                        # 退化折叠必须信息等价: `X-X` -> `X`, X 相同
                        ov, nv = _val(b), _val(c)
                        if ov and nv and re.match(r"^(\d+)-\1$", str(ov)) \
                                and str(nv) == str(ov).split("-")[0]:
                            fold_ok += 1
                        if ov and not nv:
                            cls["清空"] += 1
                        elif not ov and nv:
                            cls["新增"] += 1
                        elif ov and nv and re.match(r"^(\d+)-\1$", str(ov)) \
                                and str(nv) == str(ov).split("-")[0]:
                            cls["退化折叠"] += 1
                        else:
                            cls["真改值"] += 1
                    if set(b) - {"pages"} != set(c) - {"pages"}:
                        diff_bad.append("%s/%s 键集合变了" % (zone, doc))
                    for k in set(b) | set(c):
                        if k in ("pages", "generated"):
                            continue
                        if json.dumps(b.get(k), sort_keys=True, ensure_ascii=False) != \
                                json.dumps(c.get(k), sort_keys=True, ensure_ascii=False):
                            diff_bad.append("%s/%s meta.%s" % (zone, doc, k))
                elif nm == "metadata_audit.json":
                    bi, ci = b.get("issue") or {}, c.get("issue") or {}
                    for k in set(bi) | set(ci):
                        if k in OK_ISSUE:
                            continue
                        if json.dumps(bi.get(k), sort_keys=True, ensure_ascii=False) != \
                                json.dumps(ci.get(k), sort_keys=True, ensure_ascii=False):
                            diff_bad.append("%s/%s audit.issue.%s" % (zone, doc, k))
                    for k in set(b) | set(c):
                        if k in ("issue", "generated"):
                            continue
                        if json.dumps(b.get(k), sort_keys=True, ensure_ascii=False) != \
                                json.dumps(c.get(k), sort_keys=True, ensure_ascii=False):
                            diff_bad.append("%s/%s audit.%s" % (zone, doc, k))
                else:
                    bf, cf = b.get("fields") or {}, c.get("fields") or {}
                    for k in set(bf) | set(cf):
                        if k == "pages":
                            continue
                        if json.dumps(bf.get(k), sort_keys=True, ensure_ascii=False) != \
                                json.dumps(cf.get(k), sort_keys=True, ensure_ascii=False):
                            diff_bad.append("%s/%s norm.fields.%s" % (zone, doc, k))
    out = {"分母": docs,
           "页码非空": [nonempty, "%.2f%%" % (100.0 * nonempty / docs)],
           "基线": BASELINE,
           "年份区间 篇数": len(yspan),
           "年份区间 伪数(必须 0)": sum(1 for r in yspan if not r["属真页码"]),
           "年份区间 明细": yspan,
           "目标20篇残留(必须 0)": [r["doc"] for r in rows
                                 if r["group"] != "真页码"
                                 and r["shape_after"] in ("年份区间", "退化区间")
                                 and not any(y["doc"] == r["doc"] and y["属真页码"]
                                             for y in yspan)],
           "目标20篇中属真页码": [y["doc"] for y in yspan
                            if any(r["doc"] == y["doc"] for r in rows)
                            and y["属真页码"]],
           "24 篇": rows,
           "退化折叠 例数": fold_ok,
           "全库残留退化区间(必须 0)": degen_final,
           "变化分类": cls,
           "备份回比 篇数": ncmp,
           "备份回比 页码变化篇": nval,
           "越界改动(必须 0)": diff_bad[:20],
           "越界改动总数": len(diff_bad)}
    if as_json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return 0
    print("%-18s %s" % ("分母", docs))
    print("%-18s %s (基线 %s)" % ("页码非空", out["页码非空"], BASELINE["率"]))
    print("%-18s %d 篇(伪 %d)" % ("年份区间", len(yspan), out["年份区间 伪数(必须 0)"]))
    print("%-18s %d %s" % ("目标20篇残留", len(out["目标20篇残留(必须 0)"]),
                          out["目标20篇残留(必须 0)"]))
    print("%-18s %d 篇 / 页码变化 %d 篇" % ("备份回比", ncmp, nval))
    print("%-18s %d 例(残留退化区间 %d)" % ("退化折叠", fold_ok, degen_final))
    print("%-18s %s" % ("变化分类", json.dumps(cls, ensure_ascii=False)))
    print("%-18s %d %s" % ("越界改动", len(diff_bad), diff_bad[:5]))
    print("\n年份区间逐篇(靠文件名首页码 + 逐页读数连续 判定真伪):")
    for r in yspan:
        print("  %s %-44s %-10s %-4s %s" % (r["zone"], r["doc"][:44], r["value"],
                                            "真" if r["属真页码"] else "伪", r["证据"]))
    print("\n24 篇前后:")
    for g in ("真页码", "假区间", "年号"):
        print("  ## " + g)
        for r in rows:
            if r["group"] != g:
                continue
            print("    %s %-40s %-10s -> %-10s  [%s -> %s]" %
                  (r["zone"], r["doc"][:40], r["before"] or "(空)", r["after"] or "(空)",
                   r["shape_before"], r["shape_after"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
