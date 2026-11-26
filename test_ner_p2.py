# -*- coding: utf-8 -*-
"""NER-P2 (2026-11-26) 回归契约: Schema 校验 / 单次重试 / 覆盖率审计。

只做 mock 注入 —— 不联网、不读 KCI_LLM_KEY 之类的环境变量, 也不碰 ner_lite.call_llm。
被测对象是 `parse_nominations` / `_call_batch` / `_run_doc` 三个纯函数边界。
"""
import json
import unittest

import ner_lite


VALID = '[{"kind":"software","name":"SPSS"}]'
TWO = '[{"kind":"software","name":"SPSS"},{"kind":"funding","name":"科研費"}]'


class _SeqModel(object):
    """按序返回的假模型: 元素是 str 就返回, 是异常就抛; 用完后重复最后一个。"""

    model_name = "mock-seq"

    def __init__(self, seq):
        self.seq = list(seq)
        self.calls = []

    def __call__(self, prompt, cfg=None):
        self.calls.append(prompt)
        r = self.seq[min(len(self.calls), len(self.seq)) - 1]
        if isinstance(r, BaseException):
            raise r
        return r


class _PromptModel(object):
    """按 prompt 内容分支的假模型: 用于让某一批必失败、其余成功。"""

    model_name = "mock-prompt"

    def __init__(self, bad_marker, bad_response):
        self.bad_marker = bad_marker
        self.bad_response = bad_response
        self.calls = 0

    def __call__(self, prompt, cfg=None):
        self.calls += 1
        if self.bad_marker in prompt:
            if isinstance(self.bad_response, BaseException):
                raise self.bad_response
            return self.bad_response
        return "[]"


class ParseNominationsTest(unittest.TestCase):
    """任务 A-1: 非法提名必须被拒(ok=False), 交给重试/记失败, 不能静默入库。"""

    def test_valid_items_pass(self):
        items, ok = ner_lite.parse_nominations(VALID)
        self.assertTrue(ok)
        self.assertEqual(items, [{"kind": "software", "name": "SPSS"}])

    def test_empty_array_is_success_not_failure(self):
        # 原文没有实体时模型回 [] —— 这是正常结果, 不该触发重试
        items, ok = ner_lite.parse_nominations("[]")
        self.assertTrue(ok)
        self.assertEqual(items, [])

    def test_extra_key_rejected(self):
        items, ok = ner_lite.parse_nominations(
            '[{"kind":"software","name":"SPSS","confidence":0.9}]')
        self.assertFalse(ok, items)

    def test_kind_outside_enum_rejected(self):
        items, ok = ner_lite.parse_nominations('[{"kind":"method","name":"回帰分析"}]')
        self.assertFalse(ok, items)

    def test_empty_name_rejected(self):
        for bad in ('[{"kind":"software","name":""}]',
                    '[{"kind":"software","name":"   "}]'):
            items, ok = ner_lite.parse_nominations(bad)
            self.assertFalse(ok, bad)

    def test_missing_required_key_rejected(self):
        self.assertFalse(ner_lite.parse_nominations('[{"kind":"software"}]')[1])
        self.assertFalse(ner_lite.parse_nominations('[{"name":"SPSS"}]')[1])

    def test_one_bad_item_fails_whole_batch(self):
        # 整批一起校验: 混进一条坏项就不能"部分入库", 否则错误会被悄悄吞掉
        mixed = '[{"kind":"software","name":"SPSS"},{"kind":"tool","name":"X"}]'
        self.assertFalse(ner_lite.parse_nominations(mixed)[1])

    def test_valid_nomination_matches_schema(self):
        self.assertTrue(ner_lite.valid_nomination({"kind": "dataset", "name": "JMA"}))
        self.assertFalse(ner_lite.valid_nomination({"kind": "dataset", "name": "JMA", "x": 1}))
        self.assertFalse(ner_lite.valid_nomination("not-a-dict"))
        self.assertFalse(ner_lite.valid_nomination({"kind": "software", "name": 3}))


class RetryTest(unittest.TestCase):
    """任务 A-2/3/4: 每批最多重试一次; 重试次数如实记进 retries。"""

    def _call(self, seq):
        m = _SeqModel(seq)
        items, error, retries = ner_lite._call_batch(m, "prompt", None)
        return items, error, retries, m

    def test_network_error_then_success(self):
        items, error, retries, m = self._call([ConnectionError("boom"), VALID])
        self.assertIsNone(error, error)
        self.assertEqual(retries, 1)
        self.assertEqual(len(items), 1)
        self.assertEqual(len(m.calls), 2)          # 恰好重试一次

    def test_parse_failure_then_success(self):
        items, error, retries, m = self._call(["抱歉，我无法完成该请求。", VALID])
        self.assertIsNone(error, error)
        self.assertEqual(retries, 1)
        self.assertEqual(items[0]["name"], "SPSS")
        self.assertEqual(len(m.calls), 2)

    def test_schema_violation_counts_as_parse_failure(self):
        bad = '[{"kind":"tool","name":"X"}]'       # JSON 合法但 Schema 不合规
        items, error, retries, m = self._call([bad, VALID])
        self.assertIsNone(error)
        self.assertEqual(retries, 1)

    def test_first_attempt_success_has_no_retry(self):
        items, error, retries, m = self._call([VALID])
        self.assertIsNone(error)
        self.assertEqual(retries, 0)
        self.assertEqual(len(m.calls), 1)

    def test_both_attempts_fail_network(self):
        items, error, retries, _m = self._call([ConnectionError("a"), ConnectionError("b")])
        self.assertEqual(items, [])
        self.assertEqual(retries, 1)
        self.assertIsNotNone(error)
        self.assertEqual(error[0], "network")

    def test_both_attempts_fail_parse(self):
        items, error, retries, _m = self._call(["不是 JSON", "还是不是 JSON"])
        self.assertEqual(items, [])
        self.assertEqual(retries, 1)
        self.assertIsNotNone(error)
        self.assertEqual(error[0], "parse")

    def test_only_one_retry_even_if_both_fail(self):
        m = _SeqModel([ConnectionError("x")])
        ner_lite._call_batch(m, "p", None)
        self.assertEqual(len(m.calls), 2, "两次都失败后不得继续重试")


def _blocks(*specs):
    """[(uid, text)] -> ner_lite 口径的块列表。"""
    return [{"uid": uid, "page": 1, "type": "Text", "text": text} for uid, text in specs]


class CoverageAuditTest(unittest.TestCase):
    """任务 A-5: 覆盖率审计字段(mock 批次上的确定取值)。"""

    # 两块各 5000 字, 合计 > BATCH_CHARS(8000) -> 恰好切成 2 批, 每批 1 块
    BIG = 5000

    def _run(self, model, blocks):
        return ner_lite._run_doc("mockdoc", model, echo=lambda s: None, blocks=blocks)

    def _two_batch_blocks(self):
        return _blocks(("u1", "BATCH_ONE " + u"あ" * self.BIG),
                       ("u2", "BATCH_TWO " + u"い" * self.BIG))

    def test_all_batches_succeed(self):
        _p, audit = self._run(_SeqModel(["[]"]), self._two_batch_blocks())
        c = audit["counts"]
        self.assertEqual(c["blocks"], 2)
        self.assertEqual(c["batches"], 2)
        self.assertEqual(c["blocks_succeeded"], 2)
        self.assertEqual(c["batches_succeeded"], 2)
        self.assertEqual(c["batches_failed"], 0)
        self.assertEqual(c["batch_retries"], 0)
        self.assertEqual(c["input_coverage"], 1.0)
        self.assertEqual(c["errors_network"], 0)

    def test_one_batch_network_failure_report(self):
        m = _PromptModel("BATCH_TWO", ConnectionError("boom"))
        _p, audit = self._run(m, self._two_batch_blocks())
        c = audit["counts"]
        # 第二批每次都炸 -> 重试一次后判失败
        self.assertEqual(c["batches_failed"], 1)
        self.assertEqual(c["batches_succeeded"], 1)
        self.assertEqual(c["blocks_succeeded"], 1)
        self.assertEqual(c["batch_retries"], 1)
        self.assertEqual(c["errors_network"], 1)
        self.assertEqual(c["input_coverage"], 0.5)

    def test_one_batch_parse_failure_is_recorded(self):
        m = _PromptModel("BATCH_TWO", "抱歉，无法回答。")
        _p, audit = self._run(m, self._two_batch_blocks())
        c = audit["counts"]
        self.assertEqual(c["batches_failed"], 1)
        self.assertEqual(c["errors_network"], 0)
        self.assertEqual(c["blocks_succeeded"], 1)
        self.assertEqual(c["input_coverage"], 0.5)
        # 失败批次要留痕: 一条 parse_fail 提名, 不能静默
        fails = [n for n in audit["nominations"] if n.get("drop_reason") == "parse_fail"]
        self.assertEqual(len(fails), 1)
        self.assertEqual(c["dropped_parse_fail"], 1)

    def test_all_batches_fail_coverage_zero(self):
        m = _PromptModel("BATCH", ConnectionError("boom"))
        _p, audit = self._run(m, self._two_batch_blocks())
        c = audit["counts"]
        self.assertEqual(c["batches_failed"], 2)
        self.assertEqual(c["blocks_succeeded"], 0)
        self.assertEqual(c["input_coverage"], 0.0)
        self.assertEqual(c["batch_retries"], 2)     # 每批各重试一次

    def test_audit_input_chars_and_model_name(self):
        _p, audit = self._run(_SeqModel(["[]"]), self._two_batch_blocks())
        self.assertEqual(audit["model"], "mock-seq")
        self.assertGreaterEqual(audit["counts"]["input_chars"], 2 * self.BIG)
        self.assertEqual(audit["glossary_version"], "v1")


class AdmittedRecordTest(unittest.TestCase):
    """重试成功后拿到的提名要真的走到定位流程(重试不能只在计数上生效)。"""

    def test_retry_then_admit(self):
        blocks = _blocks(("u1", u"統計解析には SPSS 26 を用いた。"))
        m = _SeqModel(["服务暂时不可用", '[{"kind":"software","name":"SPSS 26"}]'])
        p, audit = ner_lite._run_doc("mockdoc", m, echo=lambda s: None, blocks=blocks)
        self.assertEqual(audit["counts"]["batch_retries"], 1)
        self.assertEqual(audit["counts"]["admitted"], 1)
        self.assertEqual(len(p["records"]), 1)
        self.assertEqual(p["records"][0]["name_model"], "SPSS 26")


if __name__ == "__main__":
    unittest.main(verbosity=2)
