# -*- coding: utf-8 -*-
"""T-20261207-REF-ZERO-19: 生成最终交付 CSV（19 篇逐篇判定）。

判定来源：probe.py（隔离重抽，确认现码仍 0）、dump.py（块级取证）、
classify.py（候选行与条目头统计）、gold 对照（eval16_gold.json）。
人工判定表 VERDICTS 由我（WorkBuddy）逐篇核对原文块后填写，
数值列（pages/refs_gold/cand/ay_ok/ay_bad/max_block）一律现算，不手填。
"""
import csv
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, ROOT)

from metapy import refs as R  # noqa: E402
from metapy.common import YEAR_RE  # noqa: E402

TARGETS = os.path.join(ROOT, "coordination", "eval", "tasks_inputs", "refs_zero_targets.csv")
GOLD = os.path.join(ROOT, "coordination", "eval", "eval16_gold.json")
OUT = os.path.join(ROOT, "coordination", "eval", "ref_zero_19_review.csv")

RE_HEAD = re.compile(u"^(?:参\\s*考\\s*文\\s*[献獻]|引\\s*用\\s*文\\s*[献獻]|文\\s*[献獻]|"
                     u"References?|REFERENCES|Bibliography|Literatures?)\\s*[:：]?\\s*$")
HINT = re.compile(u"誌|學會|学会|研究所|出版|書店|書房|Press|Journal|Vol\\.|pp?\\.|頁|편|호|권|"
                  u"pp?\\s|University|Springer|Wiley|Elsevier|doi|DOI|https?://|Phys\\.|J\\.|Bull\\.|"
                  u"Proc\\.|Rev\\.|Res\\.|Sci\\.|Bot\\.")

# 逐篇判定（class / 失败点 / 20 字上下文 / 证据块），数值列现算
V = {
 "00046_nisshoshi_105_4_105_4_494": dict(
   cls="规则漏抽·阅读序+编号混排",
   gate="条目头 `12）Okaz…` 落在 3989 字正文块之后；style 判 authoryear → 整块 1 条 → 无编号闸(_ay_head)拒",
   ctx="…tures in 27 patients with autoimmune pancreatitis. Gastrointest Endosc 55 ; 494―499 : 2002 ⏎ 12）Okaz…",
   blk="p7 u6_2/u6_3/u6_4 · p8 u7_2/u7_3",
   fix="版面/阅读序（Integrator 侧 merge_out 阅读序） + 文献区起点（in_ref 把正文块并入）"),
 "00048_jpsgaiyo_62.2.4_0_62.2.4_743_2": dict(
   cls="规则漏抽·无标题[n]小表",
   gate="4 个摘要各自文末 `[1]`-`[3]` 小表；in_ref=False 且 _noheader_ref_pages 的 _REF_TAIL_HINT 不认 Phys. Rev. Lett./JPSJ 缩写刊名 → 兜底不触发",
   ctx="[1] H. Hegger. et al. Phys. Rev. Lett. 84, 4986 (2000) ⏎ [2] H. Shishido. et al. JPSJ.71.162-173(2002)",
   blk="p1 u0_9 / u0_10 / u0_30",
   fix="规则：_REF_TAIL_HINT 补缩写刊名 + 允许「单摘要 2-3 条」触发；或承认 multi_abstract 口径另算"),
 "00067_shogakushodoshi_2024_34_2024_1": dict(
   cls="规则漏抽·标题词表缺项",
   gate="文献区标题是「【先行研究書誌】」，不在 REF_HEAD；in_ref=False；另：3 条条目年份用漢数字（二〇二一/一九七六），YEAR_RE 只认 ASCII",
   ctx="【先行研究書誌】 ⏎ 大柴清圓『校注古今文字讚・空海大師が請来した1200年前の最新フォント』（二〇二一年）",
   blk="p14 u13_16（标题）+ u13_13/u13_14/u13_15（3 条）",
   fix="规则：REF_HEAD 补「書誌/文献目録/先行研究」并剥【】；年份解析补漢数字（二〇二一）"),
 "00165_jjsre_32_5_32_KJ00006628872": dict(
   cls="规则漏抽·文献紹介体裁",
   gate="「外国文献紹介」体裁：每条=1 行引文 + 大段评述，无文献区标题；引文块以 `Cooper JD, …` 起头、年份在行内",
   ctx="Cooper JD, Trulock EP, Triantafillou AN, et al. Bilateral pneumectomy (volume reduction) for chronic…",
   blk="p1 u0_5 / u0_7 / u0_9",
   fix="规则：体裁特例（文献紹介/書評），按「引文行」抽而不是按文献区抽"),
 "00563_ibk_66_3_66_1115": dict(
   cls="规则漏抽·裸点号年份条目头",
   gate="Bibliography 单块 2581 字 14 行；条目头 `Conze, E[dward], trans. 1975.` 既无 `(1975)` 也无 `, 1975` → AY_HEAD 零命中 → 整块 1 条 → 无编号闸拒",
   ctx="Conze, E[dward], trans. 1975. The Large Sutra on Perfect Wisdom with the Division of the Abhisamayāl…",
   blk="p7 u6_1（标题）+ u6_2（2581 字/14 行）",
   fix="规则（最高优先）：AY_HEAD 增「姓 首字母缩写. 年.」裸点号式"),
 "00593_itewac_2011_0_2011_3_4": dict(
   cls="规则漏抽·Table 块",
   gate="文献在一个 Table 块（HTML `<table>` 包住 `[1][2]` 两条），CONTENT_TYPES 不含 Table → 整块不收",
   ctx="<table><tr><td>[1] 西本友成ほか:“ダウンローダブル CAS の開発”,映情学技報,Vol.32,No.42,pp.5-8(2008)</td></tr></table>",
   blk="p1 u0_14（Table）· 标题 u0_17/u0_18「文 献」「文獻」",
   fix="规则：文献区内的 Table 块按 <td>/换行拆条目入库"),
 "00881_ijwss_19_0_19_6": dict(
   cls="规则漏抽·裸点号年份条目头",
   gate="References 单块 1932 字 11 行；`Boyer R.F. 2006.` 式 → AY_HEAD 零命中 → 整块 1 条",
   ctx="Boyer R.F. 2006. Biochemistry laboratory: modern theories and techniques. San Francisco, USA. Pearson…",
   blk="p7 u6_2（标题）+ u6_3（1932 字/11 行）",
   fix="规则：同上（AY_HEAD 裸点号年份）"),
 "01110_apg_69_2_69_201722": dict(
   cls="规则漏抽·裸点号年份条目头",
   gate="无文献标题；`Carr, C. E. 1935.` / `Ong, P. T. 2015.` 式 → AY_HEAD 零命中，且兜底要求 3 行连续（本页只有 2 块）",
   ctx="Carr, C. E. 1935. Two collections of orchids from British North Borneo, Part 1. Gardens’ Bulletin…",
   blk="p3 u2_5 / u2_6",
   fix="规则：同上 + 兜底 need 阈值对短文（<=3 页）降到 2"),
 "01297_jsapmeeting_2013.2_0_2013.2_3982": dict(
   cls="口径·已抽到但落在 footnote_refs",
   gate="文献在 Footnote 块 u0_9（`1) K. Watanabe …; K. Hara …`）；references 只收 in_ref 区 → 0，而 footnote_refs=4 与 gold 4 完全对上",
   ctx="1) K. Watanabe et al, Nature Photon. 3, 591 (2009); K. Hara et al, phys. stat. sol. (c) 8,2509 (2011",
   blk="p1 u0_9（Footnote）· footnote_refs=4",
   fix="指标口径：references 与 footnote_refs 合并口径（或 gold 侧声明只算 references）"),
 "01532_jin_125_0_125_KJ00007563162": dict(
   cls="规则漏抽·阅读序错乱",
   gate="「参考文献」头 u5_12 之后插进「5. 実験と考察」u5_14，条目 u5_13 被排到节后；第 2 条与 NII 水印粘成 `NII-Electronic Library Service Extraction of …`（p7 u6_4）",
   ctx="(1) Y. Zhong, K. Karu and A. K. Jain: Location Text in Complex Color Images, Proceedings of the Third…",
   blk="p6 u5_12→u5_13 · p7 u6_4",
   fix="版面（阅读序）+ 规则（水印剥离）"),
 "01550_jjapbot_88_1_88_88_1_10410": dict(
   cls="规则漏抽·裸点号年份条目头",
   gate="References 块 2664 字 18 行 + 2367 字 16 行；`Backer C. A. and Bakhuizen van den Brink Jr. R. C. 1963.` 式 → AY_HEAD 零命中",
   ctx="Backer C. A. and Bakhuizen van den Brink Jr. R. C. 1963. Flora of Java 1. Papilionaceae, pp. 565–645",
   blk="p8 u7_7（标题）+ u7_8 · u7_4",
   fix="规则：同上"),
 "01716_sanyor_21_0_21_KJ00009782639": dict(
   cls="规则漏抽·水印粘连整块丢",
   gate="唯一文献块首行是 `NII-Electronic Library Service Clément, R. and B. G. Kruidenier (1983)`；块级 cleaning 判 running 行后整块丢弃（blocks=0）",
   ctx="NII-Electronic Library Service Clément, R. and B. G. Kruidenier (1983) Orientations in Second Language…",
   blk="p15 u14_3（标题 References:）+ u14_4（1407 字/16 行，被丢）",
   fix="规则（最高优先）：块首水印前缀剥离后再判 running（不是整块丢）"),
 "01979_tak_46_4_46_KJ00005709359": dict(
   cls="规则漏抽·水印+裸点号年份",
   gate="参考文献块 2204 字 30 行，首行 `NII-Electronic Library Service Blaschke, T.; and Hay, G.J. 2001.`：水印前缀 + 裸点号年份，双重不认",
   ctx="NII-Electronic Library Service Blaschke, T.; and Hay, G.J. 2001. Object-oriented Image Analysis and…",
   blk="p15 u14_2（标题）+ u14_3（2204 字/30 行）",
   fix="规则：水印剥离 + AY_HEAD 裸点号年份"),
 "02096_chikusan_82_2_82_2_147": dict(
   cls="规则漏抽·裸点号年份条目头",
   gate="「文 献」后条目 `Andersson K, Schaub A, … 1997.` 式，块 2675 字/11 行、2324 字/11 行粘成 1 条",
   ctx="Andersson K, Schaub A, Andersson K, Lundstrom K, Thomke S, Hansson I. 1997. The effects of feeding…",
   blk="p5 u4_7（标题）+ u4_9…u4_14 · p6 u5_1/u5_2",
   fix="规则：同上"),
 "02138_faruawpsj_57_8_57_777": dict(
   cls="规则漏抽·脚注式引文无标题",
   gate="单页トピックス；`2) Freerks L. et al., Eur. J. Pharm. Biopharm., 156, 11–19 (2020).` 混在正文 Text 块 u0_11 内，无文献区",
   ctx="2) Freerks L. et al., Eur. J. Pharm. Biopharm., 156, 11–19 (2020).",
   blk="p1 u0_11（正文块内尾行）",
   fix="规则：正文块尾部的 `n) 著者…年` 行单独切出入库"),
 "02311_jpsgaiyo_65.1.3_0_65.1.3_608_1": dict(
   cls="口径·已抽到但落在 footnote_refs",
   gate="multi_abstract 单页；references=0 但 footnote_refs=1，与 gold 1 对上",
   ctx="(footnote_refs=1，正文脚注形态)",
   blk="p1 · footnote_refs=1",
   fix="指标口径：references+footnote_refs 合并"),
 "02340_pjsai_JSAI2021_0_JSAI2021_3G4GS2i02": dict(
   cls="规则漏抽·[标签 两位年] 式",
   gate="`[blender.org 21]` / `[FaceBookAI 21]` 6 行，年份只有两位且带方括号标签；AY_HEAD 要 (19|20)xx → 零命中",
   ctx="[blender.org 21] blender.org, : Blender 公式サイト (2021), https://www.blender.org/ ⏎ [FaceBookAI 21] …",
   blk="p4 u3_4（标题）+ u3_5（883 字/6 行）",
   fix="规则：bracketed 风格识别 `[标签 YY]`（两位年 + 域名/机构标签）"),
 "126_3_126_3_345": dict(
   cls="规则漏抽·编号条目混在正文块",
   gate="条目 `（1） 寺田夏樹：「デジタル ATC」…` 与「むすび」正文、受付日期同块；in_ref 起点落到 p8（著者紹介页）",
   ctx="（1） 寺田夏樹：「デジタル ATC」,日本鉄道電気技術協会,鉄道と電気技術,Vol.9, No.7, pp.16–17",
   blk="p7 u6_* （与正文同块）· in_ref 误标 p8",
   fix="版面（in_ref 起点）+ 规则（编号条目从正文块切出）"),
 "00419_jshwr_17_0_17_0_42": dict(
   cls="规则漏抽·标题与条目同块",
   gate="Footnote 块 `【参考文献】日経 BP コンサルティング，2003: …` —— 标题与条目同块，REF_HEAD 要求标题独占行",
   ctx="【参考文献】日経 BP コンサルティング，2003: 自治体サイトユーザビリティ調査 2003，http://…",
   blk="p2 u1_9（Footnote）",
   fix="规则：标题前缀 `【参考文献】` 允许同行带条目（切出标题后余下即条目）"),
}


def load(doc, zone):
    for base in (os.path.join(ROOT, "out"), os.path.join(ROOT, "zones", "zone_b", "out")):
        d = os.path.join(base, doc)
        if os.path.isdir(os.path.join(d, "unified")):
            udir = os.path.join(d, "unified")
            pages = sorted(int(m.group(1)) for m in
                           (re.match(r"page_(\d+)\.json$", n) for n in os.listdir(udir)) if m)
            pdata = {p: json.load(io.open(os.path.join(udir, "page_%d.json" % p), encoding="utf-8")) for p in pages}
            meta = {}
            mp = os.path.join(d, "metadata.json")
            if os.path.isfile(mp):
                meta = json.load(io.open(mp, encoding="utf-8"))
            return pages, pdata, meta
    return [], {}, {}


def region(pdata, pages):
    ref = [p for p in pages if pdata[p].get("in_ref")]
    if ref:
        return ref, "in_ref"
    last = None
    for p in pages:
        for u in pdata[p]["unified"]:
            if u["type"] not in ("Section-header", "Page-header", "Text"):
                continue
            first = re.sub(u"^[#>*\\-\\s　]+", "", (u["main_text"] or "").split("\n")[0]).strip()
            if RE_HEAD.match(first):
                last = p
    if last is not None:
        return list(range(last, max(pages) + 1)), "标题兜底"
    fb = R._noheader_ref_pages(pdata, pages)
    return (fb, "著录行兜底") if fb else ([], "无")


def main():
    gold = {d["doc"]: d for d in json.load(io.open(GOLD, encoding="utf-8"))["docs"]}
    rows = []
    for r in csv.DictReader(io.open(TARGETS, encoding="utf-8-sig")):
        doc, zone = r["doc"].strip(), r["zone"].strip()
        pages, pdata, meta = load(doc, zone)
        reg, src = region(pdata, pages)
        texts = [(p, u["uid"], (u["main_text"] or "").strip()) for p in reg for u in pdata[p]["unified"]
                 if u["type"] in ("Text", "Footnote", "List-item") and (u["main_text"] or "").strip()]
        if not texts:   # 无文献区: 退到末 3 页（<=3 页文档即全篇）扫候选行，避免数值列显示 0 误导
            scan_pages = pages if len(pages) <= 3 else pages[-3:]
            texts = [(p, u["uid"], (u["main_text"] or "").strip()) for p in scan_pages
                     for u in pdata[p]["unified"]
                     if u["type"] in ("Text", "Footnote", "List-item") and (u["main_text"] or "").strip()]
        ok = bad = 0
        for _, _, t in texts:
            for ln in t.split("\n"):
                ln = ln.strip()
                if len(ln) >= 20 and YEAR_RE.search(ln) and HINT.search(ln):
                    if R._ay_head(ln):
                        ok += 1
                    else:
                        bad += 1
        g = gold.get(doc, {})
        v = V[doc]
        rows.append({
            "doc": doc, "zone": zone, "pages": len(pages),
            "refs_now": len(meta.get("references") or []),
            "refs_gold": len(g.get("references") or []),
            "footnote_refs": len(meta.get("footnote_refs") or []) if isinstance(meta.get("footnote_refs"), list) else "",
            "doc_type": g.get("document_type", ""),
            "ref_region": ";".join("p%d" % (p + 1) for p in reg) or "无",
            "region_src": src, "cand_lines": ok + bad, "ay_head_ok": ok, "ay_head_bad": bad,
            "max_block_chars": max([len(t) for _, _, t in texts], default=0),
            "verdict_class": v["cls"], "fail_gate": v["gate"],
            "evidence_20": v["ctx"], "evidence_block": v["blk"], "fix_suggestion": v["fix"],
        })
    cols = ["doc", "zone", "doc_type", "pages", "refs_gold", "refs_now", "footnote_refs",
            "ref_region", "region_src", "cand_lines", "ay_head_ok", "ay_head_bad", "max_block_chars",
            "verdict_class", "fail_gate", "evidence_20", "evidence_block", "fix_suggestion"]
    with io.open(OUT, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for x in rows:
            w.writerow(x)
    from collections import Counter
    c = Counter(x["verdict_class"] for x in rows)
    print("wrote", OUT, len(rows))
    for k, n in c.most_common():
        print("  %-30s %d" % (k, n))
    print("gold 合计 %d 条, 现抽 %d 条, footnote_refs %d 条" % (
        sum(x["refs_gold"] for x in rows), sum(x["refs_now"] for x in rows),
        sum(x["footnote_refs"] for x in rows if isinstance(x["footnote_refs"], int))))


if __name__ == "__main__":
    main()
