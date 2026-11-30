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
        # 原有语义不能回退: 裸「N号」是通巻号, 入卷不入期
        res = issue.extract(
            [(0, "h", u"活断層研究 63号 1~17 2025", "header")],
            1, set())
        self.assertEqual(res["volume"]["value"], 63)
        self.assertNotEqual(res["issue"]["value"], 63)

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
        self.assertIsNone(res["issue"]["value"])
        res2 = issue.extract([(0, "h", u"日消誌 2016 第113巻 第 2 号", "header")], 1, set())
        self.assertEqual(res2["volume"]["value"], 113)
        self.assertEqual(res2["issue"]["value"], 2)


if __name__ == "__main__":
    unittest.main()
