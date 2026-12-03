# -*- coding: utf-8 -*-
"""qc._affil_absent_by_source：机构「源缺失」判定（2026-12-02）。"""
import unittest

import qc


class AffilAbsentTest(unittest.TestCase):
    def test_no_org_on_first_two_pages(self):
        scan = {"p0": [("Section-header", "高齢者にとっての“かわいい”の概念"),
                       ("Text", "抄録 本研究では…")],
                "p1": [("Text", "本文の続き…")]}
        self.assertTrue(qc._affil_absent_by_source(scan))

    def test_org_on_p0(self):
        scan = {"p0": [("Section-header", "題名"), ("Text", "弘前学院大学社会福祉学部")], "p1": []}
        self.assertFalse(qc._affil_absent_by_source(scan))

    def test_org_on_p1_only(self):
        scan = {"p0": [("Section-header", "題名")],
                "p1": [("Text", "¹ University of Tsukuba **Abstract:** …")]}
        self.assertFalse(qc._affil_absent_by_source(scan))

    def test_english_org_keyword_variants(self):
        for t in ("Department of Physics, X University",
                  "Institute of Technology",
                  "Acme Inc.", "Acme Ltd"):
            self.assertFalse(qc._affil_absent_by_source({"p0": [("Text", t)]}), t)

    def test_empty_scan_is_absent(self):
        self.assertTrue(qc._affil_absent_by_source({}))
        self.assertTrue(qc._affil_absent_by_source(None))


if __name__ == "__main__":
    unittest.main()
