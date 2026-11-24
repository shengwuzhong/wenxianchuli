# -*- coding: utf-8 -*-
"""日文作者行角色前缀/多作者切分回归(2026-11-24)。"""
import unittest

from metapy.front import _parse_author_line
from metapy.doc_quality import repair_authors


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


if __name__ == "__main__":
    unittest.main()
