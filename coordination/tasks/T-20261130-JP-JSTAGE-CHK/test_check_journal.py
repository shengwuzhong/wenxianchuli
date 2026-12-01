#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""抽检判据的单元测试(不联网, 用假 HTML)。

判据松紧直接决定"正确率"这个数字可不可信, 所以把它钉住:
  - 日英双题必须互认(否则同一篇被判成"落到别的文章")
  - 予稿集页面无刊名时, 只有代码一致 + 题名对得上(或同场次邻篇)才算间接证据
  - 页面给出**另一个**刊名时必须是错值, 不能被 OCR 命中糊过去

跑: python -m unittest discover 不会收它(不在包内), 直接
    python coordination/tasks/T-20261130-JP-JSTAGE-CHK/test_check_journal.py
"""
import io
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check_journal_sample as C  # noqa: E402


def html(cj="", ct="", code=""):
    parts = ['<html><head>']
    if cj:
        parts.append('<meta name="citation_journal_title" content="%s">' % cj)
    if ct:
        parts.append('<meta name="citation_title" content="%s">' % ct)
    if code:
        parts.append('<meta name="journal_code" content="%s">' % code)
    parts.append('</head><body></body></html>')
    return "".join(parts)


def rec(journal, title="", title_en="", code="jpsgaiyo"):
    return {"doc": "00001_%s_10_2_10_1" % code, "zone": "out", "code": code,
            "vol": "10", "issue": "2", "artid": "10_1",
            "journal": journal, "title": title, "title_en": title_en}


class TitleMatchTest(unittest.TestCase):

    def test_identical(self):
        self.assertTrue(C._title_match("音波の伝播特性", "音波の伝播特性"))

    def test_dash_and_fullwidth_normalised(self):
        # -2℃(U+2212) 与 -2°C 必须视为同一题名
        self.assertTrue(C._title_match(u"-2℃ 貯蔵終了後のニンニク",
                                       u"\u22122\u00b0C 貯蔵終了後のニンニク"))

    def test_different_papers_rejected(self):
        self.assertFalse(C._title_match(u"27aXH-10 音波の伝播特性を使った測定",
                                        u"27aXH-9 水素原子・分子衝突輻射モデル"))

    def test_same_session_detected(self):
        self.assertTrue(C.same_session(u"27aXH-10 音波の伝播特性", u"27aXH-9 水素原子"))
        self.assertFalse(C.same_session(u"27aXH-10 A", u"25pXW-1 B"))


class ClassifyTest(unittest.TestCase):

    def test_direct_hit(self):
        r = rec(u"日本物理学会講演概要集", u"音波の伝播特性")
        v, d = C.classify(r, html(cj=u"日本物理学会講演概要集", ct=u"音波の伝播特性"))
        self.assertEqual(v, u"正确")

    def test_indirect_when_page_has_landed_on_the_article_but_no_name(self):
        # 予稿集页只有 journal_code: 代码一致 + 题名一致 => 间接
        r = rec(u"日本物理学会講演概要集", u"音波の伝播特性")
        v, _ = C.classify(r, html(ct=u"音波の伝播特性", code="jpsgaiyo"))
        self.assertEqual(v, u"正确(间接)")

    def test_session_neighbour(self):
        r = rec(u"日本物理学会講演概要集", u"27aXH-10 音波の伝播特性")
        v, _ = C.classify(r, html(ct=u"27aXH-9 水素原子・分子衝突", code="jpsgaiyo"))
        self.assertEqual(v, u"正确(同场邻篇)")

    def test_english_page_title_matches_japanese_metadata(self):
        # 日英双题: 文章页给英文题, metadata 只有日文题 -> 用 title_en 互认
        r = rec(u"日本航海学会論文集", u"AISを用いた船舶交通状況調査",
                title_en="Investigation of the marine traffic in Hyuganada")
        v, _ = C.classify(r, html(cj=u"日本航海学会論文集",
                                  ct="Investigation of the marine traffic in Hyuganada by AIS"))
        self.assertEqual(v, u"正确")

    def test_wrong_journal_is_wrong_value(self):
        # 两边打架且首页没有我们的刊名时, 不能默认自己正确
        r = rec(u"日本物理学会講演概要集", u"音波の伝播特性")
        v, d = C.classify(r, html(cj=u"応用物理", ct=u"音波の伝播特性"),
                          head_text=u"まったく関係のない本文")
        self.assertEqual(v, u"错值")

    def test_ocr_wins_when_page_gives_english_name(self):
        # 实证 00833: 文章页给英文名, 首页 OCR 印日文官名 -> 记正确(OCR)
        r = rec(u"熱測定", u"音波の伝播特性")
        v, _ = C.classify(r, html(cj="Netsu Sokutei", ct=u"音波の伝播特性"),
                          head_text=u"熱 測 定 第29巻")
        self.assertEqual(v, u"正确(OCR)")

    def test_ocr_rescues_when_page_unreachable(self):
        r = rec(u"日本内科学会雑誌", u"症例報告")
        v, _ = C.classify(r, "", head_text=u"日 本 内 科 学 会 雑 誌 第113巻")
        self.assertEqual(v, u"正确(OCR)")

    def test_nothing_known_is_unjudged(self):
        r = rec(u"日本内科学会雑誌", u"症例報告")
        v, _ = C.classify(r, "", head_text=u"まったく関係のない本文")
        self.assertEqual(v, u"无法判定")


if __name__ == "__main__":
    unittest.main()
