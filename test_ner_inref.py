# -*- coding: utf-8 -*-
"""ner_lite.load_blocks 的 in_ref 开关测试（2026-12-01）。

背景：致谢常与参考文献同页，该页被整页判为 in_ref。load_blocks 原先整页跳过，
导致 LLM 看不到致谢 —— 实测 41 篇英文致谢中 33 篇（80.5%）因此不可见。
"""
import io
import json
import os
import shutil
import tempfile
import unittest

import ner_lite


def _page(in_ref, texts, w=1200):
    return {"in_ref": in_ref, "w": w,
            "unified": [{"type": "Text", "main_text": t, "uid": "u%d" % i,
                         "page": 1, "box": [0, 0, 100, 20]}
                        for i, t in enumerate(texts)]}


class InRefTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        doc = "docA"
        udir = os.path.join(self.root, doc, "unified")
        os.makedirs(udir)
        io.open(os.path.join(udir, "page_0.json"), "w", encoding="utf-8").write(
            json.dumps(_page(False, ["本文の段落です。"]), ensure_ascii=False))
        io.open(os.path.join(udir, "page_1.json"), "w", encoding="utf-8").write(
            json.dumps(_page(True, ["This work was supported by Grant-in-Aid."]),
                       ensure_ascii=False))
        self.doc = doc

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_default_excludes_in_ref_page(self):
        blocks = ner_lite.load_blocks(self.doc, self.root)
        texts = [b["text"] for b in blocks]
        self.assertIn("本文の段落です。", texts)
        self.assertNotIn("This work was supported by Grant-in-Aid.", texts)

    def test_include_ref_adds_acknowledgement(self):
        blocks = ner_lite.load_blocks(self.doc, self.root, include_ref=True)
        texts = [b["text"] for b in blocks]
        self.assertIn("This work was supported by Grant-in-Aid.", texts)
        self.assertTrue(any(b.get("in_ref") for b in blocks))

    def test_run_doc_signature_accepts_include_ref(self):
        # 签名透传：不实际调用模型，只确认参数存在且默认 False
        import inspect
        sig = inspect.signature(ner_lite.run_doc)
        self.assertIn("include_ref", sig.parameters)
        self.assertFalse(sig.parameters["include_ref"].default)
        sig2 = inspect.signature(ner_lite._run_doc)
        self.assertIn("include_ref", sig2.parameters)


if __name__ == "__main__":
    unittest.main()
