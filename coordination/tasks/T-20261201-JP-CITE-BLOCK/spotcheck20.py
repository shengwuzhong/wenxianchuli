# -*- coding: utf-8 -*-
"""T-20261201-JP-CITE-BLOCK: 改造前后对照表(工单 §4.3 要求 20 篇)。

样本池 = 本任务补出 citation_spans 的篇(双空池里补跑的), 按 (区, doc) 排序后等距取 20 篇。
每篇给: references 条数 / 改造前 span 数(池定义=0) / 改造后 span 数 / 抽到的引文前 3 条
(引用原文 + 所在句), 供逐条判定「是不是真引文」。

用法: python spotcheck20.py → 写 spotcheck20.md 与 spotcheck20.json
"""
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, WT)


def _L(p):
    with io.open(p, encoding="utf-8-sig") as f:
        return json.load(f)


# 人工逐篇判定(2026-12-01: 对照 span 原句 + linked_refs 得出; 口径见 handoff.md §4)
JUDGE = {
    "00011_jacc_51_0_51_0_133": "真引文：`^{2)}` 数字式脚注引文，linked=1",
    "00484_jsee_64_4_64_4_53": "真引文：`^{4}`，linked=1",
    "00596_plastos_5_58_5_672": "真引文：「確認されている ^{12}ので」落在正文句末",
    "00886_jpstj_66_1_66_28": "真引文：`^{1-4}`（区间只取首末 1/4，2、3 未展开 → 已知局限，不影响判定）",
    "01309_msjmag_33_6_2_33_0908MC0003": "真引文：`^{7}`，图注句末",
    "01612_jsmtmr_34_0_34_16": "真引文：`^{1}`/`^{2}` 同一句两处引用",
    "01698_jsee_58_3_58_3_3_28": "真引文：「TOEIC運営委員会 ^{1} が公表」/「調査した ^{3}。」",
    "01766_jat_31_1_31_ED248": "真引文：「Higo et al. ^{5} presented」",
    "02296_bpb_44_7_44_b20-00959": "真引文：「MMP-2 ^{10} and MMP-9 ^{11}」",
    "29_3_29_330": "真引文：`^{1)}`，唯一 ref 对号成功",
    "00273_butsuri_70_5_70_KJ00009930269": "真引文；同一句被切块后重复出 2 条（都指 ref1），记为去重缺口",
    "00406_kagakutoseibutsu_61_5_61_610506": "真引文：`^{15}`（refs 60 条，对号成功）",
    "00658_haigan_47_4_47_4_327": "真引文：`^{3,5,9}` 展开为 3/5/9，另 `^{10}` 独立",
    "01061_johokanri_55_10_55_705": "真引文：`^{3}`",
    "01162_ikakikaigaku_75_10_75_KJ00003953671": "真引文：`^{1,2)}` 落在 BSC 定义句末",
    "01485_pscjspe_2006S_0_2006S_0_511": "真引文：`^{1}`，refs 仅 1 条",
    "01980_gee_64_9_64_1557": "真引文：`^{18}`",
    "02589_naika_110_5_110_996": "真引文：「報告している ^{3}。」",
    "00124_jsmermd_2016_0_2016_2A2-03a5": "真引文：`[1]`/`[2]` 方括号型，落在句末",
    "01220_pscjspe_2022S_0_2022S_276": "真引文：「…ゴーストイメージング(GI)がある[1]．」",
}

# 被挡掉的 6 篇逐篇成因(2026-12-01 用 diag_zero.py 看块原文核对)
ZERO_REASON = {
    "00485_gee_53_8_53_8_2036": "作者行：`前川 透 ^{1} 島田隆男 ^{2}`（形态②命中）",
    "00577_jssdj_55_2_55_KJ00005019714": "单位指数：`(kg/m ^{3})`、`(m ^{2})`，所在句命中 _MATH_SENT",
    "02323_tjsass_60_2_60_T-16-26": "公式句：唯一候选在含公式的句内，_MATH_SENT 跳过",
    "00635_railwayengineering_28_1_28_21": "作者行+机构：`小原 優輝 ^{1}・鍋島 康之 ^{2} 1学生会員 明石工業高等専門学校…`",
    "00945_jsmecmd_2011.24_0_2011.24_532": "公式：Navier-Stokes `\\frac{\\partial u_{i}}{\\partial x_{i}}=0` 的 `^{2}` 是指数",
    "01381_pscjspe_2017A_0_2017A_733": "公式句：唯一候选在含 `^{2}` 的公式句内，_MATH_SENT 跳过",
}


def main():
    runs = [_L_line for _L_line in
            (json.loads(l) for l in io.open(os.path.join(HERE, "backfill_runs.jsonl"),
                                            encoding="utf-8") if l.strip())]
    filled = []
    for r in runs:
        for x in r.get("rows") or []:
            if x["st"] == "filled" and x not in filled:
                filled.append(x)
    # 只留**最终仍非空**的篇进对照表: 过滤器收紧后有几篇重算回 0(不是"补出"而是"挡掉"),
    # 它们单列一张表说明理由, 混在主表里会让「改造后 span」出现 0 而无法判定。
    keep, zeroed = [], []
    for x in filled:
        base = "out" if x["zone"] == "A" else os.path.join("zones", "zone_b", "out")
        m = _L(os.path.join(WT, base, x["doc"], "metadata.json"))
        (keep if (m.get("citation_spans") or []) else zeroed).append(x)
    print("补出 span 的篇: %d (最终非空 %d / 重算回 0 %d)"
          % (len(filled), len(keep), len(zeroed)))
    step = max(1, len(keep) // 20)
    sample = keep[::step][:20]
    out = []
    for x in sample:
        base = "out" if x["zone"] == "A" else os.path.join("zones", "zone_b", "out")
        m = _L(os.path.join(WT, base, x["doc"], "metadata.json"))
        sp = m.get("citation_spans") or []
        out.append({
            "zone": x["zone"], "doc": x["doc"],
            "n_refs": len(m.get("references") or []),
            "before": 0, "after": len(sp),
            "spans": [{"text": s.get("citation_text"), "conf": s.get("confidence"),
                       "linked": len(s.get("linked_refs") or []),
                       "sent": (s.get("sentence") or "")[:110]} for s in sp[:3]]})
    lines = ["# T-20261201-JP-CITE-BLOCK 改造前后对照（20 篇等距抽样）", "",
             "样本池 = 本任务补出 `citation_spans` 且**最终仍非空**的 %d 篇；按 (区, doc) 排序每 %d 篇取 1 篇。"
             % (len(keep), step),
             "（另 %d 篇补跑后重算回 0，单列在文末「被过滤器挡掉的篇」，它们不是本任务的收益。）"
             % len(zeroed), "",
             "| # | 区 | 文档 | refs | 改造前 span | 改造后 span | 抽到的引文（前 3 条） | 判定 |",
             "|---|---|---|---|---|---|---|---|"]
    for i, x in enumerate(out, 1):
        cells = []
        for s in x["spans"]:
            cells.append("`%s`(%s,linked=%d) ← %s" %
                         (s["text"], s["conf"], s["linked"], s["sent"].replace("|", "\\|")))
        lines.append("| %d | %s | `%s` | %d | 0 | %d | %s | %s |" %
                     (i, x["zone"], x["doc"], x["n_refs"], x["after"],
                      "<br>".join(cells) or "—", JUDGE.get(x["doc"], "")))
    # 被挡掉的篇: 给 audit.cspan 的闸门数字, 让人能一眼看出是"没候选"还是"闸门关"
    zrows = []
    for x in zeroed:
        base = "out" if x["zone"] == "A" else os.path.join("zones", "zone_b", "out")
        m = _L(os.path.join(WT, base, x["doc"], "metadata.json"))
        ap = os.path.join(WT, base, x["doc"], "metadata_audit.json")
        cv = (_L(ap).get("cspan") or {}) if os.path.isfile(ap) else {}
        nm = cv.get("num_mode") or {}
        zrows.append((x["zone"], x["doc"], len(m.get("references") or []), nm))
    if zrows:
        lines += ["", "## 被过滤器挡掉的篇（补跑后重算回 0，不计入收益）", "",
                  "| 区 | 文档 | refs | n_num | n_sup | n_fn | sup_on | max_num | 挡住原因 |",
                  "|---|---|---|---|---|---|---|---|---|"]
        for zone, doc, nr, nm in zrows:
            reason = ZERO_REASON.get(doc)
            if not reason:
                if not (nm.get("sup_on") or nm.get("num_on")):
                    reason = "闸门未开(有脚注候选或无候选)"
                elif not nm.get("max_num"):
                    reason = "文献表无编号(max_num=0) → 数字/上标无对号目标"
                else:
                    reason = "候选全被作者块/公式句过滤"
            lines.append("| %s | `%s` | %d | %s | %s | %s | %s | %s | %s |" %
                         (zone, doc, nr, nm.get("n_num"), nm.get("n_sup"),
                          nm.get("n_fn"), nm.get("sup_on"), nm.get("max_num"), reason))
    if zrows:
        lines += ["", "判定：6 篇补跑后重算回 0 **全部正确**（逐块核过，见 `diag_zero.py`）。"
                      "00485/00635 是作者行上标（机构序号），00577/00945/01381/02323 是公式或单位指数"
                      "（`kg/m^{3}`、`m^{2}`、`\\frac{\\partial u_{i}}{\\partial x_{i}}`）——"
                      "后者是初版误报，正是本轮 `_MATH_SENT` 要挡的东西，挡掉后这两篇的 span 从" \
                      "「有 1 条噪声」回到 0。"]
    with io.open(os.path.join(HERE, "spotcheck20.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    json.dump(out, io.open(os.path.join(HERE, "spotcheck20.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print("已写 spotcheck20.md / .json")
    for i, x in enumerate(out, 1):
        print("%2d %s %-44s refs=%-3d after=%d" % (i, x["zone"], x["doc"][:44], x["n_refs"], x["after"]))
        for s in x["spans"][:2]:
            print("     %-10s %-8s %s" % (s["text"], s["conf"], s["sent"][:70]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
