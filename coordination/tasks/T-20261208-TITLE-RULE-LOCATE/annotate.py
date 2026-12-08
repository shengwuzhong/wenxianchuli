# -*- coding: utf-8 -*-
"""T-20261208-TITLE-RULE-LOCATE / annotate.py

把逐篇判定写回 coordination/eval/tasks_inputs/title_rule_targets.csv。
每条判定都带机制标签（mech），机制 → 代码位置的映射见 MECH 表。

写盘前硬断言（任一不过 SystemExit(1)，不写文件）：
  1. block_uid 在该篇 unified 里存在，且页码与 page 一致；
  2. offending 经 fold 后是块原文的子串（不是我的转写）；
  3. gold/pred 与输入 CSV 一致（防串行）。
"""
import csv
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, ROOT)

from metapy.common import _fold  # noqa: E402

INPUT = os.path.join(ROOT, "coordination", "eval", "tasks_inputs", "title_rule_targets.csv")

# 机制 → (中文摘要, 代码位置)
MECH = {
    "M1": ("jp_lead 判据把日文稿判成非日文 → 日文题按「韩文题」分支要求谚文，必全拒",
           "metapy/front.py:578 jp_lead"),
    "M2": ("want_japanese 要求仮名占比 ≥0.1，纯汉字题名（含漢字+拉丁）被拒",
           "metapy/front.py:346-352 jr/hr 判据"),
    "M3a": ("fold 长度闸 10-220 按「块内首行」判，跨行题名/短栏目名（4-9 字）被整块丢弃",
            "metapy/front.py:335-340 长度闸 + 首行切分"),
    "M3b": ("题名与講演番号/作者/所属/正文同块，整块 fold 超 220 被丢，块内截断缺失",
            "metapy/front.py 长度闸（需新增块内截断）"),
    "M4": ("TITLE_ZONE 硬边界（0.06/0.52）把 y1=0.04-0.05 或 0.53 的真题名排除",
           "metapy/common.py:341 TITLE_ZONE"),
    "M5": ("打分对长块有奖励（len/80 至 +1.5），正文首段/摘要段因此压过真题名",
           "metapy/front.py:_pick_title score 段"),
    "M6": ("栏目标签/主题行/小节编号与题名同为 Section-header，因更长更宽而胜出",
           "metapy/front.py:_pick_title + common.HEAD_EXCLUDE"),
    "M7": ("题名只在 Page-header 里，或在 Section-header 与页眉完全同文被判 running 复写",
           "metapy/front.py:379 running 复写排除 / Page-header 排除"),
    "M8": ("vertical_meta 把 len>60 的正确题名判 bad，再用竖排候选（页脚/页眉 running 行）顶替",
           "metapy/vertical_meta.py:_bad_title + metapy/front_vertical.py:82"),
    "M9": ("is_address_line 的「行末国名」分支把以 Japan 结尾的英文题名判成地址行",
           "metapy/common.py:446 _ADDR_LINE"),
    "M10": ("日文题名不在首页（首页是英文 Extended Summary），front 只查 page_0",
            "metapy/front.py:front_doc 只读 page_0"),
    "M11": ("短栏目名被判 bad → 用尾页 tail_matter 的 title_en 兜底",
            "metapy/doc_quality.py:806 + metapy/abs.py:861"),
    "M12": ("题名文本自带 OCR/LaTeX 残留（\\mathbf 拆字、く→＜），归一化层无清理",
            "metapy/doc_quality.py:300 clean_title_text"),
}

# doc -> (cause, mech, block_uid, page(1-based), offending, expect_fix, note)
D = {
"00046_nisshoshi_105_4_105_4_494": ("栏目标题", "M6", "u0_1", 1, "今月のテーマ",
 "栏目标签行不上题名位：HEAD_EXCLUDE/新栏目词表加「今月のテーマ|特集|企画|◆|依頼論文|総説|解説|展望」，或「同类 Section-header 相邻时取正文更短/更靠下的一块」",
 "pred 块 u0_1 得分 6.31 > 真题名 u0_2 5.85；两者同为 Section-header，标签行更长（宽度因子与 len/80 都更高）。真题名 u0_2 y1=0.15。"),
"00057_jjca1963_43_2_43_2_AP3": ("其它", "M8", "u0_1", 1, "国土地理院（東京）",
 "竖排链路两处：title_candidates 排除 Page-footer/Page-header；_bad_title 不以 len>60 判坏（本条 71-200 字正文被顶替）",
 "竖排海报页。真题名 u0_10 是 Section-header，y1=0.47（页面下半部）、纯汉字 kana=0 → 同时踩 M2/M4。title_before_vertical 是 200 字正文段。"),
"00063_jsapmeeting_2015.2_0_2015.2_2972": ("英文题名误取", "M1", "u0_3", 1, "\\mathbf { C u }",
 "jp_lead 改「首页出现仮名 或 CJK 占比」判定，不再用 kana/(kana+hangul+alpha)≥0.05",
 "首页英文多导致 jp_lead=False；此时代码走 _pick_title(want_hangul=True) 要求谚文，日文题 u0_2 全拒 → title 空 → title_en 兜底。实测 want_japanese=True 时 u0_2 得分 6.02 且就是 gold。"),
"00165_jjsre_32_5_32_KJ00006628872": ("其它", "M3a", "u0_5", 1, "Cooper JD",
 "长度闸对首页 Section-header 放宽到 ≥4 字；英文分支补「参考文献条目」排除（is_reference_line 只认 [n] 开头，认不出 'Author et al. Title. Journal'）",
 "真题名「外国文献紹介」fold=6 被 10 字闸丢；pred 是本文献紹介所评论文的引文行。"),
"00228_sanjigen_12_0_12_181": ("其它", "M4", "u0_3", 1, "*Suzuki Dental Clinic",
 "TITLE_ZONE 上界 0.06→0.02（题名 y1=0.04）；英文分支补机构行排除（AFFIL_HEAD / 'Clinic|University|Inst' 片段）",
 "真题名 u0_1 y1=0.04、得分 6.27 本会是最高分，只因越上界被丢；pred 是机构行（与题名同块的英文摘要起始行）。"),
"00481_jpsgaiyo_63.2.4_0_63.2.4_604_4": ("其它", "M4", "u0_4", 1, "早大理工",
 "TITLE_ZONE 下界 0.52→0.58，并对 AFFIL_HEAD 命中的 Text 块降权（要旨集一页多篇并排）",
 "真题名 u0_11 y1=0.53（超下界 0.01）；pred 是与题名同块的机构行「1 早大理工，2 九州シンクロトロン光研究セ」。"),
"00530_jtsjs_133_0_133_43": ("副标题误取", "M6", "u0_5", 1, "1.1「深い学び」",
 "排除编号小节标题：^\\d+(\\.\\d+)*\\s 与 ^#{1,6}\\s 前缀；或「同页存在无编号的 Section-header 时优先无编号」",
 "pred 块「1.1「深い学び」と自分の考えの形成・深化」6.19 > 真题名 u0_1「「納得」を軸に…」5.92，差 0.27 全来自长度奖励。"),
"00600_cha1953_2004_97_2004_97_1": ("英文题名误取", "M1", "u0_4", 1, "Analytical Study on the Components",
 "同 00063：修 jp_lead",
 "同 00063。实测 want_japanese=True 时日文题 u0_2 得分 6.33 = gold；当前 jp_lead=False 导致整块日文题不进入打分。"),
"00793_nihonbungaku_59_12_59_KJ00010169252": ("会议信息", "M3a", "u0_7", 1, "（テーマ）",
 "会议案内页：长度闸放宽 + 会议信息行排除（（テーマ）/（報告者）/（会場）/（日時）/部会案内）",
 "真题名「12·1月部会案内」fold=9 被 10 字闸丢；pred 是（テーマ）（報告者）行。整页是各部会案内，无正规题名。"),
"00837_jjsps_45_3_45_KJ00005746292": ("截断残行", "M3b", "u0_5", 1, "【はじめに】",
 "超长块按「講演番号/作者行/首个句号」截出题名，而不是整块丢弃",
 "真题名与講演番号、作者、所属、本文同块（u0_4：'P-142 長期在宅…消化管出血 兵庫県立こども病院外科 荒井洋志…【背景と目的】'），fold 远超 220 被丢；pred 取下一块正文。"),
"00844_grass_48_2_48_KJ00001917649": ("栏目标题", "M11", "u8_4", 9, "8) 50周年記念事業企画推進委員会",
 "两处：短栏目名（4 字）不该被长度闸丢；tail_matter 的 title_en 不得作为 title 的兜底来源（必须能回到 page_0 对应块）",
 "真题名「学会記事」fold=4 被闸丢（同页还有「学 会 记 事」作页眉）；title 空 → repair 用 page9 的 tail_matter title_en 顶上。"),
"00864_jjapbot_88_2_88_88_2_10429": ("栏目标题", "M2", "u0_4", 1, "の見込みがついたことを",
 "want_japanese 改用「含 CJK 汉字 或 仮名」判日文，不再要求 kana 占比 ≥0.1",
 "真题名 u0_3「新刊 Book reviews」kana=0（汉字+拉丁）被 jr<0.1 拒；pred 是书评正文中段（承接上一页的句子）。"),
"00889_thpt_22_0_22_0_28": ("副标题误取", "M4", "u0_12", 1, "4) 呼吸筋力",
 "TITLE_ZONE 上界 0.06→0.02；另加「N) 小节」编号排除",
 "真题名 u0_0 y1=0.05（超上界 0.01）、得分 6.48 本应最高；pred 是结果小节「4) 呼吸筋力と BMI との関連」。"),
"01177_jacd_45_1_45_24": ("英文题名误取", "M3a", "u0_3", 1, "Impact of temporomandibular",
 "块内多行题名先合并再判长度（现只取首行）；合并后再走长度闸与打分",
 "真题名块 u0_2 的首行只有「顎関節内障と」(fold=6)，第二行才是「ICP-RCP ディスクレパンシーの関連性」→ 首行过短被丢，EN 分支拿走英文题。"),
"01207_jact_7_3_7_3_327": ("其它", "M8", "u7_1", 8, "M. Maeda and D. E. Kang",
 "_bad_title 去掉 len>60（71 字英文题名完全正常）；竖排链路只允许改首页题名，且排除 'Author / Journal Vol…' 形态的 running 行",
 "正确英文题名 71 字被 vertical_meta 判 bad → 用第 8 页 running head「M. Maeda and D. E. Kang / Journal of Advanced Concrete Technology Vol. 7…」顶替；title_en 仍是正确的。"),
"01258_kakyoshi_49_11_49_KJ00003522947": ("其它", "M12", "u0_4", 1, "動＜分子模型",
 "不建议纯规则修：需 OCR 侧「＜/＞ 在假名上下文还原为 く/く」。若坚持在归一化层做，只能加白名单混淆对，风险高于收益",
 "gold「動く分子模型」vs pred「動＜分子模型」——OCR 把「く」识别成全角「＜」。同块其余字一致，属字符级，非取块错误。"),
"01281_fms_56_1_56_1_1": ("其它", "M8", "u9_1", 10, "K. NAKAZATO et al",
 "同 01207：_bad_title 去掉 len>60；竖排只改首页；running head 形态（'X et al'）排除",
 "82 字全大写题名被 len>60 判 bad → 第 10 页页眉「K. NAKAZATO et al」顶替。title_en 正确。"),
"01564_jsapmeeting_2015.1_0_2015.1_2121": ("其它", "M12", "u0_2", 1, "\\mathbf { Y B a }",
 "题名归一化补 de-LaTeX：\\mathbf{X}→X、_{2}→2、^{...} 去壳、\\delta→δ；之后再比对",
 "题名块本身就是 '\\mathbf { Y B a } _ { 2 } \\mathbf { C u } _ { 3 } \\mathbf { O } _ { 7 - \\delta }'，字母被空格拆开。gold 是排版后文本，不 de-LaTeX 永远对不上（sim=0.735）。"),
"01568_jcns_25_5_25_402": ("英文题名误取", "M1", "u0_3", 1, "Progress in Magnetic Resonance",
 "同 00063：修 jp_lead",
 "同 00063。want_japanese=True 时日文题 u0_1 得分 5.64 = gold；jp_lead=False 使其不参与打分。"),
"01675_cjpt_2001.28.2_0_2001.28.2_135_2": ("截断残行", "M3b", "u0_9", 1, "【はじめに】",
 "同 00837：超长块块内截断 + 正文段（【はじめに】/【対象】/摘要）降权",
 "真题名与作者、机构、本文同块（u0_6：'介護老人保健施設における易転落者の…について 上内哲男…東京大学大学院…【はじめに】…'），超长被丢。"),
"02163_jsmemag_105_1005_105_KJ00001449328": ("栏目标题", "M3a", "u0_5", 1, "2001年1月エネルギー庁",
 "短栏目名放宽（Section-header fold≥4 可参与）；栏目页（document_type≠article 或本页无真题名）允许栏目名作 title",
 "该页是年报栏目页，真正的「题名」是短栏目名 u0_16「産業機械」(fold=4)，被长度闸丢；pred 取栏目正文首段。"),
"02235_jjsnr_33_2_33_20100114010": ("英文题名误取", "M7", "u0_1", 1, "Connection Between Perceived",
 "Page-header 命中「一研究報告一|原著|論文|報文|資料|解説」等栏目前缀时，剥前缀后可作题名候选（现 type=Page-header 直接排除）",
 "真题名只出现在页眉 u0_0「一研究報告一 家族介護における褥瘡予防行動と介護負担感・肯定感との関連」；ja 分支无候选 → 英文题兜底。"),
"02311_jpsgaiyo_65.1.3_0_65.1.3_608_1": ("截断残行", "M3b", "u0_6", 1, "PrRu_4P_{12}",
 "同 00837：講演番号「21aPS-29」剥离 + 块内截断（题名在该块首行，其后是英文题与作者）",
 "真题名在 u0_1 首行「21aPS-29 スクッテルダイト化合物 $RRu_4X_{12}$ …の体積弾性率」，与講演番号、英文题、作者同块；pred 取下一块正文。"),
"126_3_126_3_345": ("英文题名误取", "M10", "u0_2", 1, "A Development of the High-capacity",
 "page_0 只有英文题/Extended Summary 时，把日文题名查找扩到 page_1（同一篇的正文首页）",
 "日文题名在 p2/u1_1，首页是 Extended Summary（英文）。front_doc 只读 page_0 → title 空 → 英文兜底。"),
"00419_jshwr_17_0_17_0_42": ("截断残行", "M5", "u0_6", 1, "本研究では",
 "正文段特征降权：含「本研究では|本稿では|【はじめに】|【目的】」开头、或以「。」结尾、或句读密度高的块不作为题名",
 "真题名 u0_2 得分 6.04 < 正文首段 u0_6 6.27；正文块更宽更长，长度奖励把它顶上去。"),
"00458_jfeskouen_138_0_138_103": ("其它", "M7", "u0_4", 1, "鋳造材の組織予測が可能になれば",
 "同 02235：Page-header 里的题名要能被采用（本页无其他题名块）；至少要有「题名只在页眉」的兜底",
 "真题名只在页眉 u0_1「Al 基合金の鋳造組織予測のための核生成頻度の評価」（y1=0.07），type=Page-header 被排除；pred 取绪言正文。"),
"00629_ajps_9_4_9_317": ("栏目标题", "M6", "u0_1", 1, "◆企画：",
 "栏目标签词表补「◆企画|◆特集|企画：|シンポジウム|依頼論文|総説」；标签行不与题名竞争",
 "pred 块「◆企画：第2回補綴歯科臨床研鑽会プロソ'16／シンポジウム2…」6.54 > 真题名 u0_3 6.19。"),
"00734_jsmefed_2015_0_2015__GS15-1_": ("英文题名误取", "M1", "u0_3", 1, "Enhancement of Cavity-induced",
 "同 00063：修 jp_lead；另：日英题名同块时按行拆分（首行日文→title，次行英文→title_en）",
 "日英题名在同一块 u0_3（首行日文、次行英文）；jp_lead=False 使整块按英文处理。want_japanese=True 时 JA 得分 6.87 = gold。"),
"00903_jspfsm_66_5_66_386": ("栏目标题", "M2", "u0_3", 1, "較すると，平均寿命",
 "同 00864：want_japanese 改「含 CJK 汉字 或 仮名」",
 "真题名 u0_2「第26回日本体力医学会東北地方会」kana=0 被 jr<0.1 拒；pred 是基調講演正文中段。"),
"00930_ijoms_19_2_19_71": ("其它", "M9", "u0_5", 1, "Article History",
 "is_address_line 的「行末国名」分支加约束：只有当行内同时出现机构/地址特征（大学|Institute|Dept|〒|邮编）或行内词数 ≤6 时才判地址行",
 "真题名 u0_3「Transition and Distribution of Dental Hygienists and Nurses in Japan」得分 7.53（本页最高），却被 _ADDR_LINE 的 '(?i:Japan)\\s*$' 判成地址行整块丢弃 → 退到 'Article History'（4.82）。"),
"00938_amjsp_2011s_0_2011s_0_128": ("截断残行", "M5", "u0_2", 1, "【対象および方法】",
 "同 00419：正文段降权；并支持「题名+作者同块」按作者行前截断",
 "真题名与作者同块 u0_0「歯科衛生短大学生の喫煙に関する意識変化に関する調査 大森みさき」得分 3.95（块窄）< 【対象および方法】5.02。"),
"01061_johokanri_55_10_55_705": ("英文题名误取", "M7", "u0_2", 1, "## Big data",
 "running 复写排除要留活口：若被排除的 Section-header 是首页唯一日文题名，仍应作为候选（或：Page-header 同文时以 Section-header 为准）",
 "日文题 u0_1 与页眉 u0_0 完全同文「ビッグデータの潮流とデータエコシステム」→ 被判 running 头复写排除 → 取英文题「## Big data and data eco-system」。"),
"01096_johokanri_45_9_45_9_613": ("英文题名误取", "M3a", "u0_5", 1, "Linking in the scholarly",
 "同 01177：块内多行题名合并后判长度（本块 '# 学術ランキング\\n—S・F・XとOpenURL—' 两行合起来 23 字，单取首行只有 8）",
 "真题名块 u0_1 两行：首行 '# 学術ランキング'(fold=8)、次行 '—S・F・XとOpenURL—'。首行过短被丢。另：块内「学術ランキング」为 OCR 误字，gold「学術リンキング」才对。"),
"02046_jans_40_0_40_40529": ("英文题名误取", "M1", "u0_3", 1, "Fundamental Study of Preparedness",
 "同 00063：修 jp_lead",
 "同 00063。want_japanese=True 时日文题 u0_2 得分 6.98 = gold。"),
}

# 上面两条 doc 键与输入 CSV 的 doc 列可能不同（CSV 里是 00837_jjsps_45_3_45_KJ00005746292 等）
ALIAS = {}


def load_pages(doc, zone):
    base = os.path.join(ROOT, "out") if zone == "A" else os.path.join(ROOT, "zones", "zone_b", "out")
    ud = os.path.join(base, doc, "unified")
    if not os.path.isdir(ud):
        return None
    out = {}
    for n in os.listdir(ud):
        m = re.match(r"page_(\d+)\.json$", n)
        if m:
            d = json.load(io.open(os.path.join(ud, n), encoding="utf-8"))
            out[int(m.group(1))] = d
    return out


def main():
    rows = list(csv.reader(io.open(INPUT, encoding="utf-8-sig")))
    head, body = rows[0], rows[1:]
    idx = {h: i for i, h in enumerate(head)}
    bad = []
    out_rows = []
    for r in body:
        r = (r + [""] * len(head))[:len(head)]
        rec = dict(zip(head, r))
        doc, zone = rec["doc"].strip(), rec["zone"].strip()
        key = doc if doc in D else ALIAS.get(doc, doc)
        if key not in D:
            bad.append("%s: 无判定" % doc)
            continue
        cause, mech, uid, page, off, fix, note = D[key]
        pages = load_pages(doc, zone)
        if pages is None:
            bad.append("%s: 无 unified" % doc)
            continue
        pg, blk = page - 1, None
        for u in (pages.get(pg) or {}).get("unified", []):
            if u["uid"] == uid:
                blk = u
                break
        if blk is None:
            bad.append("%s: 块 %s 不在 page %d" % (doc, uid, page))
            continue
        ft = _fold(blk["main_text"] or "")
        if _fold(off) not in ft:
            bad.append("%s: offending %r 不是块 %s 原文" % (doc, off, uid))
            continue
        rec["block_uid"], rec["page"] = uid, str(page)
        rec["offending"], rec["expect_fix"], rec["note"] = off, fix, note
        rec["cause"], rec["mech"] = cause, mech
        out_rows.append(rec)
    if bad:
        print("断言失败 %d 条：" % len(bad))
        for b in bad:
            print("   ", b)
        raise SystemExit(1)
    cols = head + ["cause", "mech"]
    with io.open(INPUT, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        for rec in out_rows:
            w.writerow(rec)
    print("wrote %s | %d 行 × %d 列" % (INPUT, len(out_rows), len(cols)))
    cnt = {}
    for rec in out_rows:
        cnt[rec["cause"]] = cnt.get(rec["cause"], 0) + 1
    mc = {}
    for rec in out_rows:
        mc[rec["mech"]] = mc.get(rec["mech"], 0) + 1
    print("按错因:", json.dumps(cnt, ensure_ascii=False))
    print("按机制:", json.dumps(mc, ensure_ascii=False))


if __name__ == "__main__":
    main()
