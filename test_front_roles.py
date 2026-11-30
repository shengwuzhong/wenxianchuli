# -*- coding: utf-8 -*-
"""日文作者行角色前缀/多作者切分回归(2026-11-24)。"""
import unittest

from metapy.front import _parse_author_line
from metapy.doc_quality import repair_authors
from metapy.common import (clean_affiliation_text, clean_affiliations,
                           has_jp_role_mark, is_fake_affiliation)


class JapaneseRoleAuthorLineTest(unittest.TestCase):
    def test_member_role_prefixes_not_in_name(self):
        line = ("上級会員 川崎 章司 $ ^{*} $ 学生員 金本 憲明 $ ^{*} $ "
                "上級会員 田岡 久雄 $ ^{*} $")
        parsed = _parse_author_line(line, {}, {})
        names = [x["name"] for x in parsed]
        self.assertEqual(names, ["川崎 章司", "金本 憲明", "田岡 久雄"])
        self.assertEqual([x["name"] for x in repair_authors(parsed)], names)

    def test_multiple_authors_in_one_line_with_roles(self):
        line = "○正 鈴木桂輔 (大同工大) 学 保田将史 (大同工大)"
        parsed = _parse_author_line(line, {}, {})
        names = [x["name"] for x in parsed]
        self.assertEqual(names, ["鈴木桂輔 (大同工大)", "保田将史 (大同工大)"])
        self.assertEqual([x["name"] for x in repair_authors(parsed)],
                         ["鈴木桂輔", "保田将史"])

    def test_section_and_sentence_are_not_authors(self):
        for line in ("1. 緒論", "バの疲労感の向上や覚醒度の低下に伴い、反応時間が遅延すると予想される。"):
            self.assertEqual(_parse_author_line(line, {}, {}), [])


class AffiliationRoleMarkTest(unittest.TestCase):
    """机构串里的日文会员/学位标记剥离(2026-11-30, T-20261130-JP-AUTHORS)。

    每条用例的原文都来自实测产物, 文档号标在注释里 —— 改动正则后这些串必须仍然剥干净,
    且**职称要留着**(教授/助教授/研究官 是职位, 不是学位, 剥了就丢信息)。
    """

    def test_head_role_before_institution(self):
        # 00078「正会員 湘南工科大学工学部機械工学科…」
        self.assertEqual(
            clean_affiliation_text(u"正会員 湘南工科大学工学部機械工学科"),
            u"湘南工科大学工学部機械工学科")
        # 02099「学生員，東北大学 大学院工学研究科。」——全角逗号也要认
        self.assertEqual(
            clean_affiliation_text(u"学生員，東北大学 大学院工学研究科。"),
            u"東北大学 大学院工学研究科。")

    def test_head_mark_and_digit_prefix(self):
        # 01366「†名誉会員 山梨大学名誉教授 (…)」
        self.assertEqual(
            clean_affiliation_text(u"†名誉会員 山梨大学名誉教授 (山梨県甲府市武田4-4-37)"),
            u"山梨大学名誉教授 (山梨県甲府市武田4-4-37)")
        # 01372「2フェロー 神戸大学教授 都市安全研究センター(…)」——2 是脚注号
        self.assertEqual(
            clean_affiliation_text(u"2フェロー 神戸大学教授 都市安全研究センター（〒657-8501）"),
            u"神戸大学教授 都市安全研究センター（〒657-8501）")

    def test_compound_marker_not_half_eaten(self):
        # 00531「フェロー会員 広島大学…」——若先用「フェロー」匹配, 剩个「会員」更难认
        self.assertEqual(
            clean_affiliation_text(u"フェロー会員 広島大学大学院教授 工学研究科"),
            u"広島大学大学院教授 工学研究科")

    def test_mid_line_marker_in_merged_author_block(self):
        # 00235 多作者合并行: 第二个作者的会员标记在串中间, 只剥行首会漏
        self.assertEqual(
            clean_affiliation_text(u"○長瀬 純太（信州大学） 技術フェロー 浅野 良晴（信州大学"),
            u"○長瀬 純太（信州大学） 浅野 良晴（信州大学")
        # 01359 半角片假名 + <sub> 残留
        self.assertEqual(
            clean_affiliation_text(u"技術ﾌ<sub>ｪ</sub>ﾛ<sub>ｰ</sub> ○三浦 寿幸（筑波技術大学）"),
            u"○三浦 寿幸（筑波技術大学）")

    def test_degree_after_nakaguro_keeps_title(self):
        # 01268「…建築学科 助教授・工修」/ 01527「…環境デザイン学科 教授・工博」
        self.assertEqual(
            clean_affiliation_text(u"北海道東海大学芸術工学部建築学科 助教授・工修"),
            u"北海道東海大学芸術工学部建築学科 助教授")
        self.assertEqual(
            clean_affiliation_text(u"大阪産業大学工学部環境デザイン学科 教授・工博"),
            u"大阪産業大学工学部環境デザイン学科 教授")
        self.assertEqual(
            clean_affiliation_text(u"東京大学大学院工学系研究科建築学専攻 博士(工学)"),
            u"東京大学大学院工学系研究科建築学専攻")

    def test_multi_round_prefixes(self):
        # 00766「フエロー Ph.D 工博 中央大学…」——三种标记串在行首, 要剥 3 轮
        self.assertEqual(
            clean_affiliation_text(u"フエロー Ph.D 工博 中央大学理工学部特任教授 · 中央大学研究開発機構教授"),
            u"中央大学理工学部特任教授 · 中央大学研究開発機構教授")

    def test_tail_marker_appended_to_institution(self):
        # 00210「日本マクロエンジニアリング学会正会員」
        self.assertEqual(clean_affiliation_text(u"日本マクロエンジニアリング学会正会員"),
                         u"日本マクロエンジニアリング学会")

    def test_course_word_is_not_a_degree_mark(self):
        # 01034/01160/01895/02560: 「修士課程」是课程, 不是学位标记, 不许剥
        for s in (u"九州大学大学院工学府航空宇宙工学専攻修士課程修了(現 川崎重工業株式会社)",
                  u"北海道大学大学院修士課程 工学院（〒060-8628 北海道札幌市北区北 13 条西 8 丁目）",
                  u"1975 年 京都大学大学院薬学研究科修士課程修了、同年京都大学薬学部助手"):
            self.assertEqual(clean_affiliation_text(s), s)
            self.assertFalse(has_jp_role_mark(s))

    def test_mark_metric_closes_over_cleaning(self):
        # 验收判据必须自洽: 剥完的串不许再被判成「残留」
        for s in (u"正会員 湘南工科大学工学部機械工学科",
                  u"学生員，東北大学 大学院工学研究科。",
                  u"○長瀬 純太（信州大学） 技術フェロー 浅野 良晴（信州大学",
                  u"北海道東海大学芸術工学部建築学科 助教授・工修",
                  u"フエロー Ph.D 工博 中央大学理工学部特任教授",
                  u"日本マクロエンジニアリング学会正会員"):
            self.assertTrue(has_jp_role_mark(s), s)
            self.assertFalse(has_jp_role_mark(clean_affiliation_text(s)), s)

    def test_submission_rule_sentence_is_fake_affiliation(self):
        # 02467: 投稿资格说明被当成机构, 属「整条其实是正文」第③类
        s = u"筆頭著者は本学会正会員および企業会員の社員に限る．ただし，共著者は会員外も可．"
        self.assertTrue(is_fake_affiliation(s))
        self.assertEqual(clean_affiliations([s]), [])

    def test_folded_dedup_but_not_substring_dedup(self):
        # 空白/全半角符号/异体字差异视同一条(01304「Khon Kaen」vs「KhonKaen」实证)
        self.assertEqual(clean_affiliations([u"Khon Kaen University, Khon Kaen, Thailand",
                                             u"Khon Kaen University, KhonKaen, Thailand"]),
                         [u"Khon Kaen University, Khon Kaen, Thailand"])
        # 包含式会误删: 这两条是两所学校
        affs = [u"Univ. of Tokyo", u"KYOKUGEN, Osaka Univ., ISSP, the Univ. of Tokyo"]
        self.assertEqual(clean_affiliations(affs), affs)


if __name__ == "__main__":
    unittest.main()
