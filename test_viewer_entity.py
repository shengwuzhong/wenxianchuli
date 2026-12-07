# -*- coding: utf-8 -*-
"""查看器「实体清单 + ner_lite 实体面板 + ner_lite 双布局路径」回归(2026-11-26)。

背景: 上游 viewer.py 早就把 16 类实体清单挂在 metadata 总览首行, 2026-11-26 第一次移植
(e222727)只搬了字段级证据定位, 清单/实体面板/正文计数三项漏搬, 导致 compare 页面只有
12 类、实体数据抽了也看不见。本文件锁住这三项的契约:

  ① 清单 = 17 格(16 类 + 脚注), 分 6 组; 勾叉由 metadata / ner_lite / body_chars 决定;
  ② ner_lite 存在「嵌套 <root>/fds_extract/ner_lite/<doc>/」与「扁平 <root>/<doc>/」两套布局,
     必须嵌套优先、扁平兜底 —— 只认嵌套会让 B 区 133 篇被误判"未跑"(00256 实证);
  ③ 实体面板按页出, 本页无实体时不渲染, 不破坏既有页面结构。

用法: python -m unittest -v test_viewer_entity.py
"""
import io, json, os, shutil, tempfile
import unittest

import viewer


def _meta(**kw):
    m = {"title": {"value": "題名"}, "authors": [{"name": "著者"}],
         "affiliations": ["機関"], "journal": {"value": "誌名"},
         "year": {"value": 2008}, "volume": {"value": 7}, "issue": {"value": 4},
         "pages": {"value": "1-9"}, "keywords": ["語"], "abstract": {"value": "要旨"},
         "references": [{"num": 1}], "citation_spans": [{"uid": "u0_1"}]}
    m.update(kw)
    return m


def _rec(kind, name, page, uid):
    return {"kind": kind, "name_model": name, "annotations": [],
            "locations": [{"segments": [{"uid": uid, "page": page, "slice": name}]}]}


class NerLitePathTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.doc = "00001_demo_1_1"
        self.doc_dir = os.path.join(self.root, "out", self.doc)
        os.makedirs(self.doc_dir)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def _write(self, *parts, body=""):
        fp = os.path.join(self.root, *parts)
        os.makedirs(os.path.dirname(fp), exist_ok=True)
        io.open(fp, "w", encoding="utf-8").write(body)
        return fp

    def test_nested_layout_wins(self):
        nested = self._write("out_llm_trial", "fds_extract", "ner_lite", self.doc,
                             "ner_lite.json", body="{}")
        flat = self._write("out_llm_trial", self.doc, "ner_lite.json", body="{}")
        self.assertEqual(viewer.ner_lite_path(self.doc_dir), nested)
        self.assertNotEqual(viewer.ner_lite_path(self.doc_dir), flat)

    def test_flat_layout_falls_back(self):
        flat = self._write("out_llm_trial", self.doc, "ner_lite.json", body="{}")
        self.assertEqual(viewer.ner_lite_path(self.doc_dir), flat)

    def test_missing_both(self):
        self.assertIsNone(viewer.ner_lite_path(self.doc_dir))


class ChecklistTest(unittest.TestCase):
    def _html(self, meta, ents=None, body_chars=3000):
        return viewer._meta_overview(meta, None, None, ents=ents, body_chars=body_chars)

    def test_checklist_present_and_grouped(self):
        html = self._html(_meta())
        self.assertIn("实体清单", html)
        for g in ("题录", "来源", "内容", "引证", "文献", "实体"):
            self.assertIn('<span class="ckg">%s</span>' % g, html)
        # 16 类 + 脚注 = 17 格
        self.assertEqual(html.count('class="ck '), 17)

    def test_entity_kinds_drive_three_boxes(self):
        ents = {2: {"u1_1": [{"kind": "funding", "name": "科研費", "slice": "", "ann": []}]}}
        html = self._html(_meta(), ents=ents)
        self.assertIn(u'<span class="ck ok">✓ 基金</span>', html)
        self.assertIn(u'<span class="ck no">✗ 研究软件</span>', html)
        self.assertIn(u'<span class="ck no">✗ 科学数据集</span>', html)

    def test_org_entity_counts_as_affiliation(self):
        # metadata 无 affiliations, 但 ner_lite 有 org 实体 → 机构算"有"(qc 三源同口径)
        ents = {2: {"u1_1": [{"kind": "org", "name": "東京工業大学", "slice": "", "ann": []}]}}
        html = self._html(_meta(affiliations=[]), ents=ents)
        self.assertIn(u'<span class="ck ok">✓ 机构</span>', html)

    def test_body_threshold(self):
        self.assertIn(u'<span class="ck no">✗ 正文</span>', self._html(_meta(), body_chars=499))
        self.assertIn(u'<span class="ck ok">✓ 正文</span>', self._html(_meta(), body_chars=500))


class EntityCellTest(unittest.TestCase):
    def test_pane_rendered_per_page(self):
        by_uid = {"u3_13": [{"kind": "software", "name": "Mac Science YPRESS",
                             "slice": "Mac Science YPRESS", "ann": ["extended"]}]}
        html = viewer._entity_cell(by_uid)
        self.assertIn("ner_lite 实体", html)
        self.assertIn("<b>软件</b>", html)
        self.assertIn("Mac Science YPRESS", html)
        self.assertIn("已外延", html)
        self.assertIn('data-u="u3_13"', html)

    def test_empty_means_no_pane(self):
        self.assertEqual(viewer._entity_cell(None), "")
        self.assertEqual(viewer._entity_cell({}), "")


class PageIntegrationTest(unittest.TestCase):
    """整页渲染: 确认清单在第 1 页、实体面板挂到对应页。"""

    def test_compare_page_contains_checklist_and_entity_pane(self):
        root = tempfile.mkdtemp()
        try:
            fp = os.path.join(root, "viewer_compare.html")
            block = {"uid": "u0_1", "type": "Text", "text": "本文", "box": [10, 10, 90, 40],
                     "cat": "Text"}
            meta = _meta()
            viewer.build_compare_viewer(
                fp, "t", [(100, 100), (100, 100)],
                {"mineru": {0: [block], 1: [block]}, "dots": None, "paddle": None},
                unified_pages={0: [], 1: []}, unified_driven=True, meta=meta)
            html = io.open(fp, encoding="utf-8").read()
            self.assertIn("实体清单", html)
            # 总览只挂第 1 页: 组头只出现一次
            self.assertEqual(html.count('<div class="mfh">实体清单</div>'), 1)
        finally:
            shutil.rmtree(root, ignore_errors=True)


class QcNerPathTest(unittest.TestCase):
    """qc.ner_lite_* 是唯一实现: 三个调用方(qc 机构第三源 / gui 已跑列 / entview 实体列)共用。"""

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.zone = os.path.join(self.root, "zone")
        self.doc = "00002_demo_2_2"
        self.out = os.path.join(self.zone, "out")
        self.ner = os.path.join(self.zone, "out_llm_trial")
        os.makedirs(os.path.join(self.out, self.doc))
        self.flat = os.path.join(self.ner, self.doc, "ner_lite.json")
        os.makedirs(os.path.dirname(self.flat))
        io.open(self.flat, "w", encoding="utf-8").write(json.dumps(
            {"doc": self.doc, "records": [
                _rec("org", "東京工業大学", 1, "u0_1"),
                _rec("software", "MALT for Windows", 2, "u1_1")]},
            ensure_ascii=False))
        io.open(os.path.join(self.out, self.doc, "metadata.json"), "w",
                encoding="utf-8").write(json.dumps(
                    {"title": {"value": "題名"}, "authors": [{"name": "著者"}],
                     "affiliations": []}, ensure_ascii=False))

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_file_and_records(self):
        import qc
        self.assertEqual(qc.ner_lite_file(self.doc, self.ner), self.flat)
        self.assertEqual(len(qc.ner_lite_records(self.doc, self.ner)), 2)

    def test_qc_of_counts_flat_org_as_affiliation(self):
        import qc
        r = qc.qc_of(self.doc, out_dir=self.out, ner_root=self.ner)
        self.assertNotIn(u"机构", r["issues"])

    def test_entview_reads_flat_layout(self):
        import entview
        cells = entview.cells_for(self.doc, self.out, self.ner)
        self.assertIn("MALT", cells["software"])
        self.assertIn(u"東京工業大学", cells["org"])


class PresenceTest(unittest.TestCase):
    """qc.presence_of: 原文献无 vs 未抽到, 判错会让准确率虚高或虚低。"""

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.out = os.path.join(self.root, "out")
        self.ner = os.path.join(self.root, "out_llm_trial")
        os.makedirs(self.ner)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def _doc(self, doc, meta, blocks, ner_recs=None):
        dd = os.path.join(self.out, doc)
        os.makedirs(os.path.join(dd, "unified"))
        io.open(os.path.join(dd, "metadata.json"), "w", encoding="utf-8").write(
            json.dumps(meta, ensure_ascii=False))
        io.open(os.path.join(dd, "unified", "page_0.json"), "w", encoding="utf-8").write(
            json.dumps({"unified": blocks}, ensure_ascii=False))
        io.open(os.path.join(dd, "unified", "_unified_summary.json"), "w",
                encoding="utf-8").write("{}")
        if ner_recs is not None:
            fp = os.path.join(self.ner, "fds_extract", "ner_lite", doc, "ner_lite.json")
            os.makedirs(os.path.dirname(fp), exist_ok=True)
            io.open(fp, "w", encoding="utf-8").write(
                json.dumps({"doc": doc, "records": ner_recs}, ensure_ascii=False))
        return dd

    def _blk(self, typ, text, uid="u0_1"):
        return {"type": typ, "main_text": text, "uid": uid, "box": [0, 0, 10, 10]}

    def _body(self):
        return self._blk("Text", u"本文" * 400, "u0_9")

    def test_keywords_absent_when_no_label(self):
        import qc
        dd = self._doc("d1", {"title": {"value": "題"}}, [self._body()])
        self.assertEqual(qc.presence_of("d1", dd)["keywords"], qc.ABSENT)

    def test_keywords_missing_when_jp_line_unparsed(self):
        import qc
        dd = self._doc("d2", {"keywords": [], "keywords_lines": [u"キーワード：熱"]},
                       [self._blk("Text", u"キーワード：熱, 流れ"), self._body()])
        self.assertEqual(qc.presence_of("d2", dd)["keywords"], qc.MISSING)

    def test_keywords_absent_when_only_english_line(self):
        # 日文文献只印英文 KEYWORDS 行 → 日文关键词"原文献无", 英文作补充(不能当主项)
        import qc
        body_ja = self._blk("Text", u"本稿では実験を行い、結果を考察する。" * 60, "u0_9")
        blocks = [self._blk("Text", u"ナトリウム反応の研究"),
                  self._blk("Text", "KEYWORDS: sodium, reaction", "u0_2"), body_ja]
        dd = self._doc("d3", {"keywords": [u"反応"], "keywords_source": "auto",
                              "keywords_lines": ["KEYWORDS: sodium, reaction"]}, blocks)
        self.assertEqual(qc.presence_of("d3", dd)["keywords"], qc.ABSENT)

    def test_abstract_absent_when_only_english_abstract(self):
        import qc
        en = "Supercritical carbon dioxide is being investigated as a material. " * 2
        blocks = [self._blk("Text", u"石川 浩康", "u0_1"),
                  self._blk("Text", "Hiroyasu ISHIKAWA, Tokyo Institute of Technology", "u0_2"),
                  self._blk("Text", en, "u0_3"), self._body()]
        meta = {"abstract": {"value": en, "confidence": {"source": "abstract_en"}},
                "abstract_en": {"value": en}, "authors": [{"name": u"石川 浩康"}]}
        dd = self._doc("d4", meta, blocks)
        self.assertEqual(qc.presence_of("d4", dd)["abstract"], qc.ABSENT)

    def test_abstract_missing_when_jp_paragraph_exists(self):
        import qc
        en = "Supercritical carbon dioxide is being investigated as a material. " * 2
        jp = u"本稿では超臨界二酸化炭素を用いた冷却系の安全性について実験的に検討した。" * 3
        blocks = [self._blk("Text", jp, "u0_1"),
                  self._blk("Text", en, "u0_2"), self._body()]
        meta = {"abstract": {"value": en, "confidence": {"source": "abstract_en"}},
                "abstract_en": {"value": en}}
        dd = self._doc("d5", meta, blocks)
        self.assertEqual(qc.presence_of("d5", dd)["abstract"], qc.MISSING)

    def test_entity_unknown_without_ner_product(self):
        import qc
        dd = self._doc("d6", {"title": {"value": "題"}}, [self._body()], ner_recs=None)
        p = qc.presence_of("d6", dd)
        for k in ("funding", "software", "datasets"):
            self.assertEqual(p[k], qc.UNKNOWN)

    def test_entity_absent_when_ner_ran_and_found_nothing(self):
        import qc
        dd = self._doc("d7", {"title": {"value": "題"}}, [self._body()], ner_recs=[])
        p = qc.presence_of("d7", dd)
        for k in ("funding", "software", "datasets"):
            self.assertEqual(p[k], qc.ABSENT)

    def test_qc_of_does_not_count_absent_as_missing(self):
        import qc
        dd = self._doc("d8", {"title": {"value": "題"}, "keywords": []}, [self._body()])
        r = qc.qc_of("d8", out_dir=self.out, ner_root=self.ner)
        self.assertNotIn(u"关键词", r["issues"])
        self.assertEqual(r["presence"]["keywords"], qc.ABSENT)


class LanguageTierTest(unittest.TestCase):
    """主项/补充分离(2026-11-26 用户定): 英文只能当补充, 不能占原文语种字段的位置。"""

    def _ov(self, meta, presence=None):
        return viewer._meta_overview(meta, None, None, ents=None, body_chars=3000,
                                     presence=presence or {})

    def test_english_abstract_is_not_shown_as_main(self):
        en = "Supercritical carbon dioxide is being investigated as a material for cooling."
        meta = {"abstract": {"value": en, "confidence": {"source": "abstract_en"},
                             "fallback": True},
                "abstract_en": {"value": en, "confidence": {"source": "regex"}}}
        html = self._ov(meta, {"abstract": "absent_in_source"})
        self.assertIn(u"原文未见", html)
        self.assertIn(u"原文仅提供英文摘要", html)
        # 英文正文只能出现在"摘要补充"组里, 不能出现在摘要主行
        self.assertIn(u"摘要补充", html)
        self.assertIn(u'class="msup"', html)
        head = html.split(u"摘要补充")[0]
        self.assertNotIn("Supercritical carbon dioxide", head)

    def test_auto_keywords_are_tagged_not_counted_as_main(self):
        # 抽取层已不再把推定词写进 keywords(2026-11-26), 真实产物只有 keywords_auto
        meta = {"keywords": [u"反応", u"試験"], "keywords_auto": [u"反応", u"試験"],
                "keywords_source": "auto"}
        html = self._ov(meta, {"keywords": "absent_in_source"})
        self.assertIn(u'class="mauto"', html)
        self.assertIn(u"推定词·非原文", html)
        main = html.split(u"关键词补充")[0]
        self.assertIn(u"原文未见", main)
        self.assertNotIn(u"反応", main)          # 推定词不进主行

    def test_legacy_auto_keywords_without_keywords_auto(self):
        # 存量产物: keywords 里还是 auto 词但没有 keywords_auto —— 主行仍写"原文献无"
        meta = {"keywords": [u"反応"], "keywords_source": "auto"}
        html = self._ov(meta, {"keywords": "absent_in_source"})
        main = html.split(u"关键词补充")[0]
        self.assertIn(u"原文未见", main)
        self.assertNotIn(u"反応", main)

    def test_title_en_is_supplementary_row(self):
        meta = {"title": {"value": u"題名"}, "title_en": {"value": "English Title"}}
        html = self._ov(meta)
        self.assertIn(u'class="mf supp"', html)
        self.assertIn(u'class="msup"', html)


if __name__ == "__main__":
    unittest.main(verbosity=2)
