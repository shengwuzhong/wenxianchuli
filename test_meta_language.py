# -*- coding: utf-8 -*-
"""主项/补充分离的抽取层契约(2026-11-26)。

用户口径:
  1) 日文文献的主项必须是日文原文, 英文只能当补充 —— 英文摘要不得写进 abstract;
  2) 推定关键词不得占主项 keywords, 只留 keywords_auto;
  3) 英文作者行/机构地址/公式/参考文献行不得冒充 title_en;
  4) 英文摘要起点不得是机构地址或通讯作者行。
"""
import io
import json
import os
import shutil
import tempfile
import unittest

from metapy.common import (is_address_line, is_contact_line, is_formula_line,
                           is_reference_line, looks_like_author_line)
from metapy.doc_quality import repair_metadata
from metapy.ja_keywords import ensure_keywords


class AuthorLineTest(unittest.TestCase):
    def test_author_lines_are_detected(self):
        for s in (
            "Hiroyasu ISHIKAWA , Shinya MIYAHARA and Yoshio YOSHIZAWA $ ^{3}",   # 00256
            "Masashi Toda, ^{*1} Junichi Akita, ^{*2} Shigeru Sakurazawa, ^{*1} Kunio Iwata ^{*1} and",
            "HASEGAWA, M.  ^{1*} , AZEGAMI, K.  ^{2} , YOSHIDA, H.  ^{3}  and OTANI, N.",
            "Y. Inose  ^{A}, T. Ohtsuki  ^{A,B}, H. Kunugita  ^{A,B}, K. Ema  ^{A,B}",
            "Satoru YONEYAMA and Keisuke IIZUKA",
            "Received March 24, 2008 and accepted in revised form August 12, 2008",
        ):
            self.assertTrue(looks_like_author_line(s), s)

    def test_real_titles_are_not_author_lines(self):
        for s in (
            "Experimental Study of Sodium/Carbon Dioxide Reaction",
            "Effects of Sodium and Carbon Dioxide on Growth",
            # 带注册商标/化学式的正题名: 单个 LaTeX 上标不算作者证据(实测误杀 4 篇)
            u"Performance of automated fecal occult blood test analyzer “HM-JACKarc $ ^{\\circledR} $”",
            "Pressure Dependence of Superconductivity on Li_{2}Pd_{3}B and Li_{2}Pt",
            "ASSOCIATION BETWEEN DELIVERY AND MENOPAUSE, AND ARTERIOSCLEROSIS",
            # 正题名里带 Received 这个词
            "Statistical Models and ML Positioning Using Received Signal Powers",
            "Ion Pairing-Driven Approach to Control Regioselectivity in Aromatic $ C(sp^{2})-H $ Boronic Acids",
        ):
            self.assertFalse(looks_like_author_line(s), s)


class NonTitleLineTest(unittest.TestCase):
    def test_address(self):
        self.assertTrue(is_address_line(
            "4002 Narita-cho, Oarai-machi, Higashi-ibaraki-gun Ibaraki 311-1393, Japan"))
        self.assertTrue(is_address_line("1 Shiraki, Turuga-shi, Fukui 919-1279, Japan"))
        self.assertFalse(is_address_line(
            "Supercritical carbon dioxide is being investigated as a material for cooling."))

    def test_contact_formula_reference(self):
        self.assertTrue(is_contact_line(u"^{\\dagger} Corresponding author, E-mail: a@b.ac.jp"))
        self.assertTrue(is_contact_line("FAX: 075-753-7272"))
        self.assertTrue(is_formula_line(r"$$ (u_{B},\nu_{B})=(U_{B},m\Psi_{B0}\sin mx) $$"))
        self.assertTrue(is_reference_line("[1] R. Vrijen and E. Yablonovitch, Physica E 10, 569-575 (2001)."))
        self.assertFalse(is_reference_line("Experimental Study of Sodium/Carbon Dioxide Reaction"))


class AbstractLanguageTest(unittest.TestCase):
    """英文摘要不得写进 abstract 主字段(00256 实证: 325 篇'日文摘要'其实是英文)。"""

    def setUp(self):
        self.dd = tempfile.mkdtemp(prefix="meta_lang_")

    def tearDown(self):
        shutil.rmtree(self.dd, ignore_errors=True)

    def _run(self, meta):
        out, info = repair_metadata(meta, self.dd)
        return out, info

    def test_english_abstract_not_written_into_abstract(self):
        en = "Supercritical carbon dioxide is being investigated as a cooling material."
        meta = {"title": {"value": u"ナトリウム反応の試験研究"},
                "authors": [{"name": u"石川 浩康"}],
                "abstract": {"value": None, "confidence": {"level": "empty", "source": "regex"}},
                "abstract_en": {"value": en, "page": 1,
                                "confidence": {"level": "mid", "source": "regex"}}}
        out, _ = self._run(meta)
        self.assertIsNone((out.get("abstract") or {}).get("value"))
        self.assertTrue(out["abstract"].get("fallback"))
        self.assertIn("abstract_from_en", out.get("quality_flags") or [])

    def test_existing_english_fallback_is_cleared(self):
        meta = {"title": {"value": u"題名"},
                "authors": [{"name": u"著者"}],
                "abstract": {"value": "English text from an old run", "fallback": True,
                             "confidence": {"level": "mid", "source": "abstract_en"}},
                "abstract_en": {"value": "English text from an old run"}}
        out, _ = self._run(meta)
        self.assertIsNone((out.get("abstract") or {}).get("value"))

    def test_real_japanese_abstract_is_kept(self):
        meta = {"title": {"value": u"題名"}, "authors": [{"name": u"著者"}],
                "abstract": {"value": u"本稿では実験を行い、結果を考察する。",
                             "confidence": {"level": "mid", "source": "regex"}}}
        out, _ = self._run(meta)
        self.assertEqual(out["abstract"]["value"], u"本稿では実験を行い、結果を考察する。")


class KeywordMainFieldTest(unittest.TestCase):
    def setUp(self):
        self.dd = tempfile.mkdtemp(prefix="meta_kw_")

    def tearDown(self):
        shutil.rmtree(self.dd, ignore_errors=True)

    def test_auto_keywords_do_not_take_main_field(self):
        meta = {"title": {"value": u"アプタマー技術による疾患プロテオミクス"},
                "abstract": {"value": u"血液中のタンパク質を解析する研究。"},
                "authors": [{"name": u"著者"}], "keywords": [], "keywords_lines": []}
        self.assertTrue(ensure_keywords(meta))
        self.assertEqual(meta.get("keywords_auto") and len(meta["keywords_auto"]) > 0, True)
        self.assertFalse(meta.get("keywords"))          # 主项留空, 由 presence 判"原文献无"
        self.assertEqual(meta.get("keywords_source"), "auto")

    def test_legacy_auto_keywords_are_withdrawn(self):
        meta = {"title": {"value": u"題名"}, "authors": [{"name": u"著者"}],
                "keywords": [u"反応", u"試験"], "keywords_auto": [u"反応", u"試験"],
                "keywords_source": "auto"}
        out, _ = repair_metadata(meta, self.dd)
        self.assertEqual(out.get("keywords"), [])
        self.assertEqual(out.get("keywords_source"), "auto")
        self.assertEqual(len(out.get("keywords_auto") or []), 2)


class KeywordHeadVariantTest(unittest.TestCase):
    """T-20261130-JP-KW: 关键词头词的变体与包裹形态（全库 120 篇实证）。"""

    @staticmethod
    def _parse(s, lines=None):
        from metapy import issue
        lines = lines or [s]
        got = issue._kw_parse(s, lines, 0)
        return got

    def test_sakuin_yougo_head(self):
        # 日本医学会誌的标准写法, 旧 KW_LINE 完全没有这个头词
        got = self._parse(u"索引用語：早期胃癌，画像強調内視鏡，NBI 拡大内視鏡")
        self.assertIsNotNone(got)
        self.assertFalse(got[0])                       # 日文组
        self.assertEqual(got[1][0], u"早期胃癌")
        self.assertEqual(len(got[1]), 3)

    def test_sakuin_yougo_with_em_dash(self):
        got = self._parse(u"索引用語——剝離性間質性肺炎，気管支肺胞洗浄，外科的肺生検")
        self.assertEqual(got[1][0], u"剝離性間質性肺炎")
        self.assertEqual(len(got[1]), 3)

    def test_bracket_and_bold_wrappers(self):
        # **Key words:** / 〔Key Words〕 / [キーワード] / ● Key words: / ▶ キーワード
        for s, first in ((u"**Key words:** stringhalt, baclofen", "stringhalt"),
                         (u"〔Key Words〕 内視鏡的胆管ステント，大腸ステント", u"内視鏡的胆管ステント"),
                         (u"[キーワード] GIS, 情報リテラシー", "GIS"),
                         (u"● Key words: Design Value, Sensory Intensity", "Design Value"),
                         (u"▶ キーワード 中性子回折, 高圧", u"中性子回折")):
            got = self._parse(s)
            self.assertIsNotNone(got, s)
            self.assertEqual(got[1][0], first, s)

    def test_wabun_prefixed_head(self):
        # 「和文キーワード」是「和文」+头词, 旧规则整行不认
        got = self._parse(u"和文キーワード")
        self.assertIsNotNone(got)

    def test_head_alone_takes_terms_from_next_line(self):
        # 标记独占一行、词条在下一行(00120/00212/00528 实证)
        lines = [u"キーワード", u"奈良盆地東縁断層帯，地中レーダ，スタッキング処理"]
        got = self._parse(lines[0], lines)
        self.assertEqual(got[1], [u"奈良盆地東縁断層帯", u"地中レーダ", u"スタッキング処理"])

    def test_decor_residue_is_not_a_term(self):
        # '$' '**' 之类装饰残渣不能变成词条
        got = self._parse(u"$$ < キーワード> $$ 中性子回折, 高圧")
        self.assertEqual(got[1], [u"中性子回折", u"高圧"])

    def test_plain_line_still_not_keywords(self):
        # 反例: 没有头词的正文行不得被当关键词行
        from metapy import issue
        self.assertIsNone(issue._kw_parse(u"本研究では土壌浸透とリン吸着を扱う。", [], 0))


class KeywordContinuationGuardTest(unittest.TestCase):
    """T-20261201-JP-KW-FIX: 标记独占一行时, 下一行必须「像词条」才允许入库。

    评审 must_fix 第 2 条: 旧写法 acc=="" 时无条件吞下一行, 而续行范围跨块后
    下一行常是正文/标题/机构行。这里给四类反例 + 两类正例。
    """

    @staticmethod
    def _parse(lines):
        from metapy import issue
        return issue._kw_parse(lines[0], lines, 0)

    def test_prose_sentence_is_not_swallowed(self):
        # 【目的】式的正文句子: 含句末「。」
        got = self._parse([u"キーワード",
                           u"本研究では土壌浸透とリン吸着の関係を現地観測から明らかにする。"])
        self.assertIsNotNone(got)
        self.assertEqual(got[1], [])          # 无词条 -> 调用方 continue

    def test_long_title_without_separator_is_not_swallowed(self):
        # 标题行: 无分隔符、无句末标点, 但 33 字 > 30
        title = u"深層学習を用いた橋梁点検支援システムの開発と実橋梁への適用評価"
        self.assertGreater(len(title), 30)
        got = self._parse([u"キーワード", title])
        self.assertEqual(got[1], [])

    def test_org_line_is_not_swallowed(self):
        # 机构行: 无分隔符、长度也短, 只能靠机构词挡
        got = self._parse([u"キーワード", u"東北大学大学院工学研究科"])
        self.assertEqual(got[1], [])
        got = self._parse([u"キーワード", u"信州大学 工学部"])
        self.assertEqual(got[1], [])

    def test_short_single_term_is_swallowed(self):
        got = self._parse([u"キーワード", u"深層学習"])
        self.assertEqual(got[1], [u"深層学習"])

    def test_comma_list_is_swallowed(self):
        line = u"奈良盆地東縁断層帯，地中レーダ，スタッキング処理"
        got = self._parse([u"キーワード", line])
        self.assertEqual(got[1], [u"奈良盆地東縁断層帯", u"地中レーダ", u"スタッキング処理"])

    def test_separator_terminated_acc_still_continues(self):
        # acc 以「，」结尾是明确的列表续行, 不受「像词条」闸限制(旧行为保留)
        got = self._parse([u"キーワード：深層学習，", u"橋梁点検"])
        self.assertEqual(got[1], [u"深層学習", u"橋梁点検"])


class KeywordSourceUidTest(unittest.TestCase):
    """T-20261201-JP-KW-FIX: 恢复 audit.issue.keywords.source.uid。

    viewer 用它做「点击跳到原文关键词块」; 删掉后第 2 页及以后的关键词
    退化成「只在第 1 页文本里回找」, 锚点必然落空。
    """

    def setUp(self):
        self.out = tempfile.mkdtemp(prefix="kw_uid_")
        self.doc = "doc_kw_uid"
        dd = os.path.join(self.out, self.doc)
        os.makedirs(os.path.join(dd, "unified"))
        # 第 1 页: 只有页眉(不含关键词); 关键词在第 2 页 -> 必须靠 uid 定位
        self._page(dd, 0, [("u1_0", [20, 20, 300, 40], u"土木学会論文集")])
        self._page(dd, 1, [("u2_0", [20, 100, 400, 130],
                            u"キーワード：深層学習，橋梁点検")])

    def tearDown(self):
        shutil.rmtree(self.out, ignore_errors=True)

    @staticmethod
    def _page(dd, idx, blocks):
        uni = [{"uid": uid, "page": idx + 1, "box": box, "type": "Text",
                "main_text": txt} for uid, box, txt in blocks]
        io.open(os.path.join(dd, "unified", "page_%d.json" % idx), "w",
                encoding="utf-8").write(json.dumps(
                    {"doc": "doc_kw_uid", "page": idx, "w": 600, "h": 800,
                     "in_ref": False, "unified": uni}, ensure_ascii=False))

    def test_english_head_with_cjk_items_goes_to_ja_field(self):
        # 双语刊常见「英文标签挂日文词条」(00122 实证): 不能塞进 keywords_en
        from metapy import issue
        pdata = {0: {"unified": [
            {"uid": "u0_5", "box": [10, 10, 400, 40],
             "main_text": u"〔Key Words〕 内視鏡的胆管ステント，大腸ステント"}]}}
        kws, kws_en, raw, raw_en, loc, loc_en = issue.scan_keywords(pdata, [0])
        self.assertEqual(kws, [u"内視鏡的胆管ステント", u"大腸ステント"])
        self.assertEqual(kws_en, [])
        self.assertEqual(loc, {"page": 1, "uid": "u0_5"})

    def test_source_uid_points_to_keyword_block(self):
        from metapy import issue
        issue.issue_doc(self.doc, self.out)
        dd = os.path.join(self.out, self.doc)
        a = json.load(io.open(os.path.join(dd, "metadata_audit.json"), encoding="utf-8"))
        src = ((a.get("issue") or {}).get("keywords") or {}).get("source") or {}
        self.assertEqual(src.get("uid"), "u2_0", "非首页关键词必须带块 uid")
        self.assertEqual(src.get("page"), 2)
        m = json.load(io.open(os.path.join(dd, "metadata.json"), encoding="utf-8"))
        self.assertEqual(m.get("keywords"), [u"深層学習", u"橋梁点検"])


class KeywordRecallTest(unittest.TestCase):
    """T-20261202-JP-KW-RECALL: 115 篇「原文有关键词行但 keywords 空」的归因形态。

    逐条对应全库实证: 109 篇是**字段落位**(英文表进了 keywords_en, keywords 空),
    6 篇是真规则漏抽(连字符头词/行内标记/机构行夹层/空格连写/粘连正文)。
    """

    @staticmethod
    def _parse(lines, i=0, inline=True):
        from metapy import issue
        return issue._kw_parse(lines[i], lines, i, allow_inline=inline)

    def test_hyphenated_head_forms(self):
        # 00106 '＜Key-words＞' / 02191 'Key-words :'
        for head in (u"＜Key-words＞", u"Key-words :", u"Key‐Words:"):
            got = self._parse([head, u"Samarium sulfide, Thin films"])
            self.assertIsNotNone(got, head)
            self.assertEqual(got[1], [u"Samarium sulfide", u"Thin films"], head)

    def test_inline_head_after_author_line(self):
        # 00222: 关键词标记紧跟在作者行后, 且日/英两组连写在同一行
        lines = [u"Masaki IWAFUNE （Kagoshima Univ.）キーワード：噴火警戒範囲，活火山"
                 u"Keywords: volcanic alerts levels"]
        got = self._parse(lines)
        self.assertEqual(got[1], [u"噴火警戒範囲", u"活火山"])

    def test_inline_head_in_reference_title_is_refused(self):
        # 00530: 文献题名里的「キーワード」没有冒号, 不能当关键词行
        lines = [u"植山俊宏(2003) 「〈対話〉をキーワードにした国語科授業の改革」p.192-198"]
        self.assertIsNone(self._parse(lines))

    def test_inline_head_only_when_caller_allows(self):
        lines = [u"著者（大学）キーワード：A，B"]
        self.assertIsNone(self._parse(lines, inline=False))

    def test_affiliation_line_between_head_and_terms_is_skipped(self):
        # 01675: 'key words' → '3) 介護老人保健施設とよさと' → 真词条
        got = self._parse([u"key words", u"3) 介護老人保健施設とよさと",
                           u"転落・転倒・HDS-R・Barthel Index"])
        self.assertEqual(got[1], [u"転落", u"転倒", u"HDS-R", u"Barthel Index"])

    def test_space_separated_english_list_is_split(self):
        # 02284: 英文关键词整行空格连写, 无任何分隔符
        got = self._parse([u"Keywords: Cow mastitis Small parlour Electrical conductivity "
                           u"Statistical analysis Optimisation"])
        self.assertEqual(got[1], [u"Cow mastitis", u"Small parlour", u"Electrical conductivity",
                                  u"Statistical analysis", u"Optimisation"])

    def test_terms_glued_to_prose_are_cut_at_prose(self):
        # 00106: 词条行后半截是正文
        got = self._parse([u"＜Key-words＞",
                           u"特別支援教育, 病弱児, 自立活動, HRQOL 2011 年、中央教育審議会"
                           u"（以下、「中教審」とする。）が"])
        self.assertEqual(got[1], [u"特別支援教育", u"病弱児", u"自立活動", u"HRQOL 2011 年"])

    def test_english_only_terms_fill_main_keywords(self):
        # 原文语种主线: 英文文献的主关键词就是英文, 不能因为日文框空而归零
        from metapy import issue
        pdata = {0: {"unified": [
            {"uid": "u0_3", "box": [10, 10, 400, 40],
             "main_text": u"Keywords: absolute quantification; cancer; metabolomics"}]}}
        kws, kws_en, raw, raw_en, loc, loc_en = issue.scan_keywords(pdata, [0])
        self.assertEqual(kws, [u"absolute quantification", u"cancer", u"metabolomics"])
        self.assertEqual(kws_en, kws)
        self.assertEqual(loc, loc_en)
        self.assertEqual(loc, {"page": 1, "uid": "u0_3"})

    def test_japanese_terms_still_take_main_field(self):
        from metapy import issue
        pdata = {0: {"unified": [
            {"uid": "u0_4", "box": [10, 10, 400, 40],
             "main_text": u"キーワード：深層学習，橋梁点検"}]}}
        kws, kws_en = issue.scan_keywords(pdata, [0])[:2]
        self.assertEqual(kws, [u"深層学習", u"橋梁点検"])
        self.assertEqual(kws_en, [])


class TitleEnglishTest(unittest.TestCase):
    def setUp(self):
        self.dd = tempfile.mkdtemp(prefix="meta_title_")

    def tearDown(self):
        shutil.rmtree(self.dd, ignore_errors=True)

    def test_author_line_title_en_is_dropped(self):
        meta = {"title": {"value": u"ナトリウム/二酸化炭素反応に関する試験研究"},
                "authors": [{"name": u"石川 浩康"}],
                "title_en": {"value": "Hiroyasu ISHIKAWA , Shinya MIYAHARA and Yoshio YOSHIZAWA $ ^{3}",
                             "confidence": {"level": "low", "source": "regex"}}}
        out, _ = repair_metadata(meta, self.dd)
        self.assertIsNone((out.get("title_en") or {}).get("value"))
        self.assertIn("title_en_author_line", out.get("quality_flags") or [])

    def test_real_title_en_kept(self):
        meta = {"title": {"value": u"題名"}, "authors": [{"name": u"著者"}],
                "title_en": {"value": "Experimental Study of Sodium/Carbon Dioxide Reaction",
                             "confidence": {"level": "mid", "source": "regex"}}}
        out, _ = repair_metadata(meta, self.dd)
        self.assertEqual(out["title_en"]["value"],
                         "Experimental Study of Sodium/Carbon Dioxide Reaction")


class TitlePickContactLineTest(unittest.TestCase):
    """front._pick_title 的英文分支不许把通讯行当题名(2026-11-26 回归).

    9_1 / 5_55 实证: 首页作者块第 2 行是 '$ ^{*} $E-mail: …', 纯拉丁、长度够、
    不含 CJK/仮名 —— 逐行试选时会顶掉尾页真英文题名。后果不止 title_en:
    abs 以 t_en 为锚点, 锚错了就把正文列表当英文摘要, keywords_lines 也整段丢失。
    """

    def _page(self, blocks):
        return {"h": 1800.0, "w": 1200.0, "unified": blocks}

    @staticmethod
    def _blk(typ, text, uid, y, h=30.0):
        return {"uid": uid, "type": typ, "main_text": text,
                "box": [80.0, y, 1100.0, y + h], "readings": []}

    def test_email_line_in_author_block_is_not_title(self):
        from metapy import front
        j = self._page([
            self._blk("Page-header", "Proteome Letters 2024 ; 9 : 1-11", "u0_0", 100.0),
            self._blk("Section-header", u"LC-MS/MS によるがん主要メタボローム絶対定量系の構築", "u0_2", 226.0),
            self._blk("Text", u"金光祥臣 $ ^{*1,3} $，小林大樹 $ ^{1} $", "u0_3", 355.0),
            self._blk("Text", "$ ^{*} $E-mail: ykanemitsu@med.niigata-u.ac.jp, masakim@med.niigata-u.ac.jp", "u0_4", 420.0),
        ])
        got = front._pick_title(j, False)
        picked = (got or {}).get("main_text") or ""
        self.assertNotIn("E-mail", picked)
        self.assertNotIn("@", picked)

    def test_real_english_title_after_author_line_is_picked(self):
        from metapy import front
        j = self._page([
            self._blk("Text", u"金光祥臣 $ ^{*1,3} $，小林大樹 $ ^{1} $", "u0_3", 355.0, 80.0),
            self._blk("Text", "Experimental Study of Sodium/Carbon Dioxide Reaction", "u0_4", 440.0),
        ])
        got = front._pick_title(j, False)
        self.assertEqual((got or {}).get("main_text"),
                         "Experimental Study of Sodium/Carbon Dioxide Reaction")


class SourceLanguageAbstractTest(unittest.TestCase):
    """原文语种为主线(2026-11-26): 英文文献的主摘要就该是英文, 不能被"英文顶替"规则清空.

    00170_arfe(農林業問題研究 的英文论文) 实证: 一律清空会把对的改成错的。
    """

    def setUp(self):
        self.dd = tempfile.mkdtemp(prefix="meta_srclang_")
        os.makedirs(os.path.join(self.dd, "unified"))
        self._page("en_article", "The use of geographical indication has been applied to many "
                                 "coffee producing countries. This study estimates the economic "
                                 "impact of participation in the scheme among Japanese farmers.")

    def tearDown(self):
        shutil.rmtree(self.dd, ignore_errors=True)

    def _page(self, doc, text):
        j = {"h": 1800, "w": 1200, "unified": [
            {"uid": "u0_0", "type": "Text", "main_text": text * 6,
             "box": [80, 300, 1100, 900]}]}
        io.open(os.path.join(self.dd, "unified", "page_0.json"), "w", encoding="utf-8").write(
            json.dumps(j, ensure_ascii=False))

    def _meta(self, title, abs_en):
        return {"title": {"value": title},
                "abstract": {"value": None, "page": None, "box": None,
                             "confidence": {"level": "empty", "source": "abstract_en"},
                             "lang": None, "fallback": True},
                "abstract_en": {"value": abs_en, "page": 1, "box": [80, 600, 1100, 900],
                                "confidence": {"level": "mid", "source": "regex"}}}

    def test_english_article_keeps_english_abstract_as_main(self):
        en = "The use of geographical indication has been applied to many coffee producing countries."
        out, _ = repair_metadata(self._meta("The Economic Impact of Arabica Coffee Farmers", en), self.dd)
        self.assertEqual((out.get("abstract") or {}).get("value"), en)
        self.assertEqual(((out.get("abstract") or {}).get("confidence") or {}).get("source"),
                         "source_lang_en")
        self.assertNotIn("abstract_from_en", out.get("quality_flags") or [])

    def test_japanese_article_still_refuses_english_abstract(self):
        jp = u"奈良盆地は近畿地方中央部に位置する内陸盆地であり、東西を大和高原と生駒山地に限られる。" * 8
        self._page("jp_article", jp)
        en = "The eastern marginal fault of the Nara basin consists of east-dipping faults."
        out, _ = repair_metadata(self._meta(u"奈良盆地 東縁断層帯の極浅部変形構造", en), self.dd)
        self.assertFalse(str((out.get("abstract") or {}).get("value") or "").strip())
        self.assertIn("abstract_from_en", out.get("quality_flags") or [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
