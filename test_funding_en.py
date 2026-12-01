# -*- coding: utf-8 -*-
"""英文致谢的资助抽取回归测试（2026-12-01）。

背景：全库 45 篇含英文致谢句式（"This work was supported by ..."）的文档中，20 篇
funding 为空 —— `_FUNDING_TRIGGER` 只认韩日句式，英文一律漏掉。
证据与口径见 `coordination/eval/negative50/README.md`。
"""
import unittest

from metapy import entity


def _blocks(*texts):
    return [{"page": 1, "uid": "u%d" % i, "type": "Text", "text": t, "box": None}
            for i, t in enumerate(texts)]


class EnglishAckTest(unittest.TestCase):
    def test_grant_in_aid_sentence_is_funding(self):
        s = ("This work was supported by Grant-in-Aid for Scientific Research (C) "
             "from the Ministry of Education, Culture, Sports, Science and Technology.")
        self.assertTrue(entity._is_funding_sent(s))

    def test_jsps_kakenhi_sentence_is_funding(self):
        self.assertTrue(entity._is_funding_sent(
            "This study was supported by JSPS KAKENHI Grant Number 18K06609."))

    def test_plain_supported_by_data_is_not_funding(self):
        # 只有 supported 而没有机构/项目/编号 -> 普通正文
        self.assertFalse(entity._is_funding_sent(
            "The hypothesis is supported by the data shown in Table 2."))

    def test_extract_returns_agency_and_program(self):
        recs = entity._extract_funding(_blocks(
            "This work was supported by Grant-in-Aid for Scientific Research (C) "
            "from the Ministry of Education, Culture, Sports, Science and Technology."))
        self.assertTrue(recs, recs)
        joined = " ".join(str(r.get("name")) for r in recs)
        self.assertIn("Ministry of Education", joined)

    def test_sentence_split_keeps_no_abbreviation(self):
        s = "supported by a grant (No. 2022YQ058) from the commission."
        parts = entity._split_sents(s)
        self.assertTrue(any("2022YQ058" in p for p in parts), parts)

    def test_grant_number_is_stripped_of_wrapper(self):
        recs = entity._extract_funding(_blocks(
            "This study was supported in part by a grant-in-aid for Scientific Research "
            "(No. C20590829) from the Ministry of Education."))
        nums = [r.get("grant_no") for r in recs if r.get("grant_no")]
        self.assertTrue(all(not n.startswith("(") and not n.endswith(")") for n in nums), nums)
        self.assertIn("C20590829", nums)

    def test_pure_year_parenthesis_is_not_grant_number(self):
        # 实证: neg50 的 01291 / 00518 曾把 "(1979)"/"(2013)" 误当课题号
        recs = entity._extract_funding(_blocks(
            "文部科学省の施策は(2013)年に始まった。本研究は文部科学省の支援を受けた。"))
        nums = [r.get("grant_no") for r in recs if r.get("grant_no")]
        self.assertNotIn("2013", [str(n).strip("()") for n in nums], nums)


if __name__ == "__main__":
    unittest.main()
