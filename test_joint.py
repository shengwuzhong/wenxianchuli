# -*- coding: utf-8 -*-
"""metapy.joint / metapy.ledger 单元测试（联合求解骨架）。"""
import unittest

from metapy import joint as J
from metapy import ledger as L


def _meta(**kw):
    return {k: {"value": v} for k, v in kw.items()}


class LedgerTest(unittest.TestCase):
    def test_add_and_expected(self):
        led = L.Ledger()
        led.add("活断層研究", 2025, "63", weight=3)
        self.assertEqual(led.expected("活断層研究", 2025), {"63": 9})
        # 相邻年按 1/2 权重
        self.assertEqual(led.expected("活断層研究", 2026), {"63": 6})

    def test_build_only_multi_support(self):
        pairs = [
            (_meta(journal="A誌", year=2020), {"issue": {"volume_candidates": {"vol:12": [0, 1]}}}),
            (_meta(journal="A誌", year=2021), {"issue": {"volume_candidates": {"vol:13": [0]}}}),
        ]
        led = L.build_from_metadata(pairs)
        self.assertEqual(led.expected("A誌", 2020), {"12": 6})
        # 相邻年按 1/2 权重参与（卷号逐年连续）: 2021 会看到 2020 的 12
        self.assertEqual(led.expected("A誌", 2021), {"12": 4})

    def test_roundtrip(self):
        led = L.Ledger(); led.add("J", 2020, "5", 2)
        back = L.Ledger.from_json(led.to_json())
        self.assertEqual(back.expected("J", 2020), {"5": 6})


class CollectTest(unittest.TestCase):
    def test_volume_from_header_and_filename(self):
        meta = _meta(journal="J誌", year=2020)
        audit = {"issue": {"volume_candidates": {"kwan:24": [0, 1, 2]}}}
        c = J.collect(meta, audit, None, "00021_brte_24_1_24_7")
        vals = {x.value: x.source for x in c["volume"]}
        self.assertEqual(vals.get("24"), "header")
        # 同值多来源会被合并: filename 收进 evidence.sources
        ev = [x.evidence for x in c["volume"] if x.value == "24"][0]
        self.assertIn("filename", ev.get("sources", []))

    def test_year_candidates_scored(self):
        meta = _meta(journal="J", year=2019)
        audit = {"issue": {"year_header_candidates": {"2020": [0, 1]},
                           "year_candidates": {"2019": [0]}}}
        c = J.collect(meta, audit, None, "00001_x_1_1_1_1")
        scores = {x.value: x.score for x in c["year"]}
        self.assertGreater(scores["2020"], scores["2019"])

    def test_pages_interval_validated(self):
        meta = _meta(journal="J", year=2020)
        audit = {"issue": {"pages_candidates": {"7-12": [0, 1], "12-7": [0], "1000-1200": [0]}}}
        c = J.collect(meta, audit, None, "00001_x_1_1_1_1")
        self.assertEqual([x.value for x in c["pages"]], ["7-12"])


class SolveTest(unittest.TestCase):
    def test_only_fill_keeps_existing(self):
        meta = _meta(journal="J", year=2020, volume="9")
        audit = {"issue": {"volume_candidates": {"kwan:24": [0, 1, 2]}}}
        res = J.solve(meta, audit, None, "00001_x_1_1_1_1")
        self.assertEqual(res["volume"]["value"], "9")
        self.assertTrue(res["volume"]["kept_current"])
        self.assertEqual(res["volume"]["would_be"]["value"], "24")

    def test_fill_empty_volume(self):
        meta = _meta(journal="J", year=2020, volume=None)
        audit = {"issue": {"volume_candidates": {"kwan:24": [0, 1, 2]}}}
        res = J.solve(meta, audit, None, "00001_x_1_1_1_1")
        self.assertEqual(res["volume"]["value"], "24")
        self.assertEqual(res["volume"]["source"], "header")

    def test_volume_issue_conflict_resolved(self):
        meta = _meta(journal="J", year=2020)
        audit = {"issue": {"volume_candidates": {"kwan:63": [0, 1, 2]},
                           "issue_candidates": {"63": [0]}}}
        res = J.solve(meta, audit, None, "00001_x_1_1_1_1")
        self.assertNotEqual(res["volume"]["value"], res["issue"]["value"])

    def test_ledger_fills_missing_volume(self):
        led = L.Ledger(); led.add("J", 2020, "5", 3)
        meta = _meta(journal="J", year=2020, volume=None)
        res = J.solve(meta, {"issue": {}}, led, "00001_x_1_1_1_1")
        self.assertEqual(res["volume"]["value"], "5")
        self.assertEqual(res["volume"]["source"], "ledger")

    def test_conflict_reported_on_tie(self):
        meta = _meta(journal="J", year=2020)
        audit = {"issue": {"volume_candidates": {"kwan:24": [0], "vol:25": [0]}}}
        res = J.solve(meta, audit, None, "00001_x_1_1_1_1")
        self.assertIsNotNone(res["volume"]["conflict"])


if __name__ == "__main__":
    unittest.main()
