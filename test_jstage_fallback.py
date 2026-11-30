# -*- coding: utf-8 -*-
"""J-STAGE 刊代码 -> 官方刊名 的兜底规则(2026-11-30)。

边界很清楚: **只在 journal 为空时填**, 有值一律不动(官方表是"登记名",
不随年份变, 覆盖会把年代错配灌进已抽对的篇)。
"""
import json
import os
import tempfile
import unittest

from metapy import doc_quality


def _doc(tmp, name, text="本文"):
    dd = os.path.join(tmp, name)
    os.makedirs(os.path.join(dd, "unified"), exist_ok=True)
    with open(os.path.join(dd, "unified", "page_0.json"), "w", encoding="utf-8") as fh:
        json.dump({"unified": [{"main_text": text, "type": "Text"}]}, fh,
                  ensure_ascii=False)
    return dd


class JstageCodeTest(unittest.TestCase):
    def test_code_from_dirname(self):
        self.assertEqual(
            doc_quality.jstage_code("/x/00023_nisshoshi_113_2_113_235"), "nisshoshi")
        self.assertEqual(
            doc_quality.jstage_code("/x/01732_ieejjournal_140_11_140_736"),
            "ieejjournal")

    def test_non_jstage_names(self):
        # 老导入名: 第二段是刊名本身, 不是代码
        self.assertIsNone(doc_quality.jstage_code("/x/01_文藝言語研究_1984_犬井善壽"))
        # 键退化: 第二段是纯数字
        self.assertIsNone(doc_quality.jstage_code("/x/105_4_105_4_494"))
        # 段数不足
        self.assertIsNone(doc_quality.jstage_code("/x/12"))


class JstageFillTest(unittest.TestCase):
    def test_fill_empty_journal(self):
        with tempfile.TemporaryDirectory() as tmp:
            dd = _doc(tmp, "00023_nisshoshi_113_2_113_235")
            meta, info = doc_quality.repair_metadata({"journal": {"value": None}}, dd)
            self.assertEqual(meta["journal"]["value"], "日本消化器病学会雑誌")
            self.assertEqual(meta["journal"]["confidence"]["source"], "jstage_code")
            self.assertEqual(meta["journal"]["confidence"]["level"], "mid")
            self.assertTrue(meta["journal"].get("fallback"))
            self.assertTrue(info["changed"])
            self.assertIn("journal_from_code", meta["quality"]["flags"])
            self.assertNotIn("journal_missing", meta["quality"]["flags"])

    def test_fill_also_sets_journal_en(self):
        with tempfile.TemporaryDirectory() as tmp:
            dd = _doc(tmp, "00023_nisshoshi_113_2_113_235")
            meta, _ = doc_quality.repair_metadata({}, dd)
            self.assertEqual(meta["journal_en"]["value"],
                             "Nippon Shokakibyo Gakkai Zasshi")
            self.assertEqual(meta["journal_en"]["confidence"]["source"], "jstage_code")

    def test_never_overwrites_existing(self):
        # 00619 实况: 页眉给出 水土の知, 官方登记名是 農業農村工学会誌。
        # 抽到了就保留抽到的, 不能被"登记名"覆盖。
        with tempfile.TemporaryDirectory() as tmp:
            dd = _doc(tmp, "00619_jjsidre_87_12_87_1103")
            meta, _ = doc_quality.repair_metadata(
                {"journal": {"value": "水土の知"}}, dd)
            self.assertEqual(meta["journal"]["value"], "水土の知")
            self.assertNotIn("journal_from_code", meta["quality"]["flags"])

    def test_unknown_code_leaves_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            dd = _doc(tmp, "00123_supplement2_1_2_3")
            meta, _ = doc_quality.repair_metadata({"journal": {"value": None}}, dd)
            self.assertIsNone(meta["journal"]["value"])
            self.assertIn("journal_missing", meta["quality"]["flags"])

    def test_missing_dict_does_not_crash(self):
        saved = doc_quality._JSTAGE_DICT
        doc_quality._JSTAGE_DICT = {}
        try:
            with tempfile.TemporaryDirectory() as tmp:
                dd = _doc(tmp, "00023_nisshoshi_113_2_113_235")
                meta, _ = doc_quality.repair_metadata({}, dd)
                self.assertIsNone((meta.get("journal") or {}).get("value"))
                self.assertNotIn("journal_from_code", meta["quality"]["flags"])
        finally:
            doc_quality._JSTAGE_DICT = saved


class JstageDictIntegrityTest(unittest.TestCase):
    """字典本体: 至少得有全库用得到的刊代码, 且字段齐全。"""

    def test_dict_loaded(self):
        d = doc_quality._load_jstage_dict()
        self.assertGreater(len(d), 2000)
        for code in ("jjsidre", "jpsgaiyo", "nisshoshi", "mgkk"):
            self.assertIn(code, d)
            self.assertTrue(d[code].get("ja"))

    def test_every_entry_has_ja(self):
        d = doc_quality._load_jstage_dict()
        bad = [k for k, v in d.items() if not (v.get("ja") or v.get("en"))]
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
