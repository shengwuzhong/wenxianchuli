# -*- coding: utf-8 -*-
"""entity._llm_funding_fallback 的门槛与结果过滤测试（2026-12-01）。"""
import os
import unittest
from unittest import mock

from metapy import entity


def _fake_product():
    return {"doc": "d", "records": [
        {"kind": "funding", "name_model": "Grant-in-Aid", "locations": []},
        {"kind": "software", "name_model": "SPSS", "locations": []},
    ]}


class FallbackTest(unittest.TestCase):
    def test_disabled_by_env(self):
        with mock.patch.dict(os.environ, {"KCI_NER_LLM_FALLBACK": "0",
                                          "KCI_LLM_KEY": "k"}, clear=False):
            self.assertEqual(entity._llm_funding_fallback("d", "o"), (None, None))

    def test_skipped_without_key(self):
        with mock.patch.dict(os.environ, {"KCI_NER_LLM_FALLBACK": "1",
                                          "KCI_LLM_KEY": "",
                                          "KCI_ZJLAB_KEY": ""}, clear=False):
            self.assertEqual(entity._llm_funding_fallback("d", "o"), (None, None))

    def test_returns_funding_records_only(self):
        with mock.patch.dict(os.environ, {"KCI_NER_LLM_FALLBACK": "1",
                                          "KCI_ZJLAB_KEY": "k"}, clear=False), \
                mock.patch("ner_lite.make_model", return_value=object()), \
                mock.patch("ner_lite.load_blocks", return_value=[{"text": "x"}]), \
                mock.patch("ner_lite.run_doc",
                           return_value=(_fake_product(), {"counts": {"nominations": 2}})):
            product, audit = entity._llm_funding_fallback("d", "o")
        self.assertIsNotNone(product)
        self.assertEqual([r["kind"] for r in product["records"]], ["funding"])
        self.assertEqual(audit.get("fallback"), "funding_missing")

    def test_empty_result_returns_none(self):
        with mock.patch.dict(os.environ, {"KCI_NER_LLM_FALLBACK": "1",
                                          "KCI_ZJLAB_KEY": "k"}, clear=False), \
                mock.patch("ner_lite.make_model", return_value=object()), \
                mock.patch("ner_lite.load_blocks", return_value=[{"text": "x"}]), \
                mock.patch("ner_lite.run_doc",
                           return_value=({"records": [{"kind": "software"}]}, {})):
            self.assertEqual(entity._llm_funding_fallback("d", "o"), (None, None))

    def test_exception_is_swallowed(self):
        with mock.patch.dict(os.environ, {"KCI_NER_LLM_FALLBACK": "1",
                                          "KCI_ZJLAB_KEY": "k"}, clear=False), \
                mock.patch("ner_lite.make_model", side_effect=RuntimeError("boom")):
            self.assertEqual(entity._llm_funding_fallback("d", "o"), (None, None))


if __name__ == "__main__":
    unittest.main()
