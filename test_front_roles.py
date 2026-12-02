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
                  u"日本マクロエンジニアリング学会正会員",
                  # 2026-12-01[JP-AUTHORS-FIX] 扩表后的新形态也要自洽
                  u"正会员 博（工） 東京海洋大学助教 海洋科学部",
                  u"博（工） 信州大学准教授 工学部土木工学科",
                  u"修（工）東日本旅客鉄道",
                  u"学士 中央大学大学院 理工学研究科土木工学専攻",
                  u"会員, 国立研究開発法人農業・食品産業技術総合研究機構"):
            self.assertTrue(has_jp_role_mark(s), s)
            self.assertFalse(has_jp_role_mark(clean_affiliation_text(s)), s)

    def test_simplified_member_and_degree_abbr(self):
        """简体「会员」与学位括号缩写（工单 §3 点名的 4 篇）。

        00716 是简体论文, 机构行写「正会员 博（工） …」—— 繁体词表里的「正会員」匹配不到,
        `博（工）` 也不等于词表里的全称「博士（工学）」, 于是两样都残留。
        """
        self.assertEqual(clean_affiliation_text(u"正会员 博（工） 東京海洋大学助教 海洋科学部"),
                         u"東京海洋大学助教 海洋科学部")   # 00716
        self.assertEqual(clean_affiliation_text(u"博（工） 信州大学准教授 工学部土木工学科"),
                         u"信州大学准教授 工学部土木工学科")  # 02344
        self.assertEqual(clean_affiliation_text(u"修（工）東日本旅客鉄道"),
                         u"東日本旅客鉄道")                  # 00856
        self.assertEqual(clean_affiliation_text(u"博（農）九州大学大学院助教 農学研究院付属水産研究所"),
                         u"九州大学大学院助教 農学研究院付属水産研究所")
        # 半角括号形态在 affiliations_normalized 里(01991 的「正会員 博(工) …」)
        self.assertEqual(clean_affiliation_text(u"正会員 博(工) 徳島大学大学院教授"),
                         u"徳島大学大学院教授")

    def test_degree_abbr_truncated_right_paren(self):
        """01305 的右括号被 OCR 截掉: 「主任研究員 博士(工学」也要剥净。

        右括号可选只放宽给「博」; 若对「学」也放宽, 「大学（工学部）」会被「学（工」
        吃掉半截 —— 下面两条是那对反例。
        """
        self.assertEqual(clean_affiliation_text(u"鹿島建設技術研究所, 主任研究員 博士(工学"),
                         u"鹿島建設技術研究所, 主任研究員")
        self.assertEqual(clean_affiliation_text(u"東京大学大学院工学系研究科"),
                         u"東京大学大学院工学系研究科")
        self.assertEqual(clean_affiliation_text(u"日本大学（工学部）建築学科"),
                         u"日本大学（工学部）建築学科")

    def test_bare_degree_right_boundary(self):
        """裸「学士/修士/博士」: 后跟空白或标点才是身份标记, 后跟「課程/後期」是课程名。"""
        self.assertEqual(clean_affiliation_text(u"学士 中央大学大学院 理工学研究科土木工学専攻"),
                         u"中央大学大学院 理工学研究科土木工学専攻")     # 00766
        for s in (u"京都大学大学院工学研究科建築学専攻 博士課程",
                  u"理工学研究科博士後期課程 物質工学専攻",
                  u"宇宙工学専攻修士課程修了(現 川崎重工業株式会社)"):
            self.assertEqual(clean_affiliation_text(s), s)
            self.assertFalse(has_jp_role_mark(s))
        # 作者名里带「博」+ 括号机构, 不是学位标记(00235 属作者行误入, 另案)
        self.assertEqual(clean_affiliation_text(u"吉野 博（東北大学）"), u"吉野 博（東北大学）")

    def test_table_and_polite_sentence_are_fake(self):
        """两类"整条不是机构"的漏网: OCR 表格块、讲体句(01868 / 01206)。"""
        self.assertTrue(is_fake_affiliation(u"<table><tr><td>事務局</td><td>電話番号</td></tr>"))
        self.assertTrue(is_fake_affiliation(
            u"Tony 君は医学物理の修士を取り，現在，研究を続けています。現在の所属は下記のとおりです。"))
        self.assertFalse(is_fake_affiliation(u"東京海洋大学助教 海洋科学部"))
        self.assertFalse(is_fake_affiliation(u"国立研究開発法人農業・食品産業技術総合研究機構"))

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


class AffilRecallFormsTest(unittest.TestCase):
    """T-20261202-JP-AFFIL-RECALL: 四类「原文有机构但抽不出」的首页形态。

    每条都来自实测文档(编号标在注释里), 断言到 affiliations 字段。
    """

    def setUp(self):
        import json
        import os
        import shutil
        import tempfile
        self._json = json
        self._os = os
        self._shutil = shutil
        self.tmp = tempfile.mkdtemp(prefix="affil_recall_")
        self.doc = "doc_affil"
        os.makedirs(os.path.join(self.tmp, self.doc, "unified"))

    def tearDown(self):
        self._shutil.rmtree(self.tmp, ignore_errors=True)

    def _page(self, blocks):
        uni = [{"uid": "u0_%d" % i, "page": 1, "box": [60, y, 1100, y + 30],
                "type": ty, "main_text": txt}
               for i, (ty, y, txt) in enumerate(blocks)]
        self._json.dump({"doc": self.doc, "page": 0, "w": 1200, "h": 1700,
                         "in_ref": False, "unified": uni},
                        open(self._os.path.join(self.tmp, self.doc, "unified", "page_0.json"),
                             "w", encoding="utf-8"), ensure_ascii=False)

    def _run(self):
        from metapy import front
        import io
        import sys
        buf, old = io.StringIO(), sys.stdout
        sys.stdout = buf
        try:
            front.front_doc(self.doc, self.tmp)
        finally:
            sys.stdout = old
        m = self._json.load(open(self._os.path.join(self.tmp, self.doc, "metadata.json"),
                                 encoding="utf-8"))
        return m.get("affiliations") or []

    def test_html_sup_marker_footnote(self):
        # 00796 形态: '<sup>1）</sup>福岡大学 理学部 地球圏科学科'
        self._page([
            ("Section-header", 100, u"海底堆積物の地球化学"),
            ("Text", 200, u"〇山田 太郎"),
            ("Footnote", 1500, u"<sup>1）</sup>福岡大学 理学部\u3000地球圏科学科"),
        ])
        self.assertIn(u"福岡大学 理学部 地球圏科学科", self._run())

    def test_markerless_footnote_with_roman_name(self):
        # 00032 形态: 'Katsuhiro YAMAMOTO 大阪府教育センター科学教育部 主任研究員'
        self._page([
            ("Section-header", 100, u"屋久島の河川の水質調査"),
            ("Text", 200, u"山本 勝博*, 中井 精一"),
            ("Footnote", 1500, u"Katsuhiro YAMAMOTO 大阪府教育センター科学教育部 主任研究員"),
        ])
        got = self._run()
        self.assertTrue(any(u"大阪府教育センター" in x for x in got), got)
        self.assertFalse(any(x.startswith(u"Katsuhiro") for x in got), got)

    def test_parenthesized_affil_on_author_line_with_spaced_cjk(self):
        # 00010 形态: '企画・司会・指定討論者 藤 田 哲 也 (法 政 大 学）'
        self._page([
            ("Section-header", 100, u"協同学習の対話"),
            ("Text", 200, u"話題提供者 市 川 伸 一 (東 京 大 学）"),
        ])
        self.assertIn(u"東京大学", self._run())

    def test_address_and_member_marks_are_stripped(self):
        # 52_230302 形态: '東京大学大学院理学系研究科, 〒113-0033 東京都文京区本郷7-3-1'
        self._page([
            ("Section-header", 100, u"中性子回折による構造解析"),
            ("Text", 200, u"○正 山田 太郎 (東京大学大学院理学系研究科)"),
            ("Footnote", 1500, u"1) 東京大学大学院理学系研究科, 〒113-0033 東京都文京区本郷7-3-1"),
        ])
        got = self._run()
        self.assertTrue(got)
        self.assertFalse([x for x in got if u"〒" in x or u"正" == x[:1]], got)

    def test_prose_sentence_is_not_an_affiliation(self):
        # 02481 形态: 正文句子里的「高校」不能被当机构
        self._page([
            ("Section-header", 100, u"高校化学の生徒実験"),
            ("Text", 200, u"山田 太郎"),
            ("Footnote", 1500,
             u"私たちは，高校化学指導要領の範囲のテーマをとりあげて，スモールスケールの生徒実験を"
             u"開発している。さまざまなバリエーションがあるが，ここではいくつか代表的な例を示す。"),
        ])
        self.assertEqual(self._run(), [])


class AuthorEntryFilterTest(unittest.TestCase):
    """作者条目闸门(2026-12-02, T-20261202-JP-AUTHOR-VALUE)。

    值级只有 44.7% 的成因: P99.1/R82.8 说明作者找得到, 但串里混着关键词/正文/机构/地名碎片,
    多一条整篇多重集就不等。每条用例都来自实测产物, doc 号标在注释里。
    """

    def test_role_prefix_stripped(self):
        from metapy.front import filter_author_entries
        # 00052 '非 高橋 有亮' 是日本机械学会的 非会員/正会員/学生会員 缩写
        names = [x["name"] for x in filter_author_entries(
            [{"name": u"非 高橋 有亮"}, {"name": u"正 山浦 弘"},
             {"name": u"学 齊藤 正利"}, {"name": u"院長 野村良彦"}])]
        self.assertEqual(names, [u"高橋 有亮", u"山浦 弘", u"齊藤 正利", u"野村良彦"])

    def test_affiliation_fragment_dropped(self):
        from metapy.front import _author_entry_clean
        # 00048 '岡山大院自然/京大工院'、01279 '開発課/事業部'、01433 '消化器内科学'
        for nm in (u"岡山大院自然", u"京大工院", u"開発課", u"事業部",
                   u"保健医学講座", u"咽喉科学教室", u"慶応大医"):
            self.assertEqual(_author_entry_clean(nm), "", nm)

    def test_place_and_struct_words_dropped(self):
        from metapy.front import _author_entry_clean
        # 00054 'Japan/Sciencesystems/Co./Ltd'、00621 'Kyotanabe/Japan'、01727 'Setagaya-ku'
        for nm in (u"Japan", u"Shanghai", u"P.R. China", u"Kyotanabe", u"Setagaya-ku",
                   u"Ltd", u"Co.", u"Summary", u"Methods", u"Senior Members"):
            self.assertEqual(_author_entry_clean(nm), "", nm)

    def test_sentence_fragment_dropped(self):
        from metapy.front import _author_entry_clean
        # 00005 '本報告は'、00032 '屋久島は'、02180 '香港政府は'、01907 '解体し'
        for nm in (u"本報告は", u"屋久島は", u"香港政府は", u"解体し", u"ー ー"):
            self.assertEqual(_author_entry_clean(nm), "", nm)

    def test_keyword_entries_dropped(self):
        from metapy.front import filter_author_entries, collect_keyword_set
        # 00539/00084: 作者区被扩到关键词行, 关键词词条单独成条
        meta = {"keywords": [u"多糖類", u"嗜好性"], "keywords_auto": [u"テクスチャー"]}
        kw = collect_keyword_set(meta)
        got = filter_author_entries([{"name": u"森 友彦"}, {"name": u"多糖類"},
                                     {"name": u"テクスチャー"}], kw)
        self.assertEqual([x["name"] for x in got], [u"森 友彦"])

    def test_keyword_line_tail_only(self):
        from metapy.front import collect_keyword_set
        # 00222 关键词行前面粘着作者行: 只取 'キーワード：' 之后的部分
        meta = {"keywords_lines": [u"Masaki IWAFUNE （Kagoshima Univ.）キーワード：噴火警戒範囲，活火山"]}
        kw = collect_keyword_set(meta)
        self.assertIn(u"噴火警戒範囲", kw)
        self.assertNotIn(u"masakiiwafune", kw)

    def test_never_empty_the_list(self):
        from metapy.front import filter_author_entries
        # 00139 'Meguro/Japan' / 00881 'Mahasarakham/Thailand': 整份都是碎片时保留原表,
        # 清空会把「有候选」变成「没候选」, 伤召回口径而不改值级。
        orig = [{"name": u"Meguro"}, {"name": u"Japan"}]
        self.assertEqual(filter_author_entries(orig), orig)

    def test_real_names_kept(self):
        from metapy.front import _author_entry_clean
        for n in (u"田中 淳", u"吉原敬嗣", u"KANAZAWA, Yu", u"Shoji IMAI",
                  u"Apichaya Lilavanichakul", u"小 川 浩 昭"):
            self.assertEqual(_author_entry_clean(n), n, n)

    def test_comma_surname_first_single_author(self):
        # 00536: 'KANAZAWA, Yu' 是姓在前的单个作者, 旧逻辑拆成两条
        parsed = _parse_author_line(u"KANAZAWA, Yu", {}, {})
        self.assertEqual([x["name"] for x in parsed], [u"KANAZAWA, Yu"])


class AffilUnitBodyTest(unittest.TestCase):
    """机构条目只留本体(2026-12-02, T-20261202-JP-AFFIL-VALUE)。

    金标记的是「原文那一行的机构串」, pred 常把同义英译/作者名/正文粘进来。
    这里锁三件事: 砍英译、剥人名前缀、剔噪声条 —— 且**不许**动英文机构与真机构名。
    """

    def test_bilingual_tail_cut(self):
        from metapy.common import affil_unit_body
        self.assertEqual(
            affil_unit_body(u"東京農工大学 Tokyo University of Agriculture and Technology"),
            u"東京農工大学")                      # 00141
        self.assertEqual(
            affil_unit_body(u"高エネルギー加速器研究機構 KEK, High Energy Accelerator Research Organization"),
            u"高エネルギー加速器研究機構")          # 01310

    def test_company_name_with_latin_not_cut(self):
        from metapy.common import affil_unit_body
        # 00570: 公司名里的拉丁词不是英译, 砍了只剩 '株式会社'
        s = u"株式会社 IHI フォイトペーパーテクノロジー"
        self.assertEqual(affil_unit_body(s), s)
        # 片假名在尾巴里 → 不是纯拉丁英译(02185 类形态)
        s2 = u"東京医科大学教育 IR センター, Institutional Research Center, Tokyo Medical University"
        self.assertEqual(affil_unit_body(s2), s2)

    def test_english_affiliation_untouched(self):
        from metapy.common import affil_unit_body
        for s in (u"Department of Chemistry, Faculty of Science, The University of Tokyo",
                  u"Dental School, University of Padova, Padova, Italy"):
            self.assertEqual(affil_unit_body(s), s)

    def test_leading_person_stripped(self):
        from metapy.common import affil_unit_body
        self.assertEqual(affil_unit_body(u"Atsushi Yoshida, 南山大学国際教養学部, Faculty of Global Liberal Studies, Nanzan University."),
                         u"南山大学国際教養学部")        # 00461
        self.assertEqual(affil_unit_body(u"Professor, Tsukuba University of Technology"),
                         u"Tsukuba University of Technology")   # 00152

    def test_noise_rows(self):
        from metapy.common import is_affil_noise
        for s in (u".", u"ー ー", u"論文別刷請求先", u"別刷請求先：",
                  u"Yusuke TAKAHASHI, Takashi NAKAZAWA"):
            self.assertTrue(is_affil_noise(s), s)
        for s in (u"東京大学", u"CEAサクレー", u"レノボジャパン", u"Shin-ichi TAKEHIRO, Kyoto University"):
            self.assertFalse(is_affil_noise(s), s)
