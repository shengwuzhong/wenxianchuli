# -*- coding: utf-8 -*-
"""卷/期兜底（_joint_fill）的单元测试：只填空值、来源可区分、不误伤已有值。"""
import unittest

from metapy import issue as I


class FilenameParseTest(unittest.TestCase):
    def test_standard(self):
        self.assertEqual(I._filename_vol_issue("00021_brte_24_1_24_7"), ("24", "1"))

    def test_zero_issue_means_absent(self):
        self.assertEqual(I._filename_vol_issue("01218_dncjournal_31_0_31_56"), ("31", None))

    def test_nonstandard_name(self):
        self.assertEqual(I._filename_vol_issue("208_3_208_3_261"), (None, None))

    def test_letter_volume_rejected(self):
        # 35.10 这类带小数点/超长段不进（现有规则另有处理）
        self.assertEqual(I._filename_vol_issue("00028_itetr_35.10_0_35.10_43"), (None, None))


class HeaderBareVolumeTest(unittest.TestCase):
    def test_bare_volume_before_issue(self):
        src = [(0, "u0_0", "Biomed Res Trace Elements 24 (1) : 7-12, 2013")]
        vol, ev = I._header_bare_volume(src, 1, "1")
        self.assertEqual(vol, "24")
        self.assertEqual(ev["page"], 0)

    def test_issue_mismatch_rejected(self):
        src = [(0, "u0_0", "Biomed Res Trace Elements 24 (2) : 7-12, 2013")]
        self.assertEqual(I._header_bare_volume(src, 1, "1")[0], None)

    def test_no_issue_known_no_guess(self):
        src = [(0, "u0_0", "Some Journal 24 (1)")]
        self.assertEqual(I._header_bare_volume(src, None, None)[0], None)

    def test_same_number_rejected(self):
        src = [(0, "u0_0", "Journal 5 (5) 1-10")]
        self.assertEqual(I._header_bare_volume(src, 5, "5")[0], None)


class JointFillTest(unittest.TestCase):
    def _res(self, vol=None, iss=None):
        return {"volume": {"value": vol, "confidence": {"level": "low", "source": "regex"}},
                "issue": {"value": iss, "confidence": {"level": "low", "source": "regex"}}}

    def test_header_bare_fills_volume(self):
        src = [(0, "u0_0", "Biomed Res Trace Elements 24 (1) : 7-12, 2013")]
        res, audit = I._joint_fill("00021_brte_24_1_24_7", src, self._res(iss=1), {})
        self.assertEqual(res["volume"]["value"], 24)
        self.assertEqual(res["volume"]["confidence"]["source"], "header_bare")
        self.assertEqual(audit["joint_fill"]["volume"]["source"], "header_bare")

    def test_filename_fills_volume_when_no_header(self):
        res, audit = I._joint_fill("00021_brte_24_1_24_7", [], self._res(iss=1), {})
        self.assertEqual(res["volume"]["value"], 24)
        self.assertEqual(res["volume"]["confidence"]["source"], "filename")
        self.assertEqual(audit["joint_fill"]["volume"]["source"], "filename")

    def test_existing_value_not_overwritten(self):
        res, audit = I._joint_fill("00021_brte_24_1_24_7", [], self._res(vol=99, iss=1), {})
        self.assertEqual(res["volume"]["value"], 99)
        self.assertNotIn("volume", audit.get("joint_fill") or {})

    def test_issue_filled_from_filename_only_when_empty(self):
        res, audit = I._joint_fill("00021_brte_24_1_24_7", [], self._res(), {})
        self.assertEqual(res["issue"]["value"], 1)
        self.assertEqual(res["issue"]["confidence"]["source"], "filename")

    def test_volume_never_equals_issue(self):
        # 文件名 vol==issue 时不得用文件名填卷
        res, audit = I._joint_fill("00099_xj_7_7_7_1", [], self._res(iss=7), {})
        self.assertIsNone(res["volume"]["value"])

    def test_filename_vol_skipped_for_tongkwan_journal(self):
        # 通巻号刊（gold: 卷 absent / 期 N）: 文件名第 3 段就是那个号, 不能补卷
        res, audit = I._joint_fill("00021_brte_24_1_24_7", [], self._res(iss=24),
                                   {"issue_from_tongkwan": 24})
        self.assertIsNone(res["volume"]["value"])


class IntegrationTest(unittest.TestCase):
    def test_extract_then_fill_biomed_case(self):
        src = [(0, "u0_0", "Biomed Res Trace Elements 24 (1) : 7-12, 2013")]
        r = I.extract(src, 1, set())
        audit = r.pop("_audit")
        r.pop("_internal")
        self.assertEqual(r["issue"]["value"], 1)
        self.assertIsNone(r["volume"]["value"])
        r, audit = I._joint_fill("00021_brte_24_1_24_7", src, r, audit)
        self.assertEqual(r["volume"]["value"], 24)


if __name__ == "__main__":
    unittest.main()
