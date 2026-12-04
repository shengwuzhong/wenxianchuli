# -*- coding: utf-8 -*-
"""A/B 版非正规/类型回归(2026-12-04):

- article 类型永不 type_special；
- 日文/空格标签不得再触发旧 nonregular 判据；
- B 版类型特殊不是级别：缺项仍 bad，类型由 doc_class/type_special 表达；
- 单页不豁免：没有主要实体 → warn，不因单页转正常。
"""
import json
import os
import tempfile
import unittest

import qc


def _mk(tmp, doc, *, dt="article", text="", meta=None, pages=1, ner_recs=None):
    root = os.path.join(tmp, doc)
    udir = os.path.join(root, "unified")
    os.makedirs(udir)
    body = text or (u"本文の内容です。" * 120)
    for p in range(pages):
        blocks = [{"type": "Text", "main_text": body}]
        if p == 0:
            blocks = [{"type": "Text", "main_text": u"短い導入。"},
                      {"type": "Section-header", "main_text": u"1. はじめに"},
                      {"type": "Text", "main_text": body}]
        with open(os.path.join(udir, "page_%d.json" % p), "w", encoding="utf-8") as fh:
            json.dump({"unified": blocks}, fh, ensure_ascii=False)
    with open(os.path.join(udir, "_unified_summary.json"), "w", encoding="utf-8") as fh:
        json.dump({"pages": pages}, fh)
    os.makedirs(os.path.join(root, "pages"))
    for p in range(pages):
        open(os.path.join(root, "pages", "page_%d.jpg" % p), "wb").close()
    os.makedirs(os.path.join(root, "raw", "mineru_api"))
    with open(os.path.join(root, "merged.json"), "w", encoding="utf-8") as fh:
        json.dump({"page_data": [{"page": 1, "channels": {"mineru": [{"text": body}]}}]},
                  fh, ensure_ascii=False)
    m = {"doc": doc, "document_type": dt, "authors": [{"name": u"山田 太郎"}],
         "title": {"value": u"題名"}, "quality": {"checked": True},
         "funding": [], "software": [], "datasets": []}
    m.update(meta or {})
    with open(os.path.join(root, "metadata.json"), "w", encoding="utf-8") as fh:
        json.dump(m, fh, ensure_ascii=False)
    if ner_recs is not None:
        ner = os.path.join(tmp, "ner", "fds_extract", "ner_lite", doc)
        os.makedirs(ner)
        with open(os.path.join(ner, "ner_lite.json"), "w", encoding="utf-8") as fh:
            json.dump({"doc": doc, "records": ner_recs}, fh, ensure_ascii=False)
    qc.clear_cache()
    return root


class NonRegularATest(unittest.TestCase):
    def test_japanese_reference_heading_blocks_nonregular(self):
        with tempfile.TemporaryDirectory() as tmp:
            dd = _mk(tmp, "d1", dt="multi_abstract",
                     text=u"講演概要\n参考文献\n(1) 山田太郎, 2019.\n" + u"本文。" * 120)
            self.assertFalse(qc._non_regular_article(dd, {"authors": [{"name": "x"}]}))

    def test_key_words_with_space_blocks_nonregular(self):
        with tempfile.TemporaryDirectory() as tmp:
            dd = _mk(tmp, "d2", dt="multi_abstract",
                     text=u"Key Words: sensor, flow\n" + u"本文。" * 120)
            self.assertFalse(qc._non_regular_article(dd, {"authors": [{"name": "x"}]}))

    def test_presence_missing_or_present_vetoes(self):
        with tempfile.TemporaryDirectory() as tmp:
            dd = _mk(tmp, "d3", dt="multi_abstract")
            m = {"authors": [{"name": "x"}]}
            pres = {"references": qc.MISSING}
            self.assertFalse(qc._non_regular_article(dd, m, pres))
            pres = {"keywords": qc.PRESENT}
            self.assertFalse(qc._non_regular_article(dd, m, pres))
            pres = {"funding": qc.PRESENT}
            self.assertFalse(qc._non_regular_article(dd, m, pres))

    def test_article_never_nonregular_even_without_citation(self):
        with tempfile.TemporaryDirectory() as tmp:
            dd = _mk(tmp, "d4", dt="article",
                     text=u"本文だけの論文。\n" + u"本文。" * 120,
                     meta={"journal": {"value": "誌名"}, "year": {"value": 2020},
                           "pages": {"value": "1-2"}})
            r = qc.qc_of("d4", out_dir=tmp)
            self.assertFalse(r["type_special"])
            self.assertEqual(r["doc_class"], "article")

    def test_type_special_is_not_a_level(self):
        # B 版：类型特殊仍然可以 bad（缺书目字段），但 level 不再是 nonregular。
        with tempfile.TemporaryDirectory() as tmp:
            dd = _mk(tmp, "d5", dt="multi_abstract",
                     text=u"予稿の本文だけ。\n" + u"本文。" * 250)
            r = qc.qc_of("d5", out_dir=tmp)
            self.assertEqual(r["level"], "bad")
            self.assertEqual(r["doc_class"], "multi_abstract")
            self.assertTrue(r["type_special"])

    def test_single_page_without_main_entity_is_warn(self):
        with tempfile.TemporaryDirectory() as tmp:
            dd = _mk(tmp, "d6", dt="article", pages=1,
                     text=u"本文。" * 150, ner_recs=[],
                     meta={"journal": {"value": "誌名"}, "year": {"value": 2020},
                           "pages": {"value": "1"},
                           "volume": {"value": 10}, "issue": {"value": 1}})
            r = qc.qc_of("d6", out_dir=tmp, ner_root=os.path.join(tmp, "ner"))
            self.assertEqual(r["level"], "warn")
            self.assertIn(u"单页未见主要实体", r["label"])

    def test_auto_note_wording_and_missing_suppression(self):
        pres = {"affiliations": qc.ABSENT, "funding": qc.ABSENT,
                "software": qc.ABSENT, "datasets": qc.ABSENT,
                "references": qc.MISSING, "abstract": qc.MISSING}
        note = qc._auto_note_of({}, pres, "article", {"ok": True, "single_page": False})
        self.assertIn(u"原文未见", note)
        self.assertNotIn(u"参考文献", note)
        self.assertNotIn(u"摘要", note)


if __name__ == "__main__":
    unittest.main()
