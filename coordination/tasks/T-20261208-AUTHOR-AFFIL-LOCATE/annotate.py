# -*- coding: utf-8 -*-
"""T-20261208-AUTHOR-AFFIL-LOCATE / annotate.py

把 51 行「可规则修」逐行的判定写进 CSV（block_uid / page / offending / note / cause）。

数据来源：probe.py 输出的 review.txt（每篇候选块原文）+ 本文件 ANNOT 里我逐行写的判定。
写入前对每一行做两条硬校验，不过就报错停：
  1) block_uid 必须在该篇 unified/page_*.json 里存在；
  2) offending 必须（fold 后）是该块 main_text 的子串 —— 保证「原文块里真有这段」。
"""
import csv
import io
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
INPUT = os.path.join(ROOT, "coordination", "eval", "tasks_inputs", "author_affil_rule_targets.csv")
OUTPUT = INPUT  # 任务卡要求原地填这一份
BACKUP = os.path.join(HERE, "author_affil_rule_targets_orig.csv")

# 行号(1-based) -> (block_uid, page, offending, cause, note)
ANNOT = {
1: ("u0_3", 1, "菊池 拓男Takeshi", "漏切",
    "两名用「，」分隔，第二名后直接粘英文名（无标点、无空格过渡），切分器在第一处「，」后只取前半；需在「CJK 名 + 紧跟 ASCII 字母」处强制断行"),
2: ("u0_4", 1, "藤 田 哲 也 (法 政 大 学）", "漏切",
    "日文名逐字间空格（字距/竖排），后接全角括号机构；三名分散在「企画・司会・指定討論者」与「話題提供者」两处，pred 只取到「安 永 悟」"),
3: ("u0_4", 1, "***Hitachi Sciencesystems Co. Ltd.", "其它",
    "作者行末 and Akira YONETANI 后紧接机构脚注「***Hitachi Sciencesystems Co. Ltd.」，机构名被切成第 4 个人名「Sciencesystems」；作者段应在机构行前截断"),
4: ("u0_3", 1, "(産総研 太陽光発電研究センター)<sup>○</sup>Kang Min Kim", "英文名顺序",
    "同块内日文名行「○金 江玟、反保 衆志、柴田 肇、松原 浩司、仁木 栄」在前、英文名行在后，pred 取了英文行；日文行以「、」分隔可直切"),
5: ("u0_5", 1, "and Guoqing Zhao<sup>*,a</sup>", "漏切",
    "末位作者用「, and 」连接且带上标 <sup>*,a</sup>，pred 只取前 5 名；需把「, and 」与上标一起当分隔+可剥标记"),
6: ("u0_2", 1, "○学 富永 真(関西大院) 正 北嶋 弘一(関西大)", "漏切",
    "作者带会員種別前缀（○学/正/非）与括注机构，且分处 u0_2、u0_3 两块（各两名），pred 各块只取一名"),
7: ("u0_2", 1, "筑波大学大学院 システム情報工学研究科 柳原 宏和", "漏切",
    "机构与作者同行且机构在前（无分隔符），pred 只取到第二名「大瀧 慈」；需识别「机构串 + 空格 + 人名」形态并从中切出人名"),
8: ("u0_3", 1, "岩井 一男，西澤かな枝 $ ^{1} $，川嶋 祥史，", "其它",
    "实测 _parse_author_line 与 filter_author_entries 都能产出 6 名（含「西澤かな枝」markers=['1']），但产物 authors 只有 5 名且「三島 章」markers=['2'] —— 丢失发生在 front_doc 的作者去重/罗马字对齐段（L1051-L1082），不是切分"),
9: ("u0_6", 1, "田中基八郎（埼玉大）", "漏切",
    "作者名后带全角括号机构，三名分处 u0_6（1 名）与 u0_10（1 名）等块，pred 只取 u0_6；另把正文「夏，花火の季節」的「夏」当人名"),
10: ("u0_4", 1, "and Masayoshi IMAGAWA$\\ast,a,b$", "漏切",
    "末位作者「, and 」+ LaTeX 上标 `\\ast,a,b`，pred 只取前 5 名"),
11: ("u0_2", 1, "Ryutaro Takahashi $ ^{\\dagger} $, Makoto Fujimura", "英文名顺序",
    "日文名行「高橋龍太郎，藤村誠，黒田英夫，鈴木弘之，今村弘樹」在前、英文名行在后，pred 取了英文行里的一个人名"),
12: ("u0_4", 1, "吉田 敦 福安 直樹 門田 暁人", "其它",
    "三名之间只有空格、无任何分隔符，pred 只取末位「門田 暁人」，另从正文 u0_7 误抓「ショートペーパー」「並列査読」"),
13: ("u0_3", 1, "代表: 梅原 千慶 (科学技術振興機構), 長神 風二 (東北大学)", "漏切",
    "作者行以「代表:」标签开头、名字后带括注机构，pred 只取第二名"),
14: ("u0_3", 1, "宮田 裕次・寺井 清宗", "英文名顺序",
    "日文块 u0_3 用「・」分隔两名，英文块 u0_5 在其后；pred 取了英文名 Yuuzi Miyata / Kiyonori Terai"),
15: ("u0_3", 1, "槇 早苗", "其它",
    "异体字：原文「槇」被识别成「槙」，不是切分问题，属字符归一（槇/槙 同字异体）"),
16: ("u0_3", 1, "油井 健史 大嶋健三郎 洲崎 春海", "漏切",
    "三名之间只有空格，且与机构行「昭和大学医学部耳鼻咽喉科学教室」同块；pred 只取末两名并把机构尾字「院耳鼻咽喉科」当人名"),
17: ("u0_3", 1, "Kiyoyuki OHSHIKA*,", "漏切",
    "首位作者后紧跟 `*,` 标记（通信作者星号），pred 从第二名开始"),
18: ("u0_3", 1, "大阪大学 ○片岡将磨, 水谷康弘, 上野原努, 高谷裕浩", "漏切",
    "行首是机构「大阪大学」+ 记号「○」，pred 漏掉首位作者「片岡将磨」"),
19: ("u0_5", 1, "松永佳世子（藤田保健衛生大学 医学部 皮膚科学）", "漏切",
    "三名分处两块：u0_5 一名（带括号机构）、u0_8「千葉貴人，古江増隆（九州大学…）」两名，pred 只取 u0_5"),
20: ("u0_3", 1, "横山 荣", "其它",
    "异体字：gold「栄」pred「荣」，OCR 字形混淆，非切分问题"),
21: ("u0_2", 1, "by Masahide SAWADA<sup>*</sup>", "漏切",
    "作者行以「by 」开头，首名后连 `<sup>*</sup>` 上标，pred 从第二名起"),
22: ("u0_3", 1, "佐藤 俊樹 間宮 暖子 小池 英樹 福地 健太郎", "漏切",
    "四名之间只有空格、无分隔符，pred 只取末位「福地 健太郎」"),
23: ("u0_4", 1, "ANAN POLTHANEE* Khon Kaen University", "漏切",
    "作者名后紧跟机构（只有 `*` 分隔），pred 只取后两名"),
24: ("u0_3", 1, "増永啓康*1·秋葉勇*2", "漏切",
    "两名用「·」分隔且各带上标 *1/*2，pred 只取「秋葉勇」，另从正文误抓「以前」"),
25: ("u0_15", 1, "大阪府教育センター科学教育部 主任研究員工学修士。", "机构串含职称",
    "机构后紧跟职称「主任研究員工学修士。」（含句号），职称被并入机构值；地址在单独的「[連絡先]」行"),
26: ("u0_1", 1, "Grad. Sch. of Eng. Sci., Osaka Univ. ; SPring-8/JASRI$^A$", "英文名顺序",
    "该页是多篇予稿共页，日文机构行「阪大院基礎工, SPring-8/JASRI^A, 阪大院理^B」在上一行，pred 取了英文行并串进邻篇的 Okayama University"),
27: ("u0_9", 1, "筑波大学図書館情報 系Faculty of Library", "粘连截断",
    "日文机构「筑波大学図書館情報学系」被 OCR 断成「…情報 系」，且紧跟英文机构无分隔，pred 取成「筑波大学図書館情報 系」"),
28: ("u0_2", 1, "門脇 廉 (長野高専・工学科) 王 艺超 (九州大院・工学府)", "漏切",
    "三个「人名 (机构)」对写在同一行，pred 只取第一个机构；需按「)」后接下一人名处循环切"),
29: ("u0_0", 1, " $ ^{2} $Education Center of Japan Farriers Association", "漏切",
    "机构是脚注式「^1 / ^2」两行，pred 只取 ^1；第二行以 ` $ ^{2} $` 开头，上标未被当机构序号剥离"),
30: ("u0_9", 1, "$ ^{1} $無所屬・個人事業主", "漏切",
    "四个机构用 `1) 2) 3) 4)` 编号（第一条是 `$ ^{1} $` LaTeX 上标、其余是 `2)` 半角括号），pred 只认了 2) 与 4)"),
31: ("u0_2", 1, "正 堀 琢磨 (滋賀県立大)", "机构串含职称",
    "机构不是独立行，而是写在「正 堀 琢磨 (滋賀県立大)」这种人名+括注里；pred 把整段「正 堀 琢磨 (滋賀県立大)」当机构"),
32: ("u0_12", 1, "著者所属：日本大学歯学部放射線学教室，総合歯学研究所高度先端医療研究部門，", "粘连截断",
    "「著者所属：」后五个机构用「，」分隔，前两个之间没有上标序号（后面才有 ^1 ^2 ^3），pred 把前两个合成一个值"),
33: ("u0_4", 1, "社会医療法人中央会尼崎中央病院検査部1), 同 病理診断科2)", "上标残留",
    "日文机构行带 `1)` `2)` 尾标，pred 未剥；同时把英文脚注行（u0_14）的 Department of… 也收进来，造成英日重复"),
34: ("u0_2", 1, "†Nagasaki University Faculty of Engineering", "英文名顺序",
    "日文机构行「…長崎大学工学部, ‡長崎大学大学院」与英文行 †/‡ 并列，pred 取了英文行"),
35: ("u0_10", 1, "The authors are with the Graduate School of Science and Technology, Tokyo University of Science, Noda-shi", "粘连截断",
    "机构前有固定前缀「The authors are with 」、后有地址「, Noda-shi, 278-8510 Japan」，pred 只剥了尾部没剥前缀；第二句「The author is with NTT DOCOMO, INC.」也没收"),
36: ("u0_3", 1, "Namiki High School, IBARAKI", "漏切",
    "日文机构「茨城県立並木高等学校」与英文机构分行，pred 只取日文行"),
37: ("u0_25", 1, "Univ. of Tokyo$^A$, JSPS$^B$, UEC$^C$, RIKEN$^D$", "英文名顺序",
    "日文机构行「東大院新領域 A, 学振 B, 電通大情報理工 C, 理研 BSID」在 u0_2，pred 取了英文行 u0_25 并保留 ^A 上标"),
38: ("u0_9", 1, "$ ^{b} $同検査科", "漏切",
    "第二机构用「同」指代（「同検査科」= 国立病院機構大牟田病院検査科），pred 未做「同」展开，按字面丢弃"),
39: ("u0_4", 1, "MS, Fuminobu Ishikura, MD, Kentaro Otani, PhD, Kasumi Masuda, MS", "粘连截断",
    "作者名与学位（MS/MD/PhD）交错书写，pred 从第一个学位标记后开始取，机构前缺分隔导致整段人名+学位被当机构前缀"),
40: ("u0_8", 1, "* 京都大学助教授; 大学院工学研究科機械工学専攻", "机构串含职称",
    "职称「京都大学助教授」与机构「大学院工学研究科機械工学専攻」用「; 」连接，pred 把职称当前半、机构名丢了「京都大学」前缀"),
41: ("u0_5", 1, "a. Process Development, Nanyo Technology Center, Tosoh Corp., 4560 Kaisei, Sinnanyo, Yamaguchi 746-8501, Japan", "粘连截断",
    "机构带「a.」序号，pred 保留了序号但把地址「4560 Kaisei, Sinnanyo, Yamaguchi 746-8501, Japan」整段截掉；gold 含地址"),
42: ("u0_2", 1, "Maglev Systems Technology Division", "漏切",
    "同一机构在作者名后重复出现两次（第二、三名共用下一行），pred 去重只留一个，gold 记两条"),
43: ("u0_2", 1, "$ ^{1} $正会員 修（工）東日本旅客鉄道", "机构串含职称",
    "机构前有「正会員 修（工）」资格/学位串、后有地址括注与「元 東京理科大学大学院」，pred 把资格串与前半地址一起并进机构值"),
44: ("u0_3", 1, "Graduate School of Frontier Sciences, University of Tokyo Z. Yoshida", "粘连截断",
    "机构后紧接作者名「Z. Yoshida」，pred 取成「Graduate School of Energy Science」（同页另一篇予稿的机构）——共页串味"),
45: ("u0_5", 1, "AUA Secretary / Loyola University Medical Center, Maywood, USA", "机构串含职称",
    "机构前有职务「AUA Secretary /」，pred 把职务当机构值；第二机构的「AUA President / The Chief of Urology, 」同型"),
46: ("u0_5", 1, "東北大学附属図書館総務課 (〒980-8576 宮城県仙台市青葉区川内27-1) Tel: 022-795-5907 E-mail:", "粘连截断",
    "机构后紧跟地址、Tel、E-mail（E-mail 后还断在冒号处），pred 只剥了地址没剥 Tel/E-mail"),
47: ("u0_3", 1, "正 福田勝己 (東京高専) 正 小林光男 (工学院大)", "机构串含职称",
    "机构写在「正 人名 (机构)」里，pred 把整段当前两个机构值；gold 的「工学院大」被漏"),
48: ("u0_8", 1, "*1 正会員 エイト日本技術開発 Member, Eight-Japan Engineering Consultants Inc.", "粘连截断",
    "每条机构是「*n 正会員 日文名 Member, 英文名」双写，pred 把日英两段并成一个值；三条机构全被粘连"),
49: ("u0_10", 1, "** Member: Dept. of Mech. Eng., Ritsumeikan Univ., Nojihigashi, Kusatsu, 525-8577 Japan", "粘连截断",
    "机构前有「** Member: 」前缀、后有地址，pred 保留前缀并截掉「, 525-8577 Japan」"),
50: ("u0_8", 1, "電 気通信大学大学院情報システム学研究科", "漏切",
    "机构被 OCR 断成「電 気通信大学…」（字间空格），pred 未匹配到；第二机构「科学技術振興機構」取到了"),
51: ("u0_3", 1, "（1.電通大、2. CREST，JS", "粘连截断",
    "作者行尾的「（1.電通大、2. CREST，JST）」是括注型机构串，被 OCR 截断成「JS」，pred 把作者名当机构并保留截断串"),
}


def fold(s):
    return "".join(ch.lower() for ch in (s or "") if ch.isalnum())


def load_unified(doc, zone):
    base = os.path.join(ROOT, "out") if zone == "A" else os.path.join(ROOT, "zones", "zone_b", "out")
    ud = os.path.join(base, doc, "unified")
    if not os.path.isdir(ud):
        return None
    out = {}
    for n in os.listdir(ud):
        m = re.match(r"page_(\d+)\.json$", n)
        if not m:
            continue
        d = json.load(io.open(os.path.join(ud, n), encoding="utf-8"))
        for u in d["unified"]:
            out[u["uid"]] = (int(m.group(1)) + 1, u)
    return out


def main():
    rows = list(csv.DictReader(io.open(INPUT, encoding="utf-8-sig")))
    if not os.path.isfile(BACKUP):
        io.open(BACKUP, "w", encoding="utf-8-sig", newline="").write(
            io.open(INPUT, encoding="utf-8-sig").read())
    cache, errs = {}, []
    out = []
    for i, r in enumerate(rows, 1):
        rec = dict(r)
        a = ANNOT.get(i)
        if not a:
            errs.append("第 %d 行缺判定" % i)
            out.append(rec)
            continue
        uid, page, offending, cause, note = a
        doc, zone = r["doc"].strip(), r["zone"].strip()
        if doc not in cache:
            cache[doc] = load_unified(doc, zone)
        uni = cache[doc]
        if uni is None:
            errs.append("第 %d 行无产物 %s" % (i, doc))
        elif uid not in uni:
            errs.append("第 %d 行 %s 无块 %s" % (i, doc, uid))
        else:
            real_page, u = uni[uid]
            if real_page != page:
                errs.append("第 %d 行页码不符：写 %d 实际 %d" % (i, page, real_page))
            if fold(offending) not in fold(u["main_text"]):
                errs.append("第 %d 行 offending 不是块原文子串：%r" % (i, offending))
        rec.update({"block_uid": uid, "page": page, "offending": offending,
                    "cause": cause, "note": note})
        out.append(rec)

    if errs:
        print("校验失败 %d 条：" % len(errs))
        for e in errs:
            print("  -", e)
        raise SystemExit(1)

    cols = list(rows[0].keys())
    for c in ("block_uid", "page", "offending", "cause", "note"):
        if c not in cols:
            cols.append(c)
    cols = [c for c in cols if c]
    with io.open(OUTPUT, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for x in out:
            w.writerow(x)

    import collections
    print("wrote", OUTPUT, "rows", len(out), "cols", len(cols))
    print("按 cause:", dict(collections.Counter(x["cause"] for x in out)))
    print("按 cls×cause:", dict(collections.Counter((x["cls"], x["cause"]) for x in out)))
    print("原始备份:", BACKUP)


if __name__ == "__main__":
    main()
