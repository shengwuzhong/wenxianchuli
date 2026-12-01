# -*- coding: utf-8 -*-
"""NER prompt 的排除规则回归（2026-12-01）。

300 篇实测唯一误报是「論文タイトル」被当成 funding（00515 スポーツ政策学生会議（SPJ）2022）。
prompt 需同时保证：标题/会议名/奖项/页眉不算资助，但「本研究は〇〇賞の助成を受けた」仍要抽。
"""
import unittest

import ner_lite


class PromptRuleTest(unittest.TestCase):
    def test_excludes_title_and_header(self):
        p = ner_lite.PROMPT_BODY
        self.assertIn(u"論文タイトル", p)
        self.assertIn(u"ページヘッダ", p)

    def test_keeps_real_award_funding(self):
        # 「あさお賞の助成を受けました」这类句子不能被排除规则误伤
        p = ner_lite.PROMPT_BODY
        self.assertIn(u"助成を受けました", p)
        self.assertIn(u"funding として抽出", p)

    def test_schema_unchanged(self):
        self.assertEqual(tuple(ner_lite.NOMINATION_SCHEMA["items"]["properties"]["kind"]["enum"]),
                         tuple(ner_lite.KINDS))


if __name__ == "__main__":
    unittest.main()
