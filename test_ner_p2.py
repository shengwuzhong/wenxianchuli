# -*- coding: utf-8 -*-
"""test_ner_p2.py — NER-P2 回归(2026-11-26 重建)。

背景: 原文件在任务 T-20261126-NERP2-TESTS 进入 review 后丢失(未提交、工作区被切分支),
本版按该任务 handoff.md 记录的 21 个用例口径重建, 覆盖四组:
  ParseNominationsTest  宽松解析与 Schema 校验
  RetryTest             _call_batch 的网络/解析失败各重试一次
  CoverageAuditTest     _run_doc 的分批与覆盖率审计
  AdmittedRecordTest    重试拿到的提名要真的走到定位

约定: 全部 mock 注入, 不读 KCI_LLM_KEY / KCI_ZJLAB_KEY, 不联网, 不碰 out/ 与磁盘产物。
"""
import json
import unittest

import ner_lite

FILL_A = u"あ" * 5000
FILL_I = u"い" * 5000


def _blk(uid, text, page=1, type_="Text"):
    return {"uid": uid, "page": page, "type": type_, "text": text}


class _SeqModel(object):
    """按调用序返回: 字符串当返回值, 异常实例当抛出。"""

    def __init__(self, seq, name="mock-seq"):
        self.seq = list(seq)
        self.calls = 0
        self.model_name = name

    def __call__(self, prompt, cfg=None):
        self.calls += 1
        item = self.seq[min(self.calls - 1, len(self.seq) - 1)]
        if isinstance(item, Exception):
            raise item
        return item


class _PromptModel(object):
    """按 prompt 内容决定行为: 含 needle 时走 bad, 否则返回 good。"""

    def __init__(self, needle, good=u"[]", bad=None, name="mock-prompt"):
        self.needle = needle
        self.good = good
        self.bad = bad if bad is not None else RuntimeError("boom")
        self.calls = 0
        self.model_name = name

    def __call__(self, prompt, cfg=None):
        self.calls += 1
        if self.needle in prompt:
            if isinstance(self.bad, Exception):
                raise self.bad
            return self.bad
        return self.good


class ParseNominationsTest(unittest.TestCase):

    def test_valid_single_passes(self):
        items, ok = ner_lite.parse_nominations(
            u'[{"kind":"software","name":"SPSS"}]')
        self.assertTrue(ok)
        self.assertEqual(items, [{"kind": "software", "name": "SPSS"}])

    def test_empty_array_is_success(self):
        """原文无实体时模型回 []，是成功而不是解析失败(否则会白重试一次)。"""
        items, ok = ner_lite.parse_nominations(u"[]")
        self.assertTrue(ok)
        self.assertEqual(items, [])

    def test_extra_key_rejected(self):
        items, ok = ner_lite.parse_nominations(
            u'[{"kind":"software","name":"SPSS","uid":"p1_2"}]')
        self.assertFalse(ok)

    def test_kind_out_of_enum_rejected(self):
        items, ok = ner_lite.parse_nominations(
            u'[{"kind":"org","name":"東京大学"}]')
        self.assertFalse(ok)

    def test_blank_name_rejected(self):
        for name in (u"", u"   ", u"\u3000"):
            items, ok = ner_lite.parse_nominations(
                u'[{"kind":"dataset","name":"%s"}]' % name)
            self.assertFalse(ok, name)

    def test_missing_key_rejected(self):
        items, ok = ner_lite.parse_nominations(u'[{"kind":"funding"}]')
        self.assertFalse(ok)

    def test_mixed_batch_rejected_whole(self):
        """一批里混一条坏项，整批判失败(重试整批)，不能只丢坏项。"""
        items, ok = ner_lite.parse_nominations(
            u'[{"kind":"software","name":"SPSS"},{"kind":"bogus","name":"X"}]')
        self.assertFalse(ok)
        self.assertEqual(len(items), 2)

    def test_prose_wrapped_array_still_parsed(self):
        items, ok = ner_lite.parse_nominations(
            u'以下です。\n[{"kind":"funding","name":"科研費"}]')
        self.assertTrue(ok)
        self.assertEqual(items[0]["name"], u"科研費")


class RetryTest(unittest.TestCase):

    def test_network_then_success(self):
        m = _SeqModel([RuntimeError("405"), u'[{"kind":"software","name":"R"}]'])
        items, err, retries = ner_lite._call_batch(m, u"p", {})
        self.assertIsNone(err)
        self.assertEqual(items[0]["name"], "R")
        self.assertEqual(retries, 1)
        self.assertEqual(m.calls, 2)

    def test_parse_then_success(self):
        m = _SeqModel([u"抱歉, 无法输出", u'[{"kind":"dataset","name":"GenBank"}]'])
        items, err, retries = ner_lite._call_batch(m, u"p", {})
        self.assertIsNone(err)
        self.assertEqual(items[0]["name"], "GenBank")
        self.assertEqual(retries, 1)
        self.assertEqual(m.calls, 2)

    def test_schema_violation_counts_as_parse_failure(self):
        m = _SeqModel([u'[{"kind":"org","name":"X"}]', u"[]"])
        items, err, retries = ner_lite._call_batch(m, u"p", {})
        self.assertIsNone(err)
        self.assertEqual(items, [])
        self.assertEqual(retries, 1)

    def test_first_success_no_retry(self):
        m = _SeqModel([u'[{"kind":"software","name":"SPSS"}]'])
        items, err, retries = ner_lite._call_batch(m, u"p", {})
        self.assertIsNone(err)
        self.assertEqual(retries, 0)
        self.assertEqual(m.calls, 1)

    def test_both_attempts_network_fail(self):
        m = _SeqModel([RuntimeError("a"), RuntimeError("b")])
        items, err, retries = ner_lite._call_batch(m, u"p", {})
        self.assertEqual(items, [])
        self.assertIsNotNone(err)
        self.assertEqual(err[0], "network")
        # 语义: retries = 额外调用次数(两次尝试 => 1)，不是总次数
        self.assertEqual(retries, 1)

    def test_two_failures_stop_retrying(self):
        m = _SeqModel([RuntimeError("a"), RuntimeError("b"), u"[]"])
        ner_lite._call_batch(m, u"p", {})
        self.assertEqual(m.calls, 2)

    def test_both_attempts_parse_fail(self):
        m = _SeqModel([u"不是JSON", u"还不是"])
        items, err, retries = ner_lite._call_batch(m, u"p", {})
        self.assertEqual(items, [])
        self.assertEqual(err[0], "parse")
        self.assertEqual(retries, 1)


class CoverageAuditTest(unittest.TestCase):

    def _blocks(self):
        # 两块各 5000 字 > BATCH_CHARS(8000) 的一半 => 必然切成 2 批
        return [_blk("p1_0", FILL_A), _blk("p2_0", FILL_I, page=2)]

    def _run(self, model):
        return ner_lite._run_doc("T", model, blocks=self._blocks(),
                                 echo=lambda *a, **k: None)

    def test_all_success_coverage_full(self):
        m = _SeqModel([u"[]"])
        recs, audit = self._run(m)
        c = audit["counts"]
        self.assertEqual(c["blocks"], 2)
        self.assertEqual(c["batches"], 2)
        self.assertEqual(c["blocks_succeeded"], 2)
        self.assertEqual(c["batches_failed"], 0)
        self.assertEqual(c["input_coverage"], 1.0)
        self.assertEqual(m.calls, 2)

    def test_one_batch_network_fail_half_coverage(self):
        m = _PromptModel(FILL_A)
        recs, audit = self._run(m)
        c = audit["counts"]
        self.assertEqual(c["blocks_succeeded"], 1)
        self.assertEqual(c["batches_failed"], 1)
        self.assertEqual(c["input_coverage"], 0.5)
        self.assertEqual(c["errors_network"], 1)
        self.assertEqual(c["batch_retries"], 1)

    def test_one_batch_parse_fail_leaves_drop_note(self):
        m = _PromptModel(FILL_A, bad=u"返答が壊れている")
        recs, audit = self._run(m)
        c = audit["counts"]
        self.assertEqual(c["blocks_succeeded"], 1)
        self.assertEqual(c["input_coverage"], 0.5)
        self.assertEqual(c["errors_network"], 0)
        self.assertEqual(c["dropped_parse_fail"], 1)
        self.assertEqual(c["batch_retries"], 1)
        drops = [n for n in audit["nominations"]
                 if n.get("drop_reason") == "parse_fail"]
        self.assertEqual(len(drops), 1)

    def test_all_fail_zero_coverage(self):
        m = _PromptModel(FILL_A, good=RuntimeError("x"),
                         bad=RuntimeError("x"))
        recs, audit = self._run(m)
        c = audit["counts"]
        self.assertEqual(c["blocks_succeeded"], 0)
        self.assertEqual(c["batches_failed"], 2)
        self.assertEqual(c["input_coverage"], 0.0)
        self.assertEqual(c["batch_retries"], 2)
        self.assertEqual(c["errors_network"], 2)

    def test_audit_carries_input_and_model_fields(self):
        m = _SeqModel([u"[]"], name="mock-model-x")
        recs, audit = self._run(m)
        self.assertEqual(audit["model"], "mock-model-x")
        self.assertEqual(audit["counts"]["input_chars"], 10000)
        self.assertEqual(audit["glossary_version"], "v1")
        self.assertIn("generated", audit)


class AdmittedRecordTest(unittest.TestCase):

    def test_retry_admission_reaches_locate(self):
        """重试拿到的提名必须真的落到定位结果里，而不是只让计数变好看。"""
        blocks = [_blk("p1_0", u"統計解析にはSPSS 26を用いた。")]
        m = _SeqModel([RuntimeError("限流"),
                       u'[{"kind":"software","name":"SPSS 26"}]'],
                      name="mock-ok")
        recs, audit = ner_lite._run_doc("T", m, blocks=blocks,
                                        echo=lambda *a, **k: None)
        c = audit["counts"]
        self.assertEqual(c["batch_retries"], 1)
        self.assertEqual(c["admitted"], 1)
        self.assertEqual(c["records"], 1)
        self.assertEqual(recs["records"][0]["name_model"], "SPSS 26")
        seg = recs["records"][0]["locations"][0]["segments"][0]
        self.assertEqual(seg["slice"], "SPSS 26")

    def test_anchor_miss_drops_nomination(self):
        """模型给的名字在块里找不到 => anchor_miss，不伪造位置。"""
        blocks = [_blk("p1_0", u"統計解析にはSPSSを用いた。")]
        m = _SeqModel([u'[{"kind":"software","name":"SPSS 26"}]'])
        recs, audit = ner_lite._run_doc("T", m, blocks=blocks,
                                        echo=lambda *a, **k: None)
        self.assertEqual(audit["counts"]["records"], 0)
        self.assertEqual(audit["counts"]["dropped_anchor_miss"], 1)

    def test_bad_kind_from_model_dropped_as_parse_fail(self):
        blocks = [_blk("p1_0", u"科研費の支援を受けた。")]
        m = _SeqModel([u'[{"kind":"org","name":"科研費"}]'])
        recs, audit = ner_lite._run_doc("T", m, blocks=blocks,
                                        echo=lambda *a, **k: None)
        self.assertEqual(audit["counts"]["records"], 0)
        self.assertEqual(audit["counts"]["admitted"], 0)
        self.assertEqual(audit["counts"]["dropped_parse_fail"], 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
