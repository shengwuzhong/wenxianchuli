import importlib.util
import unittest
from unittest import mock

from metapy import ja_tokenize as ja


class TokenizerContractTest(unittest.TestCase):
    def tearDown(self):
        ja.configure()

    def assert_contract(self, text, tokens):
        self.assertEqual("".join(t["surface"] for t in tokens), text)
        cursor = 0
        for token in tokens:
            self.assertIsInstance(token["start"], int)
            self.assertIsInstance(token["end"], int)
            self.assertEqual(token["start"], cursor)
            self.assertEqual(text[token["start"]:token["end"]], token["surface"])
            self.assertEqual(len(token["pos"]), 6)
            self.assertIn("pos_major", token)
            self.assertIn("pos_raw", token)
            cursor = token["end"]
        self.assertEqual(cursor, len(text))

    def check_backend(self, backend):
        ja.configure(backend)
        try:
            ja.backend()
        except ja.TokenizerUnavailable as exc:
            self.skipTest(str(exc))
        text = " \t日本語の文献。\r\n日本語の文献。 ＡＢＣ１２３ 😀𠮷\n"
        self.assert_contract(text, ja.tokenize(text))
        self.assertEqual({t["backend"] for t in ja.tokenize(text)}, {backend})

    def test_regex_contract(self):
        self.check_backend("regex")

    def test_sudachi_contract(self):
        self.check_backend("sudachi")

    def test_janome_contract(self):
        self.check_backend("janome")

    def test_regex_cannot_supply_semantic_keywords(self):
        ja.configure("regex")
        self.assertEqual(ja.content_words("日本語の文献を処理する。"), [])
        from metapy.ja_keywords import ensure_keywords
        meta = {"title": {"value": "日本語の文献を処理する"}, "keywords": []}
        self.assertFalse(ensure_keywords(meta))
        self.assertEqual(meta["keywords"], [])
        self.assertTrue(ja.diagnostics()["degraded"])
        self.assertFalse(ja.diagnostics()["capabilities"]["content_words"])
        self.assertTrue(all(t["pos_major"] == "*" for t in ja.tokenize("日本語。")))

    def test_missing_dependencies_are_visible_and_warn_once(self):
        real_import = __import__
        def denied(name, *args, **kwargs):
            if name.startswith(("sudachipy", "janome")):
                raise ModuleNotFoundError("test: deliberately unavailable " + name)
            return real_import(name, *args, **kwargs)
        ja.configure()
        with mock.patch("builtins.__import__", side_effect=denied), mock.patch("warnings.warn") as warn:
            self.assertEqual(ja.backend(), "regex")
            self.assertEqual(ja.backend(), "regex")
            self.assertEqual(warn.call_count, 1)
            self.assertEqual({e["backend"] for e in ja.diagnostics()["errors"]}, {"sudachi", "janome"})
            self.assertEqual(ja.content_words("文献。"), [])

    def test_required_morphology_rejects_regex(self):
        ja.configure("regex", require_morphology=True)
        with self.assertRaises(ja.TokenizerUnavailable):
            ja.tokenize("文献。")
        self.assertEqual(ja.diagnostics()["backend"], "unavailable")

    def test_regex_selfcheck_checks_only_promised_capabilities(self):
        ja.configure("regex")
        self.assertEqual(ja._selftest(), 0)

    def test_bad_configuration_and_empty_input(self):
        for mode in ("invalid", "", 5):
            with self.assertRaises(ValueError):
                ja.configure(mode=mode)
        with self.assertRaises(ValueError):
            ja.configure("missing-engine")
        ja.configure("regex")
        self.assertEqual(ja.tokenize(None), [])
        self.assertEqual(ja.tokenize(""), [])
        with self.assertRaises(TypeError):
            ja.tokenize(123)
        with self.assertRaises(ValueError):
            ja.content_words("文献", limit=-1)
        self.assertEqual(ja.content_words("文献", limit=0), [])

    def test_chunking_preserves_input_and_prefers_sentence_boundaries(self):
        text = "文献。" * 20 + "😀𠮷" * 20
        spans = list(ja._chunk_spans(text, 15))
        self.assertEqual("".join(text[a:b] for a, b, _ in spans), text)
        self.assertTrue(all(len(text[a:b].encode("utf-8")) <= 15 for a, b, _ in spans))
        self.assertEqual(spans[0], (0, 3, False))
        self.assertTrue(any(forced for _, _, forced in spans))

    def test_long_input_global_offsets_and_forced_seams(self):
        ja.configure("regex")
        text = "日本語" * 35 + "\n😀文献。"
        with mock.patch.object(ja, "_MAX_INPUT_BYTES", 16):
            tokens = ja.tokenize(text)
        self.assert_contract(text, tokens)
        self.assertTrue(any(t["boundary_forced"] for t in tokens))

    def test_morphology_long_text_count_is_exact_on_both_engines(self):
        checked = 0
        for engine in ("sudachi", "janome"):
            with self.subTest(engine=engine):
                ja.configure(engine)
                try:
                    ja.backend()
                except ja.TokenizerUnavailable:
                    continue
                checked += 1
                rows = ja.content_words("文献。" * 5000)
                self.assertEqual(next(r["count"] for r in rows if r["word"] == "文献"), 5000)
        if not checked:
            self.skipTest("requires a real morphology engine; no count result claimed")

    def test_nonbmp_long_text_does_not_recurse_forever(self):
        ja.configure("regex")
        self.assertEqual(ja.content_words("😀" * 12000), [])

    def test_sudachi_all_modes_keep_offsets_and_word_boundaries(self):
        ja.configure("sudachi")
        try:
            ja.backend()
        except ja.TokenizerUnavailable as exc:
            self.skipTest(str(exc))
        text = "日本語の文献を処理する。国家公務員。"
        for mode in ("A", "B", "C"):
            with self.subTest(mode=mode):
                toks = ja.tokenize(text, mode)
                self.assert_contract(text, toks)
                self.assertIn("文献", [t["surface"] for t in toks])
                self.assertEqual(ja.diagnostics(mode)["effective_mode"], mode)

    def test_janome_whitespace_repetition_and_base_form(self):
        ja.configure("janome")
        try:
            ja.backend()
        except ja.TokenizerUnavailable as exc:
            self.skipTest(str(exc))
        text = "\t行った。\n\n行った。  "
        tokens = ja.tokenize(text)
        self.assert_contract(text, tokens)
        self.assertTrue(any(t["surface"] == "行っ" and t["normalized"] == "行く" for t in tokens))
        self.assertIsNone(ja.diagnostics()["effective_mode"])

    def test_runtime_failure_retries_entire_input_with_single_backend(self):
        ja.configure()
        if ja.backend() != "sudachi" or not importlib.util.find_spec("janome"):
            self.skipTest("requires both real morphology engines")
        with mock.patch.object(ja, "_tokenize_sudachi", side_effect=RuntimeError("test engine failure")), \
                mock.patch("warnings.warn"):
            tokens = ja.tokenize("日本語の文献。")
        self.assertEqual({t["backend"] for t in tokens}, {"janome"})
        self.assertTrue(any(e["phase"] == "tokenize" for e in ja.diagnostics()["errors"]))

    def test_explicit_backend_failure_does_not_silently_fall_back(self):
        ja.configure("regex")
        with mock.patch.object(ja, "_tokenize_regex", return_value=[]):
            with self.assertRaises(ja.TokenizerUnavailable):
                ja.tokenize("文献")


class ZeroWidthTokenTest(unittest.TestCase):
    """SudachiPy 偶发零宽 token(begin==end)。真实语料实测有 3.4% 文档触发,
    若被 _aligned 判为违约, 会让整个进程降级为 regex 并丢掉全部关键词。"""

    def tearDown(self):
        ja.configure()

    class _M:
        def __init__(self, surface, begin, end):
            self._s, self._b, self._e = surface, begin, end

        def surface(self):
            return self._s

        def normalized_form(self):
            return self._s

        def reading_form(self):
            return ""

        def part_of_speech(self):
            return ["名詞", "*", "*", "*", "*", "*"]

        def begin(self):
            return self._b

        def end(self):
            return self._e

    def test_sudachi_zero_width_token_is_dropped(self):
        rows = [self._M("文献", 0, 2), self._M("", 2, 2), self._M("。", 2, 3)]

        class FakeTokenizer:
            def tokenize(self, text, mode):
                return rows

        with mock.patch.object(ja, "_sudachi_mode", lambda mode: None), \
                mock.patch.object(ja, "_get_tokenizer", lambda: FakeTokenizer()):
            toks = ja._tokenize_sudachi("文献。", "C")
        self.assertEqual([t["surface"] for t in toks], ["文献", "。"])
        self.assertEqual("".join(t["surface"] for t in toks), "文献。")
        ja._aligned(toks, "文献。")      # 不应抛错

    def test_aligned_tolerates_zero_width_row(self):
        zero = {"surface": "", "start": 2, "end": 2}
        ok = [{"surface": "文献", "start": 0, "end": 2},
              {"surface": "。", "start": 2, "end": 3}]
        ja._aligned(ok[:1] + [zero] + ok[1:], "文献。")


class BreakerTest(unittest.TestCase):
    """熔断: 单次失败不得永久拖垮进程, 连续失败才降级。"""

    def setUp(self):
        ja.configure()

    def tearDown(self):
        ja.configure()

    def _requires_sudachi(self):
        try:
            if ja.backend() != "sudachi":
                self.skipTest("sudachi unavailable")
        except ja.TokenizerUnavailable as exc:
            self.skipTest(str(exc))

    def test_single_failure_keeps_preferred_backend(self):
        self._requires_sudachi()
        with mock.patch.object(ja, "_tokenize_sudachi",
                               side_effect=RuntimeError("transient")), \
                mock.patch("warnings.warn"):
            tokens = ja.tokenize("日本語の文献。")
        self.assertTrue(tokens)                       # 本次调用仍拿到结果
        self.assertNotEqual({t["backend"] for t in tokens}, {"sudachi"})
        self.assertEqual(ja.backend(), "sudachi")      # 首选后端未被永久降级
        self.assertEqual(ja._CONSECUTIVE_FAILURES, 1)

    def test_consecutive_failures_demote_process(self):
        self._requires_sudachi()
        with mock.patch.object(ja, "_tokenize_sudachi",
                               side_effect=RuntimeError("persistent")), \
                mock.patch("warnings.warn"):
            for _ in range(ja._BREAKER_LIMIT):
                ja.tokenize("日本語の文献。")
        self.assertNotEqual(ja.backend(), "sudachi")   # 达到上限后才永久降级

    def test_success_resets_failure_counter(self):
        self._requires_sudachi()
        with mock.patch.object(ja, "_tokenize_sudachi",
                               side_effect=RuntimeError("transient")), \
                mock.patch("warnings.warn"):
            ja.tokenize("日本語の文献。")
        self.assertEqual(ja._CONSECUTIVE_FAILURES, 1)
        ja.tokenize("日本語の文献。")                   # 正常一次
        self.assertEqual(ja._CONSECUTIVE_FAILURES, 0)


if __name__ == "__main__":
    unittest.main()
