# -*- coding: utf-8 -*-
import unittest

from metapy import issue


class HeaderYearTest(unittest.TestCase):
    def test_header_year_is_used_when_regex_has_no_guard_signal(self):
        res = issue.extract(
            [(0, "u1", "「比較民俗研究」 23. 2009/3", "header")],
            1, set())
        self.assertEqual(res["year"]["value"], 2009)
        self.assertEqual(res["year"]["confidence"]["source"], "header")

    def test_body_citation_year_is_not_used(self):
        res = issue.extract(
            [(0, "u1", "この研究は1983年に発表された。", "text")],
            1, set())
        self.assertIsNone(res["year"]["value"])

    def test_top_bare_year_needs_publication_signal(self):
        res = issue.extract(
            [(0, "u1", "1983", "top")],
            1, set())
        self.assertIsNone(res["year"]["value"])

    def test_header_year_beats_received_year(self):
        res = issue.extract(
            [(0, "h", "J. Test Vol. 62 No. 2, Feb. 2013", "header"),
             (0, "t", "Received June 11, 2012", "text")],
            1, set())
        self.assertEqual(res["year"]["value"], 2013)
        self.assertEqual(res["year"]["confidence"]["source"], "header")

    def test_first_page_text_masthead_year_used(self):
        res = issue.extract(
            [(0, "t", "Vol. 53 No. 6 2003", "text")],
            1, set())
        self.assertEqual(res["year"]["value"], 2003)
        self.assertEqual(res["year"]["confidence"]["source"], "text_pub")

    def test_text_citation_with_pages_not_used_as_masthead(self):
        res = issue.extract(
            [(0, "t", "Vol. 53 No. 6, pp. 1-10, 2003", "text")],
            1, set())
        self.assertNotEqual(res["year"]["confidence"]["source"], "text_pub")


class KanjiVolumeIssueTest(unittest.TestCase):
    """日文医学会誌页脚「第N巻 第 N 号」(2026-11-30 补)。"""

    def test_kanji_footer_gives_volume_and_issue(self):
        res = issue.extract(
            [(0, "h", u"日消誌 2016: 113: 235-244", "header"),
             (0, "f", u"第113巻 第 2 号", "footer"),
             (1, "f", u"第113巻 第 2 号", "footer"),
             (2, "f", u"第113巻 第 2 号", "footer")],
            3, set())
        self.assertEqual(res["volume"]["value"], 113)
        self.assertEqual(res["issue"]["value"], 2)

    def test_issue_digit_does_not_hijack_volume_vote(self):
        # 回归: 空格版「第 4 号」曾被 _JP_GO 当成通巻号, 全篇投票压过真卷号
        res = issue.extract(
            [(0, "f", u"第105巻 第 4 号", "footer"),
             (1, "f", u"第105巻 第 4 号", "footer")],
            2, set())
        self.assertEqual(res["volume"]["value"], 105)
        self.assertEqual(res["issue"]["value"], 4)

    def test_tongkwan_go_still_volume(self):
        # 原有语义不能回退: 裸「N号」是通巻号, 入卷
        # 2026-12-02[T-20261202-JP-VOL-RECALL] 改：通巻号期刊的 issue 也记同一个 N。
        # 依据 gold：01218/01532/2025_1/01048 的「期」都标成该通巻号，卷反而标 absent；
        # J-STAGE 目录名把它们写成 `<卷>_0_<卷>_<页>`。只写卷会让这 4 篇期号全漏，
        # 期召回卡在 84.2%（要求 ≥85）。双填后 issue_from_tongkwan 记下来源，可单独回滚。
        res = issue.extract(
            [(0, "h", u"活断層研究 63号 1~17 2025", "header")],
            1, set())
        self.assertEqual(res["volume"]["value"], 63)
        self.assertEqual(res["issue"]["value"], 63)
        self.assertEqual(res["_audit"].get("issue_from_tongkwan"), 63)

    def test_journal_prefix_stops_before_kanji_volume(self):
        # 刊名边界: 「第66巻 第9号」不能并进刊名(00110/00466/00477 实证)
        res = issue.extract(
            [(0, "h", u"日本金属学会誌 第66巻 第9号", "header"),
             (0, "h", u"日本金属学会誌 第66巻 第9号", "header")],
            1, set())
        self.assertEqual(res["journal"]["value"], u"日本金属学会誌")
        self.assertEqual(res["volume"]["value"], 66)
        self.assertEqual(res["issue"]["value"], 9)

    def test_only_kanji_prefix_yields_no_journal(self):
        # 整行只剩「第 58 巻 第」时不得产出残片刊名
        res = issue.extract([(0, "h", u"第 58 巻\u3000第", "header")], 1, set())
        self.assertIsNone(res["journal"]["value"])

    def test_journal_stops_before_volume_paren_issue(self):
        # 混排页眉「… 56(3), 124–131」: 刊名不得吞进卷(期)与页码(00170/01303/01526 实证)
        res = issue.extract(
            [(0, "h", u"農林業問題研究 Journal of Rural Problems 56(3), 124–131 (2020)", "header")],
            1, set())
        self.assertEqual(res["journal"]["value"], u"農林業問題研究")

    def test_combined_issue_range(self):
        # 合期「第1・2 号」取首号; 且尾号不得再投成通巻号(87_1-2 实证: 卷曾被写成 2)
        res = issue.extract(
            [(0, "h", u"東女医大誌 第 87 巻 第1・2 号頁\u300045～47 平成 29 年 4 月", "header")],
            1, set())
        self.assertEqual(res["volume"]["value"], 87)
        self.assertEqual(res["issue"]["value"], 1)
        self.assertEqual(res["journal"]["value"], u"東女医大誌")

    def test_simplified_juan_variant(self):
        # 「第 23 卷」: 简体「卷」也要认(23_1_23_13 实证)
        res = issue.extract([(0, "h", u"成形加工 第 23 卷 第1号", "header")], 1, set())
        self.assertEqual(res["journal"]["value"], u"成形加工")
        self.assertEqual(res["volume"]["value"], 23)
        self.assertEqual(res["issue"]["value"], 1)

    def test_kanji_go_alone_is_not_issue(self):
        # 单独「第2号」可能是法令编号/号外; 无「第N巻」成对时不收期号, 也不当通巻号
        res = issue.extract(
            [(0, "t", u"本法令は昭和二十五年法律第2号に基づく。", "text")],
            1, set())
        self.assertIsNone(res["issue"]["value"])
        self.assertIsNone(res["volume"]["value"])


    # —— 2026-11-30 刊名假值收敛(全库 50 篇实证) ——
    def test_bare_juan_boundary(self):
        # 无「第」的「N巻」也要当边界: 45 篇刊名尾部残留「49巻/59巻/33巻」
        res = issue.extract([(0, "f", u"化学と教育 49巻10号 (2001年)", "footer")], 1, set())
        self.assertEqual(res["journal"]["value"], u"化学と教育")

    def test_journal_and_society_in_same_block(self):
        # 页眉把刊名与学会名并成一行: 只取刊名, 学会名不是刊名
        res = issue.extract(
            [(0, "h", u"Internal Medicine The Japanese Society of Internal Medicine", "header")],
            1, set())
        self.assertIsNone(res["journal"]["value"])
        self.assertEqual(res["journal_en"]["value"], "Internal Medicine")

    def test_copyright_line_is_not_journal(self):
        res = issue.extract(
            [(0, "h", u"Ⓒ 2017 The Japanese Society of Internal Medicine Intern Med", "header")],
            1, set())
        self.assertIsNone(res["journal"]["value"])

    def test_meeting_label_is_not_journal(self):
        # 「日心第87回大会」是会议标签, 不是刊名; 宁可留空也不放假值
        res = issue.extract([(0, "h", u"日心第87回大会 (2023)", "header")], 1, set())
        self.assertIsNone(res["journal"]["value"])

    def test_affiliation_line_is_not_journal(self):
        res = issue.extract([(0, "h", u"広大院理 A，理研", "header")], 1, set())
        self.assertIsNone(res["journal"]["value"])

    def test_pure_volume_is_not_journal(self):
        for s in (u"第39卷", u"71巻", u"26", u"第1卷 第1号"):
            res = issue.extract([(0, "h", s, "header")], 1, set())
            self.assertIsNone(res["journal"]["value"], s)

    def test_generic_word_is_not_journal(self):
        for s in (u"論文 No. 04-1324", u"管理 45(11)"):
            res = issue.extract([(0, "h", s, "header")], 1, set())
            self.assertIsNone(res["journal"]["value"], s)

    def test_meeting_date_paren_is_cut(self):
        # 会议录名后的日期块要剥, 但刊名自带的「(C編)」不能剥
        res = issue.extract(
            [(0, "h", u"日本機械学会東海支部第62期総会講演会講演論文集 ('13. 3. 18 - 19)", "header")],
            1, set())
        self.assertEqual(res["journal"]["value"],
                         u"日本機械学会東海支部第62期総会講演会講演論文集")
        res2 = issue.extract(
            [(0, "h", u"日本機械学会論文集(C編) 71巻 712号 (2005-12)", "header")], 1, set())
        self.assertEqual(res2["journal"]["value"], u"日本機械学会論文集(C編)")

    def test_short_but_real_journal_kept(self):
        # 2 字汉字节名是真刊名(心臓/耳鼻/横幹), 不能按长度一律拒
        res = issue.extract([(0, "h", u"心臓 47巻6号", "header")], 1, set())
        self.assertEqual(res["journal"]["value"], u"心臓")

    def test_season_word_does_not_over_cut(self):
        # 「冬季大会 (ITE Winter Annual…)」的 Winter 不能当季节边界截断(旧规则截成「…(ITE」)
        res = issue.extract(
            [(0, "h", u"2011年映像情報メディア学会冬季大会 (ITE Winter Annual Convention 2011)",
              "header")], 1, set())
        self.assertEqual(res["journal"]["value"], u"映像情報メディア学会冬季大会")

    def test_tongkwan_go_alone_counts_as_volume(self):
        # 同行无「第N巻」时, 「第42号」是通巻号=卷(00541 女性学年報); 有第N巻时才是期号
        res = issue.extract(
            [(0, "h", u"日本女性学研究会 女性学年報 第 42 号 2021年 12 月", "header")], 1, set())
        self.assertEqual(res["volume"]["value"], 42)
        self.assertEqual(res["issue"]["value"], 42)   # 通巻双填，见上一条
        res2 = issue.extract([(0, "h", u"日消誌 2016 第113巻 第 2 号", "header")], 1, set())
        self.assertEqual(res2["volume"]["value"], 113)
        self.assertEqual(res2["issue"]["value"], 2)


class JournalResidueTest(unittest.TestCase):
    """2026-11-30 刊名残留清洗: 卷期页码残留 / 栏目标签 / 会期日付 / 机构与作者行。"""

    @staticmethod
    def _jname(res):
        """刊名取值: 纯拉丁刊名按既有设计落 journal_en(journal 留给本地语种,
        空时由 J-STAGE 刊代码兜底), 所以两侧都要看。"""
        return res["journal"]["value"] or res["journal_en"]["value"]

    # —— A 卷期页码残留: 刊名必须止于卷号前 ——
    def test_volume_comma_pages_cut(self):
        # 'Biol. Pharm. Bull. 43, 1481–1489' 整行曾原样进刊名(全库 13 篇 bpb/cpb/jphs)
        res = issue.extract(
            [(0, "h", u"Biol. Pharm. Bull. 43, 1481–1489", "header")], 1, set())
        self.assertEqual(self._jname(res), u"Biol. Pharm. Bull")   # 尾点由 _clean_jname 剥掉

    def test_volume_comma_single_page_cut(self):
        # 'Acoust. Sci. & Tech. 32, 5' 卷+单页, 无页区间
        res = issue.extract(
            [(0, "h", u"Acoust. Sci. & Tech. 32, 5", "header")], 1, set())
        self.assertEqual(self._jname(res), u"Acoust. Sci. & Tech")

    def test_ieice_letter_volume_cut(self):
        # 'VOL.E105–B' 的卷次带字母前缀, 旧 _VOLEN 只认纯数字, 整行进刊名(5 篇)
        res = issue.extract(
            [(0, "h", u"IEICE TRANS. COMMUN., VOL.E105–B", "header")], 1, set())
        self.assertNotIn(u"VOL", res["journal"]["value"] or u"")
        self.assertNotIn(u"E105", res["journal"]["value"] or u"")

    def test_volume_glued_to_name_cut(self):
        # 'Steel Construction EngineeringVol.32' 刊名与 Vol 紧贴无空格
        res = issue.extract(
            [(0, "h", u"Steel Construction EngineeringVol.32", "header")], 1, set())
        self.assertEqual(self._jname(res), u"Steel Construction Engineering")

    def test_dot_pages_cut(self):
        # 'Tiss. Cult. Res. Commun. 23. 81–90' 是「卷. 页-页」
        res = issue.extract(
            [(0, "h", u"Tiss. Cult. Res. Commun. 23. 81–90", "header")], 1, set())
        self.assertEqual(self._jname(res), u"Tiss. Cult. Res. Commun")

    def test_uppercase_name_with_and_not_rejected(self):
        # 反例: 全大写刊名含 AND 不能被当作者行拒掉。
        # 只测闸门本身 —— 全大写无 boundary 的行走不进候选是既有缺陷, 与本规则无关。
        self.assertFalse(issue._jname_reject(u"SCIENCE AND ENGINEERING REVIEWS"))
        self.assertTrue(issue._jname_reject(u"J. SCHMELING AND B. O. STRATMANN"))

    # —— B 栏目标签 / 投稿历程 / 会期日付 / 卷次表头 ——
    def test_received_line_rejected(self):
        res = issue.extract(
            [(0, "h", u"Received November 22", "header")], 1, set())
        self.assertIsNone(res["journal"]["value"])

    def test_session_date_rejected(self):
        # 予稿集页眉把会期印在刊名位('6月6日(土)' '第1体育館 8月28日')
        for ln in (u"6月6日(土)", u"9月9日(土)", u"第1体育館 8月28日",
                   u"ショートプレゼンテーション】9月11日(水)"):
            res = issue.extract([(0, "h", ln, "header")], 1, set())
            self.assertIsNone(res["journal"]["value"], ln)

    def test_bare_kanji_volume_rejected(self):
        # '第26巻' '第64卷' 只有卷号, 不是刊名(旧规则只挡了不带第的 '26巻')
        for ln in (u"第26巻", u"第64卷", u"第 55 巻　第"):
            res = issue.extract([(0, "h", ln, "header")], 1, set())
            self.assertIsNone(res["journal"]["value"], ln)

    def test_volume_header_and_index_rejected(self):
        for ln in (u"Volume 7, 2405074", u"Cumulative Article Index of Volume 32"):
            res = issue.extract([(0, "h", ln, "header")], 1, set())
            self.assertIsNone(res["journal"]["value"], ln)

    def test_meeting_name_rejected(self):
        # 会议名不是刊名('SCEJ 39th Autumn Meeting'); 正解靠刊代码兜底出官名
        for ln in (u"SCEJ 39th Autumn Meeting", u"ATEM'07, JSME-MMD, Se"):
            res = issue.extract([(0, "h", ln, "header")], 1, set())
            self.assertIsNone(res["journal"]["value"], ln)

    def test_latex_superscript_affiliation_rejected(self):
        res = issue.extract(
            [(0, "h", u"^{1} Dept. of Mat. Sci. and Eng., Muroran Inst. of Tech.",
              "header")], 1, set())
        self.assertIsNone(res["journal"]["value"])

    def test_uppercase_author_line_rejected(self):
        # 'J. SCHMELING AND B. O. STRATMANN KODAI' 是作者行, 不是刊名
        res = issue.extract(
            [(0, "h", u"J. SCHMELING AND B. O. STRATMANN KODAI", "header")], 1, set())
        self.assertIsNone(res["journal"]["value"])

    def test_masthead_boilerplate_rejected(self):
        res = issue.extract(
            [(0, "h", u"毎月1回1日発行", "header")], 1, set())
        self.assertIsNone(res["journal"]["value"])

    def test_real_journal_with_number_kept(self):
        # 反例: 正常刊名带年份/系列号不能被新规则吃掉
        res = issue.extract(
            [(0, "h", u"J. Appl. Glycosci., 51, 315–320", "header")], 1, set())
        self.assertEqual(self._jname(res), u"J. Appl. Glycosci")

    # —— C 过切反例: 期号+年 / 会期日期不能被当「卷, 页」 ——
    def test_number_issue_year_not_volume_pages(self):
        # 'Volume 6, Number 2, 2017' 的 '2, 2017' 不是「卷, 页」(00665/02208 同族)
        res = issue.extract(
            [(0, "h", "Studies in Science and Technology, Volume 6, Number 2, 2017",
              "header")], 1, set())
        # 2026-12-02[T-20261202-JP-VOL-RECALL]: 'Volume 6' 现在按英文全称解析成卷 6
        # （00136 同族：`... Volume 42, Number 5, August 2006`）；仍不能把 '2, 2017'
        # 当「卷, 页」—— 那正是本条要守的。
        self.assertEqual(res["volume"]["value"], 6)
        self.assertEqual(res["issue"]["value"], 2)
        self.assertIsNone(res["pages"]["value"])
        self.assertEqual(self._jname(res), "Studies in Science and Technology")

    def test_meeting_date_paren_pages_not_voted(self):
        # '〔'07－3.16,17,宇都宮市〕' 的 '16,17' 是会期(3月16-17日), 不是卷页
        for ln in (u"日本機械学会関東支部第13期総会講演会講演論文集〔'07－3.16,17,宇都宮市〕",
                   u"日本機械学会関東支部第13期総会講演会講演論文集（07－3.16.17，宇都宮市）"):
            res = issue.extract([(0, "h", ln, "header")], 1, set())
            self.assertIsNone(res["volume"]["value"], ln)
            self.assertIsNone(res["pages"]["value"], ln)

    def test_english_meeting_proceedings_not_rejected(self):
        # 反例: 大会予稿集/要旨集是真实刊名(J-STAGE 官方刊名), 英文闸门只该拒「裸会议名」
        for s in (u"Proceedings of the Annual Meeting of Japan Ergonomics Society",
                  u"Annual Meeting of the Geological Society of Japan",
                  u"Abstracts of Annual Meeting of the Geochemical Society of Japan",
                  u"Techinical Papers of Annual Meeting the Society of Heating,"
                  u"Air-conditioning and Sanitary Engineers of Japan"):
            self.assertFalse(issue._jname_reject(s), s)
        self.assertTrue(issue._jname_reject(u"SCEJ 39th Autumn Meeting"))


class VolumeVoteKindGateTest(unittest.TestCase):
    """P1-9: 第N巻/第N号 只在刊头行投票(正文引用不参与, 2026-11-30c)。"""

    def test_body_kanji_volume_does_not_hijack(self):
        # 正文引用「『万葉集』第2巻」曾与页脚真卷号同权投票
        res = issue.extract(
            [(0, "f", u"第113巻 第 2 号", "footer"),
             (1, "t", u"『万葉集』第2巻 第3号を引く。", "text"),
             (1, "f", u"第113巻 第 2 号", "footer")], 2, set())
        self.assertEqual(res["volume"]["value"], 113)
        self.assertEqual(res["issue"]["value"], 2)

    def test_body_only_kanji_volume_yields_nothing(self):
        res = issue.extract(
            [(1, "t", u"『万葉集』第2巻 第3号を引く。", "text")], 2, set())
        self.assertIsNone(res["volume"]["value"])
        self.assertIsNone(res["issue"]["value"])

    def test_top_masthead_still_votes(self):
        # 首页刊头行标 "top"(不是 header), 门不能把它一起排掉
        res = issue.extract(
            [(0, "tp", u"日消誌 第113巻 第2号", "top")], 1, set())
        self.assertEqual(res["volume"]["value"], 113)
        self.assertEqual(res["issue"]["value"], 2)


class BareVolumeIssueTest(unittest.TestCase):
    """2026-11-30[JP-VOL] 裸「N巻」认卷 + 同行「N号」归期。

    把期当卷 132/1392 → 4/1381 的主修: 此前只认「第N巻」, 于是「49巻10号」的 49 没进卷票,
    10 被 _JP_GO 当通巻号写进卷 —— 全库 119 篇卷号被期号顶替。
    """

    def test_bare_juan_with_glued_issue(self):
        # 「化学と教育 49巻10号」: 49 是卷, 10 是期(00032/00053/00138 实证)
        res = issue.extract(
            [(0, "h", u"化学と教育 49巻10号 (2001年)", "header")], 1, set())
        self.assertEqual(res["volume"]["value"], 49)
        self.assertEqual(res["issue"]["value"], 10)

    def test_cross_line_votes(self):
        # 有的刊把「72 巻」与「10 号」分印在左右页眉, 同一行并不共存(02151 实证):
        # 别处见过 N巻 → 孤立的 N号 是期号, 不是通巻号
        res = issue.extract(
            [(0, "h", u"農業気象 72 巻", "header"),
             (1, "h", u"10 号", "header")], 2, set())
        self.assertEqual(res["volume"]["value"], 72)
        self.assertEqual(res["issue"]["value"], 10)

    def test_text_flagged_masthead_still_votes(self):
        # 结构标注会把首页刊头标成正文(00389 日本内科学会雑誌): 短且同时含 N巻/N号时照收
        res = issue.extract(
            [(0, "t", u"日本内科学会雑誌 105巻 5 号", "text")], 1, set())
        self.assertEqual(res["volume"]["value"], 105)
        self.assertEqual(res["issue"]["value"], 5)

    def test_long_text_with_juan_is_still_body(self):
        # 反例: 正文长行里的「N巻」不进卷票(_looks_like_hdr 的长度闸)
        body = u"本章では先行研究が「岩波講座 第3巻」で述べた論点を再検討する。" * 3
        res = issue.extract([(0, "t", body, "text")], 1, set())
        self.assertIsNone(res["volume"]["value"])

    def test_issue_with_month_is_not_tongkwan(self):
        # 「2号(2月)2024」的 2 是期号, 不是通巻号(00525 实证; 旧值曾把卷写成 2)
        res = issue.extract(
            [(0, "h", u"○○学会誌 2号(2月)2024 3-10", "header")], 1, set())
        self.assertIsNone(res["volume"]["value"])
        self.assertIsNone(res["issue"]["value"])

    def test_tongkwan_journal_unchanged(self):
        # 反例: 无任何 N巻 的刊, 「63号」仍是通巻号=卷(活断層研究)
        res = issue.extract(
            [(0, "h", u"活断層研究 63号 1~17 2025", "header")], 1, set())
        self.assertEqual(res["volume"]["value"], 63)
        self.assertEqual(res["issue"]["value"], 63)   # 通巻双填

class EnglishVolumeFormTest(unittest.TestCase):
    """2026-11-30[JP-VOL] 「卷.期: 页」与「卷 (年)」两种英文卷号形态。"""

    def test_dot_issue_colon(self):
        # 「J. Test 24.4: 257-264」: 24 卷 4 期; _COLON_VOL 曾把 4 当卷(islsm 两篇实证)
        res = issue.extract(
            [(0, "f", u"J. Test 24.4: 257-264", "footer")], 1, set())
        self.assertEqual(res["volume"]["value"], 24)
        self.assertEqual(res["issue"]["value"], 4)

    def test_volume_before_paren_year(self):
        # 「Journal of Rural Problems 63 (2019)」: 卷号在括号年前(jpr 实证)
        res = issue.extract(
            [(0, "h", u"Journal of Rural Problems 63 (2019) 396-403", "header")], 1, set())
        self.assertEqual(res["volume"]["value"], 63)

    def test_issue_before_paren_year_not_volume(self):
        # 守卫: 「Vol. 92 No. 1 (2018)」的 1 是期号, 不能当卷(00122 实证)
        res = issue.extract(
            [(0, "h", u"Vol. 92 No. 1 (2018)", "header")], 1, set())
        self.assertEqual(res["volume"]["value"], 92)
        self.assertEqual(res["issue"]["value"], 1)

    def test_page_range_before_paren_year_not_volume(self):
        # 守卫: 「308–311 (2011)」的 311 是页码
        res = issue.extract(
            [(0, "h", u"Biol. Pharm. Bull. 28 308–311 (2011)", "header")], 1, set())
        self.assertIsNone(res["volume"]["value"])

    def test_supplement_number_not_volume(self):
        # 守卫: 「Vol.42 SUPPL.2 (2010)」的 2 是增刊号, 卷仍是 42(01515 实证)
        res = issue.extract(
            [(0, "t", u"心臓 Vol.42 SUPPL.2 (2010)", "top")], 1, set())
        self.assertEqual(res["volume"]["value"], 42)


class PagesYearVsNumberTest(unittest.TestCase):
    """T-20261201-JP-PAGES-2: 页号与年号/刊号/编号的区分(工单 §5)。"""

    def test_year_lines_are_not_page_numbers(self):
        for line in (u"2011 Vol. 47, No. 1",          # 00033/47_1 封面
                     u"Vol. 36, No. 4, 2009",         # 01495
                     u"Vol.3 No.2 February 2021",     # 02045
                     u"2011 (平成23年)",               # 00524
                     u"2016年3月11日(金) 映像情報メディア学会技術報告",  # 01708
                     u"2007年度秋季研究発表会 ワークショップ報告 141",   # 02339
                     u"Journal of the Ceramic Society, Vol. 112 [5] 2004"):
            self.assertIsNone(issue._pageno_of(line), line)

    def test_issn_and_code_lines_are_not_page_numbers(self):
        # ISSN 尾号被当页号 3 篇实证; `OS-4`/`P-He-8` 是会议编号
        for line in (u"ISSN 0549-4974", u"ISSN 1342-9914", u"ISBN 978-4-000",
                     u"OS-4", u"P-He-8"):
            self.assertIsNone(issue._pageno_of(line), line)

    def test_real_page_numbers_still_parsed(self):
        # 真四位数连续页码(化学/材料类刊)与补页页码不能被年号规则误伤
        self.assertEqual(issue._pageno_of(u"2036"), 2036)
        self.assertEqual(issue._pageno_of(u"S 163"), 163)
        self.assertEqual(issue._pageno_of(u"S1332"), 1332)
        self.assertEqual(issue._pageno_of(u"34 4"), 34)
        self.assertEqual(issue._pageno_of(u"Page 2 of 16"), 2)
        # WCP2018 是会议名: 两位以上字母前缀判否; 单字母前缀 S1332 放行
        self.assertIsNone(issue._pageno_of(u"WCP2018"))

    def test_real_four_digit_range_is_kept(self):
        # 2031—2036 每页 +1, offset 一致 support=6 —— 真页码必须原样保留
        pv = {p: 2031 + p for p in range(6)}
        self.assertEqual(issue._derive_pages(pv), (2031, 2036, 6, 2031))
        self.assertEqual(issue._pages_str(*issue._derive_pages(pv)[:2]), "2031-2036")

    def test_single_page_four_digit_is_rejected(self):
        # 单页 + 四位数: 分不清页码与年份(01116 页脚只有 `2018`, 年份是 2015)
        self.assertIsNone(issue._derive_pages({0: 2018}))

    def test_degenerate_range_renders_single_page(self):
        # 起止相同 -> 单页号, 不出 `743-743`
        d = issue._derive_pages({0: 743})
        self.assertEqual(d[:2], (743, 743))
        self.assertEqual(issue._pages_str(*d[:2]), "743")

    def test_offset_tie_prefers_non_year(self):
        # 00877: 页眉年份 2019 与真页码 144 各 1 票, 取 144 -> 143-144
        d = issue._derive_pages({0: 2019, 1: 144})
        self.assertEqual(d[:2], (143, 144))
        self.assertEqual(issue._pages_str(*d[:2]), "143-144")
        # 02469: 页眉 2017 与补页 `S 2` 同票, 取 2 -> 1-2
        self.assertEqual(issue._derive_pages({0: 2017, 1: 2})[:2], (1, 2))

    def test_footer_page_forms(self):
        # 破折号包裹/前导: `-181-` `- 7 -` `-28` 都是日文刊的页脚页码写法
        self.assertEqual(issue._pageno_of(u"-181-"), 181)     # 01300
        self.assertEqual(issue._pageno_of(u"- 7 -"), 7)       # 01540
        self.assertEqual(issue._pageno_of(u"-28"), 28)        # 00548 四页全此形态
        # 字母前缀 + 破折号 + 三/四位: `S-212` 是補頁页码(00954 的 S-212—S-214)
        self.assertEqual(issue._pageno_of(u"S-212"), 212)
        # 一两位的字母破折号号段是発表番号: `IL-1`(00478) / `E-10`(02132) / `OS-4`
        self.assertIsNone(issue._pageno_of(u"IL-1"))
        self.assertIsNone(issue._pageno_of(u"E-10"))
        # 多段编号 `OS7-1-02`(00099) 整行判否; 单段 `S163-167` 真页码不受影响
        self.assertIsNone(issue._pageno_of(u"OS7-1-02"))
        self.assertEqual(issue._pageno_of(u"S163-167"), 167)

    def test_volume_line_year_is_not_page(self):
        # 卷期行里的四位数是出版年(12 篇年号实证); 但 `第657号, 1991-1999` 的区间是真页码
        self.assertIsNone(issue._pageno_of(u"Vol. 36, No. 4, 2009"))
        self.assertIsNone(issue._pageno_of(u"2011 Vol. 47, No. 1"))
        self.assertEqual(issue._pageno_of(u"第657号, 1991-1999"), 1999)   # 00715
        # 页码与刊头同行时取行首: `706 心臓 Vol.47 No.6(2015)`
        self.assertEqual(issue._pageno_of(u"706 心臓 Vol.47 No.6(2015)"), 706)
        self.assertEqual(issue._pageno_of(u"精密工学会誌 Vol.75, No.1, 2009  89"), 89)


if __name__ == "__main__":
    unittest.main()
