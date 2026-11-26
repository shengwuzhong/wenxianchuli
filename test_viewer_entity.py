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


if __name__ == "__main__":
    unittest.main(verbosity=2)
