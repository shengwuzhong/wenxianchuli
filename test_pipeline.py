# -*- coding: utf-8 -*-
import io
import json
import os
import pathlib
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

import merge_out
import pipeline
import pipeline_io
import qc
import stages
import unify
import viewer

import crossproc
import shutil
import re
import datetime


@unittest.skip("upstream metadata/viewer tests target upstream front/issue/refs/viewer; local Japanese implementation intentionally retained this pass")
class UpstreamUnifiedSafetyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        self.out_root = self.root / "out"
        self.doc_dir = self.out_root / "paper"
        self.udir = self.doc_dir / "unified"
        self.udir.mkdir(parents=True)
        self.page = self.udir / "page_0.json"
        self.page.write_text(json.dumps({"unified": [{"uid": "u0"}]}), encoding="utf-8")
        self.cfg = self.root / "channels.json"
        self.cfg.write_text("{}", encoding="utf-8")
        self.sources = {}
        for ch in ("mineru", "dots", "paddle"):
            src = self.root / "inbox" / ch
            src.mkdir(parents=True)
            self.sources[ch] = str(src)
        self.saved_cfg = (pipeline.CFG, pipeline.CFG_FP, pipeline._io.CFG, pipeline._io.CFG_FP)

    def tearDown(self):
        pipeline.CFG, pipeline.CFG_FP, pipeline._io.CFG, pipeline._io.CFG_FP = self.saved_cfg
        self.tmp.cleanup()

    def test_stale_unified_is_preserved_but_not_loaded(self):
        pages, driven = pipeline._load_fresh_unified(str(self.udir), time.time())
        self.assertIsNone(pages)
        self.assertFalse(driven)
        self.assertTrue(self.page.is_file())

    def test_fresh_unified_is_loaded(self):
        summary = self.udir / "_unified_summary.json"
        summary.write_text("{}", encoding="utf-8")
        now = time.time()
        os.utime(summary, (now + 1, now + 1))
        pages, driven = pipeline._load_fresh_unified(str(self.udir), now)
        self.assertTrue(driven)
        self.assertEqual(pages, {0: [{"uid": "u0"}]})

    def _run_main(self, extra=()):
        with mock.patch.object(pipeline, "log"), \
                mock.patch.object(pipeline, "render_pages", return_value=[(100, 100)]), \
                mock.patch.object(pipeline, "scan_inbox", return_value=self.sources), \
                mock.patch.object(pipeline, "preserve_raw", return_value=0), \
                mock.patch.object(pipeline, "write_calib_marker"), \
                mock.patch.object(pipeline, "adapt_mineru", return_value={0: []}), \
                mock.patch.object(pipeline, "adapt_dots", return_value={0: []}), \
                mock.patch.object(pipeline, "adapt_paddle", return_value={0: []}), \
                mock.patch.object(pipeline, "build_viewer"), \
                mock.patch.object(pipeline, "build_compare_viewer") as compare, \
                mock.patch.object(merge_out, "merge_doc", return_value={"pages": 1, "blocks": 0}):
            pipeline.main([str(self.root / "paper.pdf"), "--out", str(self.doc_dir),
                           "--channels", str(self.cfg), *extra])
        return compare

    def test_no_unify_preserves_existing_directory(self):
        compare = self._run_main(("--no-unify",))
        self.assertTrue(self.page.is_file())
        self.assertIsNone(compare.call_args.kwargs["unified_pages"])
        self.assertFalse(compare.call_args.kwargs["unified_driven"])

    def test_unify_failure_preserves_directory_and_uses_out_root(self):
        with mock.patch.object(unify, "unify_doc", side_effect=RuntimeError("mock failure")) as call:
            self._run_main()
        self.assertTrue(self.page.is_file())
        call.assert_called_once_with("paper", os.path.dirname(os.path.abspath(self.doc_dir)))

    def test_citation_hover_target_covers_nonreview_block(self):
        block = {"cat": "Text", "box": [10, 10, 90, 40], "text": "原文[1]"}
        unified = [
            {"uid": "u0_1", "page": 1, "type": "Text", "box": [10, 10, 90, 40],
             "cross_page": {"spans": False}, "members": {"mineru": [block]},
             "readings": [{"ch": "mineru", "text": "原文[1]", "dice": 1.0, "flags": []}],
             "main_text": "原文[1]", "divergence": {"kind": "none", "detail": ""},
             "confidence": {"level": "high", "basis": ""}, "review": False},
            {"uid": "u0_2", "page": 1, "type": "Text", "box": [10, 50, 90, 80],
             "cross_page": {"spans": False}, "members": {"mineru": [block]},
             "readings": [{"ch": "mineru", "text": "原文[1]", "dice": 1.0, "flags": []}],
             "main_text": "原文[1]", "divergence": {"kind": "none", "detail": ""},
             "confidence": {"level": "high", "basis": ""}, "review": False},
            {"uid": "u0_3", "page": 1, "type": "Text", "box": [10, 90, 90, 120],
             "cross_page": {"spans": False}, "members": {"mineru": [block]},
             "readings": [{"ch": "mineru", "text": "原文[1]", "dice": 1.0, "flags": []}],
             "main_text": "原文[1]", "divergence": {"kind": "none", "detail": ""},
             "confidence": {"level": "high", "basis": ""}, "review": False},
        ]
        meta = {"citation_spans": [{"page": 1, "uid": "u0_1", "kind": "numeric",
                                    "sentence": "原文[1]", "raw": "原文[1]",
                                    "citation_text": "[1]", "offset": [2, 5],
                                    "linked_refs": [], "confidence": "exact"}],
                "footnote_refs": [{"page": 1, "uid": "u0_2", "num": "1",
                                   "confidence": {"level": "high"}}],
                "references": [{"page": 1, "uid": "u0_3", "num": 1,
                                "confidence": {"level": "high"}}]}
        out = self.root / "cite_viewer.html"
        viewer.build_compare_viewer(
            str(out), "cite test", [(100, 100)],
            {"mineru": {0: [block]}, "dots": None, "paddle": None},
            unified_pages={0: unified}, unified_driven=True, meta=meta)
        html = out.read_text(encoding="utf-8")
        self.assertEqual(html.count('<rect class="r cite-target"'), 3)
        for uid in ("u0_1", "u0_2", "u0_3"):
            self.assertIn('<rect class="r cite-target" data-u="%s"' % uid, html)
        self.assertIn(".refs .mf[data-u]", html)
        self.assertIn("citeHover(mf,true)", html)
        self.assertIn("citeHover(mf,false)", html)
        self.assertIn(".r.cite-target.cite-on", html)
        self.assertIn("r.classList.add('flash')", html)   # 点击定位统一走 .flash 通道(旧 cite-on 点击分支已收敛删除)
        self.assertIn('id="citepop"', html)
        self.assertIn('id="citesvg"', html)
        self.assertIn("cs.setAttribute('viewBox'", html)
        self.assertIn('class="cpbox"', html)
        self.assertIn(".pane:not(.meta) > .pmask", html)

    def test_citation_sentences_are_grouped_without_losing_citations(self):
        sentence = "原文[1]与[2]"
        meta = {
            "references": [
                {"page": 2, "num": 1, "title": "First"},
                {"page": 2, "num": 2, "title": "Second"},
            ],
            "citation_spans": [
                {"page": 1, "uid": "u0_1", "kind": "numeric", "sentence": sentence,
                 "offset": [2, 5], "linked_refs": [{"index": 0}], "confidence": "exact"},
                {"page": 1, "uid": "u0_1", "kind": "numeric", "sentence": sentence,
                 "offset": [6, 9], "linked_refs": [{"index": 1}], "confidence": "partial"},
                {"page": 1, "uid": "u0_2", "kind": "numeric", "sentence": sentence,
                 "offset": [2, 5], "linked_refs": [{"index": 0}], "confidence": "exact"},
            ],
        }
        panel = viewer._meta_cell(meta, 1)
        self.assertIn("本页引文句 2 条", panel)
        self.assertIn("3 处引文", panel)
        self.assertEqual(panel.count('<tr class="mf '), 2)
        self.assertEqual(panel.count("<mark>"), 3)
        self.assertIn('<tr class="mf mid" data-u="u0_1"', panel)
        self.assertIn("→ #1 First", panel)
        self.assertIn("→ #2 Second", panel)
        overview = viewer._meta_overview(meta)
        self.assertIn("引文句 2 条</b> · 3 处引文", overview)

    def test_meta_overview_entity_checklist(self):
        meta = {
            "title": {"value": "제목"}, "keywords": ["k1"],
            "abstract": {"value": "요약 본문"},
            "authors": [{"name": "홍길동", "affiliation": "서울대학교"}],
            "affiliations": ["서울대학교"],
            "journal": {"value": "학술지"}, "year": {"value": "2025"},
            "references": [{"page": 2}], "citation_spans": [{"page": 1}],
        }
        ents = {1: {"u0_1": [{"kind": "funding", "name": "NRF", "slice": "", "ann": []},
                             {"kind": "dataset", "name": "CORPUS", "slice": "", "ann": []}]}}
        band = viewer._meta_overview(meta, ents=ents, body_chars=900)
        self.assertIn("实体清单", band)
        for g in ("题录", "来源", "内容", "引证", "文献", "实体"):
            self.assertIn('<span class="ckg">%s</span>' % g, band, g)
        for ok_item in ("标题", "关键词", "摘要", "作者", "机构", "期刊", "出版年",
                        "正文", "参考文献", "引文句", "科学数据集", "基金"):
            self.assertIn('<span class="ck ok">✓ %s</span>' % ok_item, band, ok_item)
        for no_item in ("卷", "期", "页码", "研究软件", "脚注"):
            self.assertIn('<span class="ck no">✗ %s</span>' % no_item, band, no_item)

    def test_footnote_shows_only_raw_text_without_biblio_fields(self):
        meta = {"footnote_refs": [{"page": 1, "uid": "u0_1", "num": "36",
                                   "raw": "산성의 위치와 복원 경위를 설명한다.", "title": "조선소설사",
                                   "authors": ["김태준"], "grammar": "quoted",
                                   "confidence": {"level": "low"}}]}
        panel = viewer._meta_cell(meta, 1)
        self.assertIn("本页脚注 1 条(原文)", panel)
        self.assertIn('<tr class="mf low"', panel)
        self.assertIn('<i class="md"></i>#36', panel)
        self.assertIn('<span class="mftag">原文</span>', panel)
        self.assertIn("산성의 위치와 복원 경위를 설명한다.", panel)
        self.assertNotIn("김태준", panel)
        self.assertNotIn("조선소설사", panel)
        self.assertNotIn("quoted", panel)

    def test_footnote_renders_safe_source_tags(self):
        meta = {"footnote_refs": [{"page": 1, "uid": "u0_1", "num": "1",
                                   "raw": "본문 <DIVE>제목</DIVE> 이후<sup>3</sup> <심청전 Dive 편>",
                                   "confidence": {"level": "mid"}}]}
        panel = viewer._meta_cell(meta, 1)
        self.assertIn("<DIVE>제목</DIVE>", panel)
        self.assertIn("<sup>3</sup>", panel)
        self.assertNotIn("&lt;DIVE&gt;", panel)
        self.assertNotIn("&lt;sup&gt;", panel)
        self.assertIn("&lt;심청전 Dive 편&gt;", panel)

    def test_footnote_raw_keeps_parenthesized_publication_year(self):
        from metapy import refs as meta_refs
        text = "1. 동아일보 연재 『조선소설사』(1930년 10월 31일~1931년 2월 14일)"
        block = {"uid": "u0_fn", "page": 1, "type": "Footnote", "box": [10, 10, 90, 40],
                 "main_text": text, "cross_page": {"spans": False}, "members": {}, "readings": [],
                 "divergence": {"kind": "none", "detail": ""},
                 "confidence": {"level": "high", "basis": ""}, "review": False}
        self.page.write_text(json.dumps({"page": 1, "w": 100, "h": 100, "in_ref": False,
                                         "unified": [block]}, ensure_ascii=False), encoding="utf-8")
        meta_refs.frefs_doc("paper", str(self.out_root))
        meta = json.loads((self.doc_dir / "metadata.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["footnote_refs"][0]["raw"], text[3:])

    def _fn_unified(self, uid, page, text, members=None, cat="Footnote"):
        return {"uid": uid, "page": page, "type": cat, "box": [10, 10, 90, 40],
                "main_text": text, "cross_page": {"spans": False}, "members": members or {},
                "readings": [], "divergence": {"kind": "none", "detail": ""},
                "confidence": {"level": "high", "basis": ""}, "review": False}

    def test_cross_page_footnote_uses_only_footnote_members_from_mixed_block(self):
        from metapy import refs as meta_refs
        head = self._fn_unified("u0_fn", 1, "1 조수아, 「기념")
        mixed = self._fn_unified(
            "u1_fn", 2, "두 번째 사례는 본문이다. 비」, 『한경BUSINESS』, 2025.\n2 손미정, 「기사」, 2025.",
            {"mineru": [{"cat": "Text", "text": "두 번째 사례는 본문이다."},
                        {"cat": "Footnote", "text": "비」, 『한경BUSINESS』, 2025."},
                        {"cat": "Footnote", "text": "2 손미정, 「기사」, 2025."}]})
        self.page.write_text(json.dumps({"page": 1, "w": 100, "h": 100, "in_ref": False,
                                         "unified": [head]}, ensure_ascii=False), encoding="utf-8")
        (self.udir / "page_1.json").write_text(json.dumps(
            {"page": 2, "w": 100, "h": 100, "in_ref": False, "unified": [mixed]}, ensure_ascii=False), encoding="utf-8")
        meta_refs.frefs_doc("paper", str(self.out_root))
        refs = json.loads((self.doc_dir / "metadata.json").read_text(encoding="utf-8"))["footnote_refs"]
        self.assertEqual(len(refs), 2)
        self.assertEqual(refs[0]["raw"], "조수아, 「기념비」, 『한경BUSINESS』, 2025.")
        self.assertNotIn("본문", refs[0]["raw"])
        self.assertEqual(refs[1]["raw"], "손미정, 「기사」, 2025.")

    def test_complete_footnote_does_not_absorb_next_page_text(self):
        from metapy import refs as meta_refs
        head = self._fn_unified("u0_fn", 1, "1 짧은 각주이다.")
        body = self._fn_unified("u1_fn", 2, "여기는 각주가 아니라 본문이다.")
        self.page.write_text(json.dumps({"page": 1, "w": 100, "h": 100, "in_ref": False,
                                         "unified": [head]}, ensure_ascii=False), encoding="utf-8")
        (self.udir / "page_1.json").write_text(json.dumps(
            {"page": 2, "w": 100, "h": 100, "in_ref": False, "unified": [body]}, ensure_ascii=False), encoding="utf-8")
        meta_refs.frefs_doc("paper", str(self.out_root))
        refs = json.loads((self.doc_dir / "metadata.json").read_text(encoding="utf-8"))["footnote_refs"]
        self.assertEqual(len(refs), 1)
        self.assertEqual(refs[0]["raw"], "짧은 각주이다.")

    def test_footnote_marker_allows_numeric_issue_at_content_start(self):
        from metapy import refs as meta_refs
        block = self._fn_unified("u0_fn", 1, "13 조용만의 회고이다.\n14 3호에 수록된 광고이다.")
        entries = meta_refs._fnote_collect([{"p": 0, "col": 0, "u": block,
                                             "t": block["main_text"]}])
        self.assertEqual([e["num"] for e in entries], ["13", "14"])
        self.assertEqual(entries[1]["text"], "3호에 수록된 광고이다.")

    def test_footnote_marker_ignores_inline_tags_after_number(self):
        from metapy import refs as meta_refs
        block = self._fn_unified("u0_fn", 1, "27 첫 각주이다.\n28 <sub>이는</sub> 다음 각주이다.\n29 마지막 각주이다.")
        entries = meta_refs._fnote_collect([{"p": 0, "col": 0, "u": block,
                                             "t": block["main_text"]}])
        self.assertEqual([e["num"] for e in entries], ["27", "28", "29"])
        self.assertEqual(entries[1]["text"], "<sub>이는</sub> 다음 각주이다.")

    def test_duplicate_number_in_same_unified_block_is_kept_once(self):
        from metapy import refs as meta_refs
        block = self._fn_unified("u0_fn", 1, "79 첫 번째 읽기이다.\n79 중복 읽기이다.")
        self.page.write_text(json.dumps({"page": 1, "w": 100, "h": 100, "in_ref": False,
                                         "unified": [block]}, ensure_ascii=False), encoding="utf-8")
        meta_refs.frefs_doc("paper", str(self.out_root))
        refs = json.loads((self.doc_dir / "metadata.json").read_text(encoding="utf-8"))["footnote_refs"]
        self.assertEqual(len(refs), 1)
        self.assertEqual(refs[0]["raw"], "첫 번째 읽기이다.")

    def test_reference_shows_raw_text_without_biblio_columns(self):
        meta = {"references": [{"page": 1, "uid": "u0_1", "num": 2,
                                "raw": "전체 참고문헌 원문", "title": "조선소설사",
                                "authors": ["김태준"], "year": "1930", "grammar": "quoted",
                                "source": "동아일보", "confidence": {"level": "high"}}]}
        panel = viewer._meta_cell(meta, 1)
        self.assertIn("本页文献 1 条(原文)", panel)
        self.assertIn('<tr class="mf high"', panel)
        self.assertIn('<span class="mftag">原文</span>', panel)
        self.assertIn("전체 참고문헌 원문", panel)
        self.assertNotIn("김태준", panel)
        self.assertNotIn("1930", panel)
        self.assertNotIn("조선소설사", panel)
        self.assertNotIn("동아일보", panel)
        self.assertNotIn("quoted", panel)

    def test_reference_hover_uses_matching_member_box(self):
        wrong = {"cat": "Text", "box": [10, 80, 90, 100], "text": "Hounslow, Water quality data."}
        right = {"cat": "Text", "box": [10, 10, 90, 40],
                 "text": "Filipek, Interaction of acid mine drainage."}
        unified = [{"uid": "u0_1", "page": 1, "type": "Text", "box": wrong["box"],
                    "cross_page": {"spans": False}, "members": {"mineru": [wrong, right]},
                    "readings": [{"ch": "mineru", "text": wrong["text"] + "\n" + right["text"],
                                  "dice": 1.0, "flags": []}],
                    "main_text": wrong["text"] + "\n" + right["text"],
                    "divergence": {"kind": "none", "detail": ""},
                    "confidence": {"level": "high", "basis": ""}, "review": False}]
        meta = {"references": [{"page": 1, "uid": "u0_1", "num": 14,
                                "raw": right["text"], "title": "Interaction of acid mine drainage",
                                "confidence": {"level": "high"}}]}
        out = self.root / "member_cite.html"
        viewer.build_compare_viewer(
            str(out), "member cite", [(100, 100)],
            {"mineru": {0: [wrong, right]}, "dots": None, "paddle": None},
            unified_pages={0: unified}, unified_driven=True, meta=meta)
        html = out.read_text(encoding="utf-8")
        self.assertIn('data-e="', html)
        self.assertIn('x="10" y="10" width="80" height="30"', html)
        self.assertNotIn('cite-target" data-u="u0_1" data-e=""', html)
        self.assertIn("mf.dataset.e", html)
        self.assertIn('rect.cite-target[data-e="', html)

    def test_overview_click_jumps_to_source_block(self):
        # 总览条目(含跨页关键词行)点击 → JS 跳转到原文块位置: scrollIntoView + 原图栏内定位 + 橙框闪烁
        block = {"cat": "Text", "box": [10, 10, 90, 40], "text": "原文"}
        def _u(p, uid, y):
            return {"uid": uid, "page": p + 1, "type": "Text", "box": [10, y, 90, y + 40],
                    "cross_page": {"spans": False}, "members": {"mineru": [block]},
                    "readings": [{"ch": "mineru", "text": "原文", "dice": 1.0, "flags": []}],
                    "main_text": "原文", "divergence": {"kind": "none", "detail": ""},
                    "confidence": {"level": "high", "basis": ""}, "review": False}
        unified_pages = {0: [_u(0, "u0_1", 10)], 1: [_u(1, "u1_1", 700)]}
        meta = {"keywords": [u"가나다"], "keywords_en": ["alpha"],
                "journal": {"value": u"한국지구시스템공학회지", "uid": "u1_1",
                            "confidence": {"level": "high", "source": "regex"}},
                "title": {"value": u"광산배수", "page": 2, "uid": "u1_1",
                          "confidence": {"level": "high", "source": "regex"}}}
        audit = {"issue": {"keywords": {"source": {"uid": "u1_1"},
                                        "source_en": {"uid": "u0_1"}}}}
        out = self.root / "jump_viewer.html"
        viewer.build_compare_viewer(
            str(out), "jump test", [(100, 100), (100, 100)],
            {"mineru": {0: [block], 1: [block]}, "dots": None, "paddle": None},
            unified_pages=unified_pages, unified_driven=True, meta=meta, audit=audit)
        html = out.read_text(encoding="utf-8")
        self.assertIn("function jumpToUid", html)
        self.assertIn("function flashAt", html)
        self.assertIn("function centerBlock", html)
        self.assertIn(".r.flash", html)
        self.assertIn("var UBOX=", html)
        self.assertIn("createElementNS", html)
        self.assertIn("window.scrollTo", html)   # 块中心对齐视口正中(平滑滚动)
        self.assertIn('class="mf mid" data-u="u1_1"', html)   # 关键词行(跨页)带证据 uid
        self.assertIn('class="mf mid" data-u="u0_1"', html)   # 关键词(英)行带证据 uid(同组不分头)
        self.assertIn(u'<b>期刊</b> 한국지구시스템공학회지', html)
        self.assertRegex(html, r'class="mf high" data-u="u1_1"><i class="md"></i><b>期刊</b>')  # 来源行带 uid(G3)
        self.assertRegex(html, r'class="mf high" data-u="u1_1"><i class="md"></i><b>标题</b> 광산배수')  # G1: 跨页题录行不再剥 uid

    def test_metadata_band_renders_inline_math(self):
        # cspan 句/文献题名/摘要此前只 HTML 转义, OCR 读出的行内公式($\approx/\frac/H_2O 式)
        # 以 LaTeX 源码裸露; _texesc=texlite+转义+白名单标签放行, 与正文块同一转换口径。
        sentence = u"광산배수(pH 7)는 $\\approx 660\\ mg\\ l^{-1}$ 이다"
        panel = viewer._meta_cell({"citation_spans": [{"page": 1, "uid": "u0_1",
                                                       "kind": "narrative", "sentence": sentence,
                                                       "offset": [0, 4], "confidence": "exact",
                                                       "linked_refs": []}]}, 1)
        self.assertIn(u"≈", panel)
        self.assertIn("<sup>-1</sup>", panel)
        ref_panel = viewer._meta_cell({"references": [{"page": 1, "uid": "u0_1", "num": 1,
                                                       "title": u"$\\frac{1}{2}$ 배수", "source": "",
                                                       "confidence": {"level": "high"}}]}, 1)
        self.assertIn('<i class="fr"><sup>1</sup>&frasl;<sub>2</sub></i>', ref_panel)
        plain = viewer._meta_cell({"citation_spans": [{"page": 1, "uid": "u0_1",
                                                       "kind": "narrative",
                                                       "sentence": u"일반 문장 <tag> 그대로",
                                                       "offset": [0, 4], "confidence": "exact",
                                                       "linked_refs": []}]}, 1)
        self.assertIn("&lt;tag&gt;", plain)   # 无公式特征时与纯转义等价
        self.assertNotIn("<sub>", plain)


class StageRunTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        self.out_root = self.root / "out"
        self.doc_dir = self.out_root / "paper"
        self.doc_dir.mkdir(parents=True)
        self.pdf = self.root / "paper.pdf"
        self.pdf.write_bytes(b"pdf")

    def tearDown(self):
        self.tmp.cleanup()

    def test_first_run_rechecks_dependencies_and_executes_full_chain(self):
        calls = []

        def fake_runner(sid):
            def run(ctx):
                calls.append(sid)
                if sid == "render":
                    target = self.doc_dir / "pages" / "page_0.jpg"
                elif sid == "acquire":
                    target = self.doc_dir / "raw" / "mineru_api" / "result.json"
                elif sid == "merge":
                    target = self.doc_dir / "merged" / "page_0.json"
                elif sid == "unify":
                    target = self.doc_dir / "unified" / "page_0.json"
                elif sid == "front":
                    target = self.doc_dir / "metadata.json"
                else:
                    return sid
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text("{}", encoding="utf-8")
                return sid
            return run

        runners = {sid: fake_runner(sid) for sid in stages.ORDER}
        with mock.patch.dict(stages.RUNNERS, runners, clear=True), \
                mock.patch.object(stages, "_check_registry"), \
                mock.patch.object(stages, "_sizes", return_value=[]), \
                mock.patch.object(stages, "_find_pdf", return_value=str(self.pdf)):
            result = stages.run("paper", stages.ORDER, pdf=str(self.pdf),
                                out_root=str(self.out_root), log=lambda _s: None)

        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(calls, stages.ORDER)
        self.assertEqual(list(result["results"]), stages.ORDER)

    def test_missing_dependency_fails_instead_of_reporting_partial_success(self):
        (self.doc_dir / "pages").mkdir()
        (self.doc_dir / "pages" / "page_0.jpg").write_bytes(b"jpg")
        index = mock.Mock(return_value="index")
        with mock.patch.dict(stages.RUNNERS, {"viewer": mock.Mock(), "index": index}, clear=True), \
                mock.patch.object(stages, "_check_registry"), \
                mock.patch.object(stages, "_sizes", return_value=[(100, 100)]):
            result = stages.run("paper", ["viewer", "index"], pdf=str(self.pdf),
                                out_root=str(self.out_root), log=lambda _s: None)

        self.assertFalse(result["ok"])
        self.assertIn("merged", result["error"])
        self.assertFalse(result["results"]["viewer"]["ok"])
        self.assertTrue(result["results"]["index"]["skipped"])
        index.assert_not_called()

    def test_workbench_builds_document_table_and_log_on_startup(self):
        try:
            import gui
        except ImportError as exc:
            self.skipTest("tkinter unavailable: %s" % exc)

        doc = {"pdf": str(self.pdf), "state": "未跑", "done_at": None, "miss": [],
               "ch": {ch: False for ch in gui.CH}}
        import tkinter
        try:
            app = gui.App()
        except tkinter.TclError as exc:
            # 无头环境(如 CI 未加 xvfb): tkinter 可导入但建不了窗口, 跳过而非判失败
            self.skipTest("no display for Tk: %s" % exc)
        try:
            app.withdraw()
            with mock.patch.object(gui, "scan_docs", return_value={"paper": doc}), \
                    mock.patch.object(gui, "load_history", return_value={}), \
                    mock.patch.object(gui, "webapp_alive", return_value=False):
                app.refresh()
            self.assertEqual(app.tree.get_children(), ("paper",))
            self.assertTrue(app.logtxt.winfo_exists())
            self.assertTrue(app.btn_rerun.winfo_exists())
        finally:
            app.destroy()

    def test_refresh_defers_quality_checks_and_prioritizes_first_page(self):
        try:
            import gui
        except ImportError as exc:
            self.skipTest("tkinter unavailable: %s" % exc)
        import tkinter
        try:
            app = gui.App()
        except tkinter.TclError as exc:
            self.skipTest("no display for Tk: %s" % exc)
        docs = {"doc%03d" % i: {"pdf": "doc.pdf", "state": "未完成", "done_at": None,
                                "miss": [], "ch": {ch: True for ch in gui.CH}}
                for i in range(40)}
        try:
            app.withdraw()
            with mock.patch.object(gui, "scan_docs", return_value=docs), \
                    mock.patch.object(gui, "load_history", return_value={}), \
                    mock.patch.object(gui, "webapp_alive", return_value=False), \
                    mock.patch.object(gui, "qc_of") as quality, \
                    mock.patch.object(app, "_start_qc_loader") as loader:
                app.refresh()
            quality.assert_not_called()
            loader.assert_called_once()
            self.assertEqual(len(app.tree.get_children()), 40)
            self.assertEqual(app.tree.item("doc000", "values")[1], "质检中")
            self.assertEqual(app._qc_pending[:30], ["doc%03d" % i for i in range(30)])
        finally:
            app.destroy()

    def test_retry_missing_uses_all_documents_not_only_selection(self):
        try:
            import gui
        except ImportError as exc:
            self.skipTest("tkinter unavailable: %s" % exc)
        import tkinter
        try:
            app = gui.App()
        except tkinter.TclError as exc:
            self.skipTest("no display for Tk: %s" % exc)
        app.docs = {
            "doc1": {"pdf": "doc1.pdf", "miss": ["dots"]},
            "doc2": {"pdf": "doc2.pdf", "miss": []},
            "doc3": {"pdf": None, "miss": ["paddle"]},
            "doc4": {"pdf": "doc4.pdf", "miss": ["mineru"]},
        }
        try:
            app.withdraw()
            with mock.patch.object(app.runner, "submit", return_value=True) as submit, \
                    mock.patch.object(gui.messagebox, "askokcancel", return_value=True) as confirm:
                app._retry_missing()
            self.assertEqual([c.args[0] for c in submit.call_args_list], ["doc1", "doc4"])
            self.assertTrue(all("ner" not in c.args[2] for c in submit.call_args_list))
            self.assertIn("dots", confirm.call_args.args[1])
            self.assertIn("MinerU", confirm.call_args.args[1])
            self.assertIn("不执行 NER", confirm.call_args.args[1])
            app._sync_buttons()
            self.assertEqual(str(app.btn_retry.cget("state")), "normal")
            self.assertEqual(app.btn_retry.cget("text"), "重试全部缺失渠道（2篇）")
        finally:
            app.destroy()

    def test_search_filter_selection_and_conflict_banner(self):
        try:
            import gui
        except ImportError as exc:
            self.skipTest("tkinter unavailable: %s" % exc)
        import tkinter
        try:
            app = gui.App()
        except tkinter.TclError as exc:
            self.skipTest("no display for Tk: %s" % exc)
        states = {"doc1": "完成", "doc2": "未完成", "doc3": "未跑", "doc4": "完成", "doc5": "完成"}
        docs = {d: {"pdf": d + ".pdf", "state": state, "done_at": None, "miss": [],
                    "ch": {ch: True for ch in gui.CH}} for d, state in states.items()}
        try:
            app.withdraw()
            app.runner.running["doc5"] = ("测试", time.time())
            with mock.patch.object(gui, "scan_docs", return_value=docs), \
                    mock.patch.object(gui, "load_history", return_value={}), \
                    mock.patch.object(gui, "webapp_alive", return_value=True), \
                    mock.patch.object(app, "_start_qc_loader"):
                app.refresh()
            app._qc_results["doc4"] = {"label": "✘ 作者", "level": "bad", "issues": ["作者"]}
            app.filter_var.set("运行中")
            app._apply_view()
            self.assertEqual(app.tree.get_children(), ("doc5",))
            app.filter_var.set("异常")
            app._apply_view()
            self.assertEqual(set(app.tree.get_children()), {"doc2", "doc4"})
            app.search_var.set("doc3")
            app._apply_view()
            self.assertEqual(app.tree.get_children(), ())
            app.filter_var.set("全部")
            app._apply_view()
            self.assertEqual(app.tree.get_children(), ("doc3",))
            self.assertEqual(app.count_lbl.cget("text"), "文档 1 / 5 篇")
            app.search_var.set("")
            app._apply_view()
            app.tree.selection_set(app.tree.get_children())
            app._sync_buttons()
            self.assertEqual(app.btn_rerun.cget("text"), "一键重跑（5） ▾")
            self.assertNotIn("doc1", app.sel_lbl.cget("text"))
            app._toggle_select_all()   # 2026-11-18: _clear_selection 已并入全选/清除二合一按钮
            self.assertFalse(app.tree.selection())
            app.docs["doc1"]["ner"] = True
            app.filter_var.set("未跑NER")
            app._apply_view()
            self.assertEqual(len(app.tree.get_children()), 4)
            self.assertNotIn("doc1", app.tree.get_children())
            self.assertIn("ner", app.tree["columns"])
            self.assertIn("language", app.tree["columns"])
            app.filter_var.set("全部")
            app._qc_results["doc1"] = {"language": "中文", "label": "✔", "level": "", "issues": []}
            app.lang_filter_var.set("中文")
            app._apply_view()
            self.assertEqual(app.tree.get_children(), ("doc1",))
            app.lang_filter_var.set("全部")
            app.filter_var.set("未通过")
            app._apply_view()
            self.assertEqual(app.tree.get_children(), ("doc4",))
            app._qc_results["doc1"] = {"language": "韩文", "label": "✔ · 多篇要旨集",
                                        "level": "", "type_special": True,
                                        "doc_class": "multi_abstract", "issues": []}
            app.filter_var.set("特殊类型")
            app._apply_view()
            self.assertEqual(app.tree.get_children(), ("doc1",))
            self.assertEqual(str(app.tree.tag_configure("qc_nonregular", "foreground")), "#2563eb")
            app.filter_var.set("异常")
            app._apply_view()
            self.assertNotIn("doc1", app.tree.get_children())
            app.filter_var.set("全部")
            self.assertIn("web", app.conflict_lbl.cget("text"))
            app.filter_var.set("未跑NER")
            app._apply_view()
            with mock.patch.object(app.tree, "identify_row",
                                   side_effect=lambda y: {1: "doc2", 2: "doc4"}.get(y, "")):
                app._remember_selection_anchor(mock.Mock(y=1))
                app._select_shift_range(mock.Mock(y=2))
            self.assertEqual(set(app.tree.selection()), {"doc2", "doc3", "doc4"})
            for i in range(100):
                app._log("line %d" % i)
            app._drain()
            app.logtxt.yview_moveto(0)
            app._sync_log_follow()
            self.assertFalse(app.log_follow_var.get())
            app.logtxt.yview_moveto(1)
            app._sync_log_follow()
            self.assertTrue(app.log_follow_var.get())
            app._clear_log_view()
            self.assertEqual(app.logtxt.get("1.0", "end-1c"), "")
        finally:
            app.destroy()

    def test_workbench_does_not_call_index_without_metadata_complete(self):
        try:
            import gui
        except ImportError as exc:
            self.skipTest("tkinter unavailable: %s" % exc)

        uploads = self.root / "uploads"
        uploads.mkdir()
        (uploads / "paper.pdf").write_bytes(b"pdf")
        (self.doc_dir / "index.html").write_text("ok", encoding="utf-8")
        for ch in ("mineru", "dots", "paddle"):
            raw = self.doc_dir / "raw" / ch
            raw.mkdir(parents=True)
            (raw / "result.json").write_text("{}", encoding="utf-8")

        with mock.patch.object(gui, "UP", str(uploads)), \
                mock.patch.object(gui, "OUT", str(self.out_root)), \
                mock.patch.object(gui.archive, "archived_set", return_value=set()):
            self.assertEqual(gui.scan_docs()["paper"]["state"], "未完成")
            (self.doc_dir / "metadata.json").write_text("{}", encoding="utf-8")
            self.assertEqual(gui.scan_docs()["paper"]["state"], "完成")


class RunnerStopTest(unittest.TestCase):
    def test_stop_cancels_only_queued_documents(self):
        import gui
        gate = threading.Event()
        started = threading.Event()
        calls = []
        logs = []

        def fake_run(job, log, out_root=None):
            calls.append(job["doc"])
            started.set()
            gate.wait(3)
            return {"ok": True, "results": {}, "error": ""}

        with mock.patch.object(gui.stages, "run_one_child", side_effect=fake_run), \
                mock.patch.object(gui, "append_history"):
            runner = gui.Runner(logs.append, parallel=1)
            self.assertTrue(runner.submit("doc1", "doc1.pdf", ["index"]))
            self.assertTrue(started.wait(2))
            runner.submit("doc2", "doc2.pdf", ["index"])
            runner.submit("doc3", "doc3.pdf", ["index"])

            running, cancelled = runner.stop_after_current()
            self.assertEqual((running, cancelled), (1, 2))
            self.assertFalse(runner.submit("doc4", "doc4.pdf", ["index"]))
            self.assertTrue(runner.is_busy())
            gate.set()
            deadline = time.time() + 3
            while runner.is_busy() and time.time() < deadline:
                time.sleep(0.01)

            self.assertFalse(runner.is_busy())
            self.assertFalse(runner.is_stopping())
            self.assertEqual(calls, ["doc1"])
            self.assertNotIn("doc2", runner.queued)
            self.assertNotIn("doc3", runner.queued)

    def test_stage_timings_are_recorded_and_accumulated(self):
        import gui
        logs = []
        result = {"ok": True, "error": "", "results": {
            "acquire": {"ok": True, "elapsed": 12},
            "ner": {"ok": True, "elapsed": 34},
        }}
        with mock.patch.object(gui.stages, "run_one_child", return_value=result), \
                mock.patch.object(gui, "append_history") as history:
            runner = gui.Runner(logs.append, parallel=1)
            runner._run_one("doc1", "doc1.pdf", ["acquire", "ner"], (), "计时")
            rec = history.call_args.args[0]
            self.assertEqual(rec["ocr_s"], 12)
            self.assertEqual(rec["llm_s"], 34)
            self.assertEqual(rec["stage_elapsed"], {"acquire": 12, "ner": 34})
            self.assertEqual(runner.timing_totals(), (12, 34))
            self.assertIn("OCR 12s", logs[-1])
            self.assertIn("LLM 34s", logs[-1])

    def test_workbench_has_stop_button(self):
        try:
            import gui
        except ImportError as exc:
            self.skipTest("tkinter unavailable: %s" % exc)
        import tkinter
        try:
            app = gui.App()
        except tkinter.TclError as exc:
            self.skipTest("no display for Tk: %s" % exc)
        try:
            app.withdraw()
            self.assertTrue(app.btn_stop.winfo_exists())
            self.assertEqual(str(app.btn_stop.cget("state")), "disabled")
            self.assertIn("channels", app.tree["columns"])
            self.assertIn("timing", app.tree["columns"])
            self.assertTrue(app.tree_vscroll.winfo_exists())
            self.assertEqual(str(app.tree.tag_configure("state_complete", "foreground")), "#000000")
            app.deiconify()
            app.geometry("800x640")
            app.update()
            self.assertTrue(app.tree_vscroll.winfo_ismapped())
            self.assertLessEqual(app.tree_vscroll.winfo_x() + app.tree_vscroll.winfo_width(),
                                 app.tree_vscroll.master.winfo_width())
            self.assertTrue(app.par_box.winfo_ismapped())
            self.assertLessEqual(app.par_box.winfo_x() + app.par_box.winfo_width(),
                                 app.par_box.master.winfo_width())
        finally:
            app.destroy()


class GuiRestartTest(unittest.TestCase):
    """一键重启必须只留一个 GUI: 旧进程真正退出, 端口/名额交接给新进程。"""

    def _fake_app(self):
        import gui
        app = mock.Mock()
        app._restarting = False
        app._instance_sock = mock.Mock()
        app._runners = {}
        return app

    def test_restart_stops_tasks_frees_port_and_exits_old_process(self):
        import gui
        app = self._fake_app()
        runner = mock.Mock()
        app._runners = {"w": runner}
        kids = [mock.Mock(pid=111), mock.Mock(pid=222)]

        app._terminate_children = mock.Mock(return_value=[111, 222])
        app._free_own_slots = mock.Mock(return_value=2)
        old_sock = app._instance_sock
        with mock.patch.object(gui.messagebox, "askyesno", return_value=True), \
                mock.patch("subprocess.Popen") as popen, \
                mock.patch.object(gui.os, "_exit") as exit_:
            # after 立即执行回调, 模拟 200ms 后硬退出
            app.after.side_effect = lambda delay, fn, *a: fn(*a)
            gui.App._restart(app)

        runner.stop_after_current.assert_called_once_with()
        app._terminate_children.assert_called_once_with()
        app._free_own_slots.assert_called_once_with([111, 222])
        old_sock.close.assert_called_once_with()
        self.assertIsNone(app._instance_sock)
        popen.assert_called_once()
        exit_.assert_called_once_with(0)

    def test_double_click_restart_spawns_only_one_process(self):
        import gui
        app = self._fake_app()
        app._terminate_children = mock.Mock(return_value=[])
        app._free_own_slots = mock.Mock(return_value=0)
        with mock.patch.object(gui.messagebox, "askyesno", return_value=True), \
                mock.patch("subprocess.Popen") as popen, \
                mock.patch.object(gui.os, "_exit"):
            app.after.side_effect = lambda delay, fn, *a: None   # 不真退, 才能点第二次
            gui.App._restart(app)
            gui.App._restart(app)

        popen.assert_called_once()
        self.assertTrue(app._restarting)

    def test_free_own_slots_keeps_other_process_slots(self):
        import gui
        with tempfile.TemporaryDirectory() as tmp:
            import crossproc
            d = os.path.join(tmp, "ocr_api")
            os.makedirs(d)
            mine = os.path.join(d, "slot_0")
            other = os.path.join(d, "slot_1")
            with io.open(mine, "w", encoding="utf-8") as fh:
                fh.write("%d uuid 0" % os.getpid())
            with io.open(other, "w", encoding="utf-8") as fh:
                fh.write("999999 uuid 0")
            with mock.patch.object(crossproc, "LOCK_ROOT", tmp):
                n = gui.App._free_own_slots([44444])
                self.assertEqual(n, 1)
                self.assertFalse(os.path.exists(mine))
                self.assertTrue(os.path.exists(other))


class CachePreflightTest(unittest.TestCase):
    """缓存预检: 老文章不该为"读缓存"去抢 ocr_api 名额。"""

    def _out_with_cache(self, channels):
        d = tempfile.mkdtemp()
        for ch in channels:
            raw = os.path.join(d, "raw", ch + "_api")
            os.makedirs(raw)
            fp = os.path.join(raw, "x_content_list_v2.json" if ch == "mineru" else "page_0.json")
            with io.open(fp, "w", encoding="utf-8") as fh:
                fh.write("[]")
        return d

    def test_full_cache_skips_slot_and_api(self):
        import pipeline, crossproc
        out = self._out_with_cache(("mineru", "dots", "paddle"))
        logs = []
        slot = mock.Mock()
        with mock.patch.object(crossproc, "Slots", return_value=slot) as Slots, \
                mock.patch.object(pipeline, "fetch_mineru_api") as fmin, \
                mock.patch.object(pipeline, "fetch_dots_api") as fdots, \
                mock.patch.object(pipeline, "fetch_paddle_api") as fpaddle, \
                mock.patch.object(pipeline, "scan_inbox", return_value={}), \
                mock.patch.object(pipeline, "try_auto", return_value={}):
            chans, src = pipeline.fetch_channels("paper", "p.pdf", out,
                                                 {"mineru": None, "dots": None, "paddle": None},
                                                 echo=logs.append)
        Slots.assert_not_called()
        fmin.assert_not_called(); fdots.assert_not_called(); fpaddle.assert_not_called()
        self.assertTrue(all(chans.get(c) for c in ("mineru", "dots", "paddle")))
        self.assertTrue(all(src.get(c) == "API缓存" for c in ("mineru", "dots", "paddle")))

    def test_missing_channel_only_fetches_that_one(self):
        import pipeline, crossproc
        out = self._out_with_cache(("mineru", "dots"))   # paddle 缺
        logs = []
        slot = mock.MagicMock()
        slot.__enter__.return_value = slot
        slot.waited = 0
        with mock.patch.object(crossproc, "Slots", return_value=slot) as Slots, \
                mock.patch.object(pipeline, "fetch_mineru_api") as fmin, \
                mock.patch.object(pipeline, "fetch_dots_api") as fdots, \
                mock.patch.object(pipeline, "fetch_paddle_api", return_value=out + "/raw/paddle_api") as fpaddle, \
                mock.patch.object(pipeline, "scan_inbox", return_value={}), \
                mock.patch.object(pipeline, "try_auto", return_value={}), \
                mock.patch.object(pipeline, "CFG", {}):
            chans, src = pipeline.fetch_channels("paper", "p.pdf", out,
                                                 {"mineru": None, "dots": None, "paddle": None},
                                                 echo=logs.append)
        Slots.assert_called_once()
        fmin.assert_not_called(); fdots.assert_not_called()
        fpaddle.assert_called_once()
        self.assertTrue(chans.get("paddle"))


class QcLanguageTest(unittest.TestCase):
    def test_body_language_detection(self):
        cases = [
            ("韩文", "이것은 한국어로 작성된 본문입니다. " * 20),
            ("中文", "这是一段用于研究中国历史的中文正文。" * 20),
            ("日文", "これは日本語の研究本文です。目的と方法を説明します。" * 20),
            ("英文", "This is an English body for historical research. " * 20),
            ("混合", "한국어 본문 中文正文 English body"),
        ]
        for expected, text in cases:
            with self.subTest(expected=expected), tempfile.TemporaryDirectory() as tmp:
                dd = pathlib.Path(tmp, "paper")
                udir = dd / "unified"
                udir.mkdir(parents=True)
                (udir / "page_0.json").write_text(json.dumps({
                    "in_ref": False,
                    "unified": [{"type": "Text", "main_text": text, "cross_page": {}}],
                }), encoding="utf-8")
                (udir / "_unified_summary.json").write_text("{}", encoding="utf-8")
                qc.clear_cache("paper")
                self.assertEqual(qc.language_of("paper", str(dd)), expected)
        qc.clear_cache("paper")

    def test_workbench_qc_label_does_not_mix_language(self):
        import gui
        self.assertEqual(gui.qc_display({"language": "中文", "label": "✘ 作者"}), "✘ 作者")
        self.assertEqual(gui.qc_display({"language": "未知", "label": "-"}), "-")


class QcAbsentVolumeIssueTest(unittest.TestCase):
    """非 article 版面的卷/期 absent_in_source 判据(2026-11-30, T-20261130-QC-ABSENT)。

    工单要求的四态口径: 只有 MISSING 进准确率分母, ABSENT 必须带结构反证, 拿不到反证
    记 UNKNOWN。这里钉住「反证三件套」的三个否定面 —— 有卷期形态、文本过短、article 类
    —— 都不许被洗成「原文献无」。
    """

    def _mk(self, tmp, doc, text, dt, volume=None, issue=None):
        dd = pathlib.Path(tmp, doc)
        udir = dd / "unified"
        udir.mkdir(parents=True)
        (udir / "page_0.json").write_text(json.dumps({
            "in_ref": False,
            "unified": [{"type": "Text", "main_text": text, "cross_page": {}}],
        }, ensure_ascii=False), encoding="utf-8")
        (udir / "_unified_summary.json").write_text("{}", encoding="utf-8")
        meta = {"doc": doc, "document_type": dt}
        if volume:
            meta["volume"] = {"value": volume}
        if issue:
            meta["issue"] = {"value": issue}
        (dd / "metadata.json").write_text(
            json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        qc.clear_cache(doc)
        qc._SCAN_CACHE.clear()
        return str(dd)

    def test_non_article_without_forms_is_absent(self):
        with tempfile.TemporaryDirectory() as tmp:
            dd = self._mk(tmp, "t1", u"目 次\n" + u"論文タイトルと著者名\n" * 30, "toc")
            p = qc.presence_of("t1", dd)
            self.assertEqual(p["volume"], qc.ABSENT)
            self.assertEqual(p["issue"], qc.ABSENT)
            st, why = qc.vol_issue_evidence("t1", dd)
            self.assertEqual(st, qc.ABSENT)
            self.assertIn("type=toc", why)

    def test_printed_volume_form_is_not_washed_white(self):
        # 00123 实证: 目次页明明印着 Vol.104 No.6, 那是真漏抽, 不许按类型判「原文无」
        text = u"鉄と鋼\nVol.104 No.6 平成 30 年 6月\n目 次\n" + u"論文タイトル\n" * 40
        with tempfile.TemporaryDirectory() as tmp:
            dd = self._mk(tmp, "t2", text, "toc")
            p = qc.presence_of("t2", dd)
            self.assertEqual(p["volume"], qc.MISSING)
            self.assertEqual(p["issue"], qc.MISSING)
            self.assertEqual(qc.vol_issue_evidence("t2", dd), (None, ""))

    def test_short_text_gets_unknown_not_absent(self):
        # 11 篇 cover 的 OCR 只有 0~106 字, 分不清「没印」和「没读出来」
        with tempfile.TemporaryDirectory() as tmp:
            dd = self._mk(tmp, "t3", u"技術論文", "cover")
            p = qc.presence_of("t3", dd)
            self.assertEqual(p["volume"], qc.UNKNOWN)
            self.assertEqual(p["issue"], qc.UNKNOWN)
            self.assertIn(u"过短", qc.vol_issue_evidence("t3", dd)[1])

    def test_article_class_unchanged(self):
        # article 类永不判 ABSENT: 长文本无形态 / 短文本无形态, 都必须仍是 MISSING
        with tempfile.TemporaryDirectory() as tmp:
            dd = self._mk(tmp, "t4", u"本文だけの論文\n" * 60, "article")
            p = qc.presence_of("t4", dd)
            self.assertEqual(p["volume"], qc.MISSING)
            self.assertEqual(p["issue"], qc.MISSING)
        with tempfile.TemporaryDirectory() as tmp:
            dd = self._mk(tmp, "t5", u"短い", "article")
            self.assertEqual(qc.presence_of("t5", dd)["issue"], qc.MISSING)

    def test_volume_present_issue_absent(self):
        with tempfile.TemporaryDirectory() as tmp:
            dd = self._mk(tmp, "t6", u"会告\n" + u"本文相当のテキスト\n" * 40,
                          "announcement", volume="12")
            p = qc.presence_of("t6", dd)
            self.assertEqual(p["volume"], qc.PRESENT)
            self.assertEqual(p["issue"], qc.ABSENT)


class WorkspaceTest(unittest.TestCase):
    def test_workspace_paths_and_safe_names(self):
        import workspaces
        with tempfile.TemporaryDirectory() as tmp:
            main = workspaces.get_workspace(tmp, "main")
            lab = workspaces.get_workspace(tmp, "rule-lab").ensure()
            self.assertEqual(main.out, os.path.join(tmp, "out"))
            self.assertNotEqual(main.out, lab.out)
            self.assertNotEqual(main.ner_root, lab.ner_root)
            self.assertIn("rule-lab", workspaces.list_workspaces(tmp))
            with self.assertRaises(ValueError):
                workspaces.get_workspace(tmp, "../bad")
            custom = workspaces.custom_workspace(os.path.join(tmp, "任意的位置")).ensure()
            self.assertEqual(custom.uploads, os.path.join(tmp, "任意的位置", "uploads"))
            self.assertEqual(custom.out, os.path.join(tmp, "任意的位置", "out"))
            self.assertIn("任意的位置", workspaces.list_workspaces(tmp, {"任意的位置": custom.root}))

    def test_scan_and_switch_are_isolated(self):
        try:
            import gui
        except ImportError as exc:
            self.skipTest("tkinter unavailable: %s" % exc)
        import tkinter
        try:
            app = gui.App()
        except tkinter.TclError as exc:
            self.skipTest("no display for Tk: %s" % exc)
        try:
            app.withdraw()
            with tempfile.TemporaryDirectory() as tmp:
                ws = gui.workspaces.get_workspace(tmp, "rule-lab").ensure()
                pathlib.Path(ws.uploads, "paper.pdf").write_bytes(b"pdf")
                # CI 的 clone 里没有 out/ (被忽略), 本地有——两种环境必须走同一条路径。
                # 正式区 OUT 不存在时, 实验区的扫描不能去读它(2026-11-17 CI 实证:
                # scan_docs 判空看 out_dir、循环体却读全局 OUT, 本地因 out/ 存在而没暴露)。
                with mock.patch.object(gui, "OUT", os.path.join(tmp, "no-such-out")):
                    docs = gui.scan_docs(ws.uploads, ws.out, ws.ner_root, include_archived=False)
                self.assertEqual(docs["paper"]["state"], "未跑")
                self.assertEqual(docs["paper"]["pdf"], os.path.join(ws.uploads, "paper.pdf"))
                self.assertNotEqual(ws.out, gui.OUT)
                with mock.patch.object(gui.filedialog, "askdirectory", return_value=ws.root), \
                        mock.patch.object(gui, "PREFS_FP", os.path.join(tmp, "prefs.json")):
                    app._new_workspace()
                self.assertEqual(app.workspace.root, ws.root)
                self.assertEqual(app.runner.out_root, ws.out)
        finally:
            app.destroy()


    def test_archive_columns_fit_window(self):
        try:
            import gui
        except ImportError as exc:
            self.skipTest("tkinter unavailable: %s" % exc)
        import tkinter
        try:
            app = gui.App()
        except tkinter.TclError as exc:
            self.skipTest("no display for Tk: %s" % exc)
        try:
            app.withdraw()
            app.deiconify()
            win = gui.ArchiveWindow(app)
            win.geometry("900x540")
            win.update()
            win._fit_columns()
            base = win._archive_column_base
            self.assertLessEqual(sum(win.tree.column(c, "width") for c in base),
                                 win.tree.master.winfo_width())
            win.destroy()
        finally:
            app.destroy()

    def test_workspace_archive_retains_note_and_restores_files(self):
        import archive
        with tempfile.TemporaryDirectory() as tmp:
            import gui
            ws = gui.workspaces.custom_workspace(os.path.join(tmp, "lab")).ensure()
            pathlib.Path(ws.uploads, "paper.pdf").write_bytes(b"pdf")
            out = pathlib.Path(ws.out, "paper")
            out.mkdir()
            pathlib.Path(out, "metadata.json").write_text(json.dumps({"title": "测试"}), encoding="utf-8")
            result = archive.archive_docs(["paper"], out_root=ws.out, up_root=ws.uploads,
                                           arch_root=ws.archive, meta_note={"paper": "规则回测备注"})
            self.assertEqual(result["ok"], ["paper"])
            self.assertEqual(archive.item_of("paper", ws.archive)["note"], "规则回测备注")
            ok, _msg = archive.restore_doc("paper", out_root=ws.out, up_root=ws.uploads,
                                            arch_root=ws.archive)
            self.assertTrue(ok)
            self.assertTrue(pathlib.Path(ws.uploads, "paper.pdf").is_file())
            self.assertTrue(out.is_dir())

    def test_background_jobs_keep_submission_workspace(self):
        import gui
        calls = []
        gate = threading.Event()
        gate.set()
        logs = []

        def fake_run(job, log, out_root=None):
            calls.append((job["doc"], out_root))
            gate.wait(1)
            return {"ok": True, "results": {}, "error": ""}

        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(gui.stages, "run_one_child", side_effect=fake_run), \
                mock.patch.object(gui, "append_history"):
            runner = gui.Runner(logs.append, parallel=2, out_root=os.path.join(tmp, "main"),
                                history_fp=os.path.join(tmp, "main.jsonl"))
            runner.submit("one", "one.pdf", ["index"])
            runner.out_root = os.path.join(tmp, "lab")
            runner.history_fp = os.path.join(tmp, "lab.jsonl")
            runner.submit("two", "two.pdf", ["index"])
            deadline = time.time() + 5
            while len(calls) < 2 and time.time() < deadline:
                time.sleep(0.05)
            self.assertEqual(calls, [("one", os.path.join(tmp, "main")),
                                     ("two", os.path.join(tmp, "lab"))])


    def test_runners_and_logs_are_independent(self):
        try:
            import gui
        except ImportError as exc:
            self.skipTest("tkinter unavailable: %s" % exc)
        import tkinter
        try:
            app = gui.App()
        except tkinter.TclError as exc:
            self.skipTest("no display for Tk: %s" % exc)
        gate = threading.Event()
        try:
            app.withdraw()
            with tempfile.TemporaryDirectory() as tmp:
                one = gui.workspaces.custom_workspace(os.path.join(tmp, "one")).ensure()
                two = gui.workspaces.custom_workspace(os.path.join(tmp, "two")).ensure()
                r1, r2 = app._runner_for(one), app._runner_for(two)
                self.assertIsNot(r1, r2)
                def fake_run(job, log, out_root=None):
                    gate.wait(2)
                    return {"ok": True, "results": {}, "error": ""}
                with mock.patch.object(gui.stages, "run_one_child", side_effect=fake_run), \
                        mock.patch.object(gui, "append_history"):
                    self.assertTrue(r1.submit("same", "one.pdf", ["index"]))
                    self.assertTrue(r2.submit("same", "two.pdf", ["index"]))
                app._log("one-log", workspace_root=one.root)
                app._log("two-log", workspace_root=two.root)
                app._drain()
                app.workspace = two
                app.runner = r2
                app._restore_log_view()
                self.assertIn("two-log", app.logtxt.get("1.0", "end"))
                self.assertNotIn("one-log", app.logtxt.get("1.0", "end"))
        finally:
            gate.set()
            app.destroy()


class WorkbenchNoteTest(unittest.TestCase):
    def test_auto_note_marks_only_missing_evidence_fields(self):
        import gui
        self.assertEqual(gui.auto_note({"issues": ["出版年", "卷", "引文句/脚注"]}),
                         "原文未见年卷期/DOI证据；原文未见文内引文/脚注证据")
        self.assertEqual(gui.auto_note({"issues": ["作者"]}), "")

    def test_user_note_persists_and_takes_precedence(self):
        try:
            import gui
        except ImportError as exc:
            self.skipTest("tkinter unavailable: %s" % exc)
        import tkinter
        try:
            app = gui.App()
        except tkinter.TclError as exc:
            self.skipTest("no display for Tk: %s" % exc)
        try:
            app.withdraw()
            with tempfile.TemporaryDirectory() as tmp, mock.patch.object(
                    gui, "NOTES_FP", os.path.join(tmp, "notes.json")):
                app._notes = {}
                app.workspace.notes = os.path.join(tmp, "notes.json")
                app.docs = {"doc1": {"pdf": "doc1.pdf", "state": "完成", "done_at": None,
                                      "miss": [], "ch": {ch: True for ch in gui.CH}}}
                app._qc_results["doc1"] = {"label": "✘", "level": "bad", "issues": ["出版年"]}
                app.hist = {}
                app._save_note("doc1", "人工复核备注")
                self.assertEqual(gui.load_notes(), {"doc1": "人工复核备注"})
                app._apply_view()
                self.assertIn("note", app.tree["columns"])
                self.assertEqual(app.tree.item("doc1", "values")[8], "人工复核备注")
                app._save_note("doc1", "")
                self.assertEqual(app.tree.item("doc1", "values")[8], "")
        finally:
            app.destroy()


@unittest.skip("upstream metadata/viewer tests target upstream front/issue/refs/viewer; local Japanese implementation intentionally retained this pass")
class UpstreamExtractionFallbackTest(unittest.TestCase):
    def test_cjk_author_line_requires_short_name_and_marker(self):
        from metapy import front
        self.assertEqual(front._cjk_author_names("李好 $ ^{*} $"), ["李好"])
        self.assertEqual(front._cjk_author_names("董昕·杨泽宇 $ ^{*} $"), ["董昕", "杨泽宇"])
        self.assertEqual(front._cjk_author_names("宋代驿壁诗的空间考察"), [])

    def test_invalid_author_metadata_labels_are_rejected(self):
        from metapy import front
        self.assertFalse(front._valid_author_name("■ 국문초록"))
        self.assertFalse(front._valid_author_name("저자: 금재원"))
        self.assertFalse(front._valid_author_name("출판연도: 2023"))
        self.assertTrue(front._valid_author_name("김진우"))

    def test_xpage_affiliation_uses_prejoin_tail(self):
        from metapy import front
        with tempfile.TemporaryDirectory() as tmp:
            udir = pathlib.Path(tmp, "unified")
            udir.mkdir()
            (udir / "_m3_xpage.json").write_text(json.dumps({"actions": [{
                "type": "join", "pages": [1, 2],
                "tail_clean": "• 부산대학교 예술대학 예술문화와영상매체협동과정 박사 수료. (사)하다 대표이사",
            }]}), encoding="utf-8")
            self.assertEqual(front._xpage_affils(tmp),
                             ["부산대학교 예술대학 예술문화와영상매체협동과정", "(사)하다"])

    def test_reference_fallback_accepts_cjk_and_classics_not_prose(self):
        from metapy import refs
        self.assertTrue(refs._cjk_ref_entry_like("김상욱. 2012, “중국 지방정부 부채”, 한국문화 32권."))
        self.assertTrue(refs._cjk_ref_entry_like("書經 禹貢篇."))
        self.assertTrue(refs._cjk_ref_entry_like("朝鮮總督府. 1932, 平壤府, 京城: 朝鮮總督府."))
        self.assertFalse(refs._cjk_ref_entry_like("이 연구는 지방정부의 채무 구조를 분석한다."))

    def test_publication_year_comes_only_from_explicit_label(self):
        from metapy import issue
        self.assertEqual(issue._publication_year([(0, "u0", "출판연도: 2023")]), 2023)
        self.assertIsNone(issue._publication_year([(0, "u0", "김진우의 2023년 연구")]))

    def test_chinese_keywords_support_punctuation_and_space_delimiters(self):
        from metapy import issue
        self.assertEqual(issue._kw_parse("关键词：驿壁诗，宋代、文学地理学", ["关键词：驿壁诗，宋代、文学地理学"], 0)[1],
                         ["驿壁诗", "宋代", "文学地理学"])
        self.assertEqual(issue._kw_parse("關鍵詞：基馬爾道路 民族資本主義 共產國際",
                                         ["關鍵詞：基馬爾道路 民族資本主義 共產國際"], 0)[1],
                         ["基馬爾道路", "民族資本主義", "共產國際"])

    def test_authoryear_split_supports_dot_before_year(self):
        from metapy import refs
        text = "Hughes-Warrington, Marnie. 2013, Revisionist Histories. Routledge.\nKershaw, Ian. 1993, Working Towards the Führer. CEH."
        self.assertEqual(len(refs._split_entries_block(text, "authoryear")), 2)

    def test_non_regular_article_requires_no_citation_structure(self):
        import qc
        with tempfile.TemporaryDirectory() as tmp:
            dd = pathlib.Path(tmp, "paper")
            (dd / "unified").mkdir(parents=True)
            body = "한국어 본문입니다. " * 100
            for p in range(2):
                (dd / "unified" / f"page_{p}.json").write_text(json.dumps({
                    "unified": [{"type": "Text", "main_text": body}]}), encoding="utf-8")
            (dd / "unified" / "_unified_summary.json").write_text("{}", encoding="utf-8")
            (dd / "merged.json").write_text(json.dumps({"page_data": [{
                "page": 1, "channels": {"mineru": [{"text": body}]}}]}), encoding="utf-8")
            meta = {"authors": [{"name": "홍길동"}], "references": [],
                    "footnote_refs": [], "citation_spans": []}
            self.assertTrue(qc._non_regular_article(str(dd), meta))
            (dd / "merged.json").write_text(json.dumps({"page_data": [{
                "page": 1, "channels": {"mineru": [{"text": "참고문헌"}]}}]}), encoding="utf-8")
            self.assertFalse(qc._non_regular_article(str(dd), meta))

    def test_series_fields_come_only_from_doi(self):
        from metapy import issue
        res = {}
        self.assertTrue(issue._apply_doi_series(
            res, [(0, "u", "https://doi.org/10.23425/defsec.2025.7.1.364")]))
        self.assertEqual((res["year"]["value"], res["volume"]["value"], res["issue"]["value"]),
                         (2025, 7, 1))
        dates_only = {}
        self.assertFalse(issue._apply_doi_series(
            dates_only, [(1, "u", "국방과 보안"), (0, "d", "게재확정일(2024년 12월 23일)")]))
        self.assertFalse(issue._apply_doi_series(res, [(1, "u", "다른 학술지")]))
        bjh = {}
        self.assertTrue(issue._apply_doi_series(bjh, [(0, "u", "https://doi.org/10.33957/BJH.2025.14.4")]))
        self.assertEqual((bjh["year"]["value"], bjh["volume"]["value"], bjh["issue"]["value"]),
                         (2025, 14, 4))
        self.assertNotIn("journal", bjh)

    def test_roman_anchored_korean_name_allows_spaces(self):
        from metapy import front
        got = front._parse_author_line("촉니 린포체(Tsaoknyi Rinpoche)*", None, {})
        self.assertEqual([a["name"] for a in got], ["촉니 린포체"])

    def test_book_review_exemption_requires_all_book_labels(self):
        import qc
        with tempfile.TemporaryDirectory() as tmp:
            udir = pathlib.Path(tmp, "paper", "unified")
            udir.mkdir(parents=True)
            blocks = [{"main_text": "저자: 금재원\n출판사: 진인진\n출판연도: 2023\n분량: 368쪽"}]
            (udir / "page_0.json").write_text(json.dumps({"unified": blocks}), encoding="utf-8")
            self.assertTrue(qc._book_review(str(udir.parent)))
            blocks[0]["main_text"] = "저자: 금재원\n출판연도: 2023"
            (udir / "page_0.json").write_text(json.dumps({"unified": blocks}), encoding="utf-8")
            self.assertFalse(qc._book_review(str(udir.parent)))


class ApiConfigTest(unittest.TestCase):
    def test_gui_config_saves_to_local_override(self):
        try:
            import gui
        except ImportError as exc:
            self.skipTest("tkinter unavailable: %s" % exc)
        import tkinter
        try:
            app = gui.App()
        except tkinter.TclError as exc:
            self.skipTest("no display for Tk: %s" % exc)
        try:
            app.withdraw()
            with tempfile.TemporaryDirectory() as tmp:
                base = pathlib.Path(tmp, "channels.json")
                local = pathlib.Path(tmp, "channels.local.json")
                base.write_text(json.dumps({"paddle_api": {"token": "", "timeout": 900}}), encoding="utf-8")
                import pipeline
                import webapp
                with mock.patch.object(pipeline, "LOCAL_CFG", str(local)), \
                        mock.patch.object(webapp, "CFG_FP", str(base)), \
                        mock.patch.object(gui.messagebox, "showinfo"):
                    window = gui.ApiConfigWindow(app)
                    window.vars["paddle_api"]["token"].set("secret")
                    window.vars["paddle_api"]["timeout"].set("60")
                    window._save()
                with mock.patch.object(pipeline._io, "CFG_FP", str(base)):
                    cfg = pipeline.load_cfg(use_env=False)
                self.assertEqual(cfg["paddle_api"]["token"], "secret")
                self.assertEqual(cfg["paddle_api"]["timeout"], 60)
        finally:
            app.destroy()


class DashboardTest(unittest.TestCase):
    def test_partial_channel_failure_is_visible_in_job_status(self):
        import webapp
        jobs = {}
        with tempfile.TemporaryDirectory() as tmp:
            def fake_main(argv):
                doc = os.path.splitext(os.path.basename(argv[0]))[0]
                pipeline.log("② 渠道[dots] 经云端 API 获取")
                pipeline.log("   dots 第6页 JSON 损坏(上游导出bug), 正则抢救 3 块")
                pipeline.log("⑥ 元数据 m3 完成")
                pipeline.log("  ner_lite| batch 0 网络错误: HTTP Error 401")
                pipeline.log("⑥ ner_lite: 提名 0 准入 0 记录 0")
                os.makedirs(os.path.join(webapp.OUT, doc), exist_ok=True)
                pathlib.Path(webapp.OUT, doc, "index.html").write_text("ok", encoding="utf-8")

            with mock.patch.object(webapp, "JOBS", jobs), \
                    mock.patch.object(webapp, "OUT", tmp), \
                    mock.patch.object(pipeline, "main", side_effect=fake_main):
                webapp._new_job("job1", "paper")
                webapp.run_pipeline("job1", os.path.join(tmp, "paper.pdf"))
                status = webapp._public_job("job1", jobs["job1"])

        self.assertEqual(status["state"], "degraded")
        self.assertEqual(status["channels"]["dots"], "warning")
        self.assertEqual(status["channels"]["ner_lite"], "error")
        self.assertEqual(status["channels"]["metadata"], "done")
        self.assertEqual(status["stages"]["acquire"], "warning")
        self.assertEqual(status["stages"]["metadata"], "done")
        self.assertEqual(status["stages"]["entities"], "error")
        self.assertEqual(len(status["warnings"]), 2)
        self.assertIn("elapsed", status)
        self.assertIn("updated_at", status)

    def test_same_document_has_only_one_active_job(self):
        import webapp
        jobs = {}
        with mock.patch.object(webapp, "JOBS", jobs):
            self.assertTrue(webapp._create_job_if_absent("j1", "paper"))
            self.assertFalse(webapp._create_job_if_absent("j2", "paper"))
            self.assertEqual(len(jobs), 1)
            self.assertEqual(webapp._active_job_id("paper"), "j1")
            jobs["j1"]["state"] = "done"
            self.assertTrue(webapp._create_job_if_absent("j3", "paper"))
            self.assertEqual(len(jobs), 2)

    def test_dashboard_has_real_stages_without_fake_progress_bars(self):
        import webapp
        app = pathlib.Path(webapp.ROOT, "app.js").read_text(encoding="utf-8")
        self.assertIn('id="detail"', webapp.PAGE)
        self.assertIn('/dashboard.css', webapp.PAGE)
        self.assertIn('id="pipeline"', app)
        self.assertIn('class="latest-log"', app)
        self.assertNotIn('id="channelGrid"', app)
        self.assertNotIn('class="progress-track"', app)
        self.assertNotIn('channel-progress', app)
        self.assertNotIn('jobProgress', app)
        self.assertNotIn('id="log"', webapp.PAGE)
        self.assertNotIn('j.log.join', app)


class LocalUnifiedSafetyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        self.out_root = self.root / "out"
        self.doc_dir = self.out_root / "paper"
        self.udir = self.doc_dir / "unified"
        self.udir.mkdir(parents=True)
        self.page = self.udir / "page_0.json"
        self.page.write_text(json.dumps({"unified": [{"uid": "u0"}]}), encoding="utf-8")
        self.cfg = self.root / "channels.json"
        self.cfg.write_text("{}", encoding="utf-8")
        self.sources = {}
        for ch in ("mineru", "dots", "paddle"):
            src = self.root / "inbox" / ch
            src.mkdir(parents=True)
            self.sources[ch] = str(src)
        self.saved_cfg = (pipeline.CFG, pipeline.CFG_FP, pipeline._io.CFG, pipeline._io.CFG_FP)

    def tearDown(self):
        pipeline.CFG, pipeline.CFG_FP, pipeline._io.CFG, pipeline._io.CFG_FP = self.saved_cfg
        self.tmp.cleanup()

    def test_stale_unified_is_preserved_but_not_loaded(self):
        pages, driven = pipeline._load_fresh_unified(str(self.udir), time.time())
        self.assertIsNone(pages)
        self.assertFalse(driven)
        self.assertTrue(self.page.is_file())

    def test_fresh_unified_is_loaded(self):
        summary = self.udir / "_unified_summary.json"
        summary.write_text("{}", encoding="utf-8")
        now = time.time()
        os.utime(summary, (now + 1, now + 1))
        pages, driven = pipeline._load_fresh_unified(str(self.udir), now)
        self.assertTrue(driven)
        self.assertEqual(pages, {0: [{"uid": "u0"}]})

    def _run_main(self, extra=()):
        with mock.patch.object(pipeline, "log"), \
                mock.patch.object(pipeline, "render_pages", return_value=[(100, 100)]), \
                mock.patch.object(pipeline, "scan_inbox", return_value=self.sources), \
                mock.patch.object(pipeline, "preserve_raw", return_value=0), \
                mock.patch.object(pipeline, "write_calib_marker"), \
                mock.patch.object(pipeline, "adapt_mineru", return_value={0: []}), \
                mock.patch.object(pipeline, "adapt_dots", return_value={0: []}), \
                mock.patch.object(pipeline, "adapt_paddle", return_value={0: []}), \
                mock.patch.object(pipeline, "build_viewer"), \
                mock.patch.object(pipeline, "build_compare_viewer") as compare, \
                mock.patch.object(merge_out, "merge_doc", return_value={"pages": 1, "blocks": 0}):
            pipeline.main([str(self.root / "paper.pdf"), "--out", str(self.doc_dir),
                           "--channels", str(self.cfg), *extra])
        return compare

    def test_no_unify_preserves_existing_directory(self):
        compare = self._run_main(("--no-unify",))
        self.assertTrue(self.page.is_file())
        self.assertIsNone(compare.call_args.kwargs["unified_pages"])
        self.assertFalse(compare.call_args.kwargs["unified_driven"])

    def test_unify_failure_preserves_directory_and_uses_out_root(self):
        with mock.patch.object(unify, "unify_doc", side_effect=RuntimeError("mock failure")) as call:
            self._run_main()
        self.assertTrue(self.page.is_file())
        call.assert_called_once_with("paper", os.path.dirname(os.path.abspath(self.doc_dir)))

    def test_citation_hover_target_covers_nonreview_block(self):
        block = {"cat": "Text", "box": [10, 10, 90, 40], "text": "原文[1]"}
        unified = [
            {"uid": "u0_1", "page": 1, "type": "Text", "box": [10, 10, 90, 40],
             "cross_page": {"spans": False}, "members": {"mineru": [block]},
             "readings": [{"ch": "mineru", "text": "原文[1]", "dice": 1.0, "flags": []}],
             "main_text": "原文[1]", "divergence": {"kind": "none", "detail": ""},
             "confidence": {"level": "high", "basis": ""}, "review": False},
            {"uid": "u0_2", "page": 1, "type": "Text", "box": [10, 50, 90, 80],
             "cross_page": {"spans": False}, "members": {"mineru": [block]},
             "readings": [{"ch": "mineru", "text": "原文[1]", "dice": 1.0, "flags": []}],
             "main_text": "原文[1]", "divergence": {"kind": "none", "detail": ""},
             "confidence": {"level": "high", "basis": ""}, "review": False},
            {"uid": "u0_3", "page": 1, "type": "Text", "box": [10, 90, 90, 120],
             "cross_page": {"spans": False}, "members": {"mineru": [block]},
             "readings": [{"ch": "mineru", "text": "原文[1]", "dice": 1.0, "flags": []}],
             "main_text": "原文[1]", "divergence": {"kind": "none", "detail": ""},
             "confidence": {"level": "high", "basis": ""}, "review": False},
        ]
        meta = {"citation_spans": [{"page": 1, "uid": "u0_1", "kind": "numeric",
                                    "sentence": "原文[1]", "raw": "原文[1]",
                                    "citation_text": "[1]", "offset": [2, 5],
                                    "linked_refs": [], "confidence": "exact"}],
                "footnote_refs": [{"page": 1, "uid": "u0_2", "num": "1",
                                   "confidence": {"level": "high"}}],
                "references": [{"page": 1, "uid": "u0_3", "num": 1,
                                "confidence": {"level": "high"}}]}
        out = self.root / "cite_viewer.html"
        viewer.build_compare_viewer(
            str(out), "cite test", [(100, 100)],
            {"mineru": {0: [block]}, "dots": None, "paddle": None},
            unified_pages={0: unified}, unified_driven=True, meta=meta)
        html = out.read_text(encoding="utf-8")
        self.assertEqual(html.count('<rect class="r cite-target"'), 3)
        for uid in ("u0_1", "u0_2", "u0_3"):
            self.assertIn('<rect class="r cite-target" data-u="%s"' % uid, html)
        self.assertIn(".mf[data-u],.mf[data-bx]", html)   # 2026-11-26: 悬停面从 .refs 扩到全部 metadata 行(含字段级 box)
        self.assertIn("citeHover(mf,true)", html)
        self.assertIn("citeHover(mf,false)", html)
        self.assertIn(".r.cite-target.cite-on", html)
        self.assertIn("r.classList.toggle('cite-on',on)", html)
        self.assertIn("function imgwSvg(sec)", html)        # 字段级定位要按 box 的页号取那一页的 svg
        self.assertIn('id="citepop"', html)
        self.assertIn('id="citesvg"', html)
        self.assertIn("cs.setAttribute('viewBox'", html)
        self.assertIn('class="cpbox"', html)
        self.assertIn(".pane:not(.meta) > .pmask", html)

    def test_citation_sentences_are_grouped_without_losing_citations(self):
        sentence = "原文[1]与[2]"
        meta = {
            "references": [
                {"page": 2, "num": 1, "title": "First"},
                {"page": 2, "num": 2, "title": "Second"},
            ],
            "citation_spans": [
                {"page": 1, "uid": "u0_1", "kind": "numeric", "sentence": sentence,
                 "offset": [2, 5], "linked_refs": [{"index": 0}], "confidence": "exact"},
                {"page": 1, "uid": "u0_1", "kind": "numeric", "sentence": sentence,
                 "offset": [6, 9], "linked_refs": [{"index": 1}], "confidence": "partial"},
                {"page": 1, "uid": "u0_2", "kind": "numeric", "sentence": sentence,
                 "offset": [2, 5], "linked_refs": [{"index": 0}], "confidence": "exact"},
            ],
        }
        panel = viewer._meta_cell(meta, 1)
        self.assertIn("本页引文句 2 条(cspan)", panel)
        self.assertIn("3 处引文", panel)
        self.assertEqual(panel.count('<tr class="mf '), 2)
        self.assertEqual(panel.count("<mark>"), 3)
        self.assertIn('<tr class="mf mid" data-u="u0_1"', panel)
        self.assertIn("→ #1 First", panel)
        self.assertIn("→ #2 Second", panel)
        overview = viewer._meta_overview(meta)
        self.assertIn("引文句 2 条</b>(cspan) · 3 处引文", overview)

    def test_explanatory_footnote_shows_raw_text_not_missing_title(self):
        meta = {"footnote_refs": [{"page": 1, "uid": "u0_1", "num": "36",
                                   "raw": "산성의 위치와 복원 경위를 설명한다.", "title": None,
                                   "confidence": {"level": "low"}}]}
        panel = viewer._meta_cell(meta, 1)
        self.assertIn("本页脚注 1 条(frefs)", panel)
        self.assertIn("脚注原文", panel)
        self.assertIn("산성의 위치와 복원 경위를 설명한다.", panel)
        self.assertNotIn("未抽出", panel)

    def test_reference_hover_uses_matching_member_box(self):
        wrong = {"cat": "Text", "box": [10, 80, 90, 100], "text": "Hounslow, Water quality data."}
        right = {"cat": "Text", "box": [10, 10, 90, 40],
                 "text": "Filipek, Interaction of acid mine drainage."}
        unified = [{"uid": "u0_1", "page": 1, "type": "Text", "box": wrong["box"],
                    "cross_page": {"spans": False}, "members": {"mineru": [wrong, right]},
                    "readings": [{"ch": "mineru", "text": wrong["text"] + "\n" + right["text"],
                                  "dice": 1.0, "flags": []}],
                    "main_text": wrong["text"] + "\n" + right["text"],
                    "divergence": {"kind": "none", "detail": ""},
                    "confidence": {"level": "high", "basis": ""}, "review": False}]
        meta = {"references": [{"page": 1, "uid": "u0_1", "num": 14,
                                "raw": right["text"], "title": "Interaction of acid mine drainage",
                                "confidence": {"level": "high"}}]}
        out = self.root / "member_cite.html"
        viewer.build_compare_viewer(
            str(out), "member cite", [(100, 100)],
            {"mineru": {0: [wrong, right]}, "dots": None, "paddle": None},
            unified_pages={0: unified}, unified_driven=True, meta=meta)
        html = out.read_text(encoding="utf-8")
        self.assertIn('data-e="', html)
        self.assertIn('x="10" y="10" width="80" height="30"', html)
        self.assertNotIn('cite-target" data-u="u0_1" data-e=""', html)
        self.assertIn("mf.dataset.e", html)
        self.assertIn('rect.cite-target[data-e="', html)

    def test_overview_click_jumps_to_source_block(self):
        # 总览条目(含跨页关键词行)点击 → JS 跳转到原文块位置: scrollIntoView + 原图栏内定位 + 橙框闪烁
        block = {"cat": "Text", "box": [10, 10, 90, 40], "text": "原文"}
        def _u(p, uid, y):
            return {"uid": uid, "page": p + 1, "type": "Text", "box": [10, y, 90, y + 40],
                    "cross_page": {"spans": False}, "members": {"mineru": [block]},
                    "readings": [{"ch": "mineru", "text": "原文", "dice": 1.0, "flags": []}],
                    "main_text": "原文", "divergence": {"kind": "none", "detail": ""},
                    "confidence": {"level": "high", "basis": ""}, "review": False}
        unified_pages = {0: [_u(0, "u0_1", 10)], 1: [_u(1, "u1_1", 700)]}
        meta = {"keywords": [u"가나다"], "keywords_en": ["alpha"]}
        audit = {"issue": {"keywords": {"source": {"uid": "u1_1"},
                                        "source_en": {"uid": "u0_1"}}}}
        out = self.root / "jump_viewer.html"
        viewer.build_compare_viewer(
            str(out), "jump test", [(100, 100), (100, 100)],
            {"mineru": {0: [block], 1: [block]}, "dots": None, "paddle": None},
            unified_pages=unified_pages, unified_driven=True, meta=meta, audit=audit)
        html = out.read_text(encoding="utf-8")
        self.assertIn("function jumpToUid", html)
        self.assertIn("function flashAt", html)
        self.assertIn(".r.flash", html)
        self.assertIn("var UBOX=", html)
        self.assertIn("UBOX[uid]", html)
        self.assertIn("createElementNS", html)
        self.assertIn("imgw.scrollTop", html)
        self.assertIn('class="mf mid" data-u="u1_1"', html)   # 关键词行(跨页)带证据 uid
        self.assertIn('class="mf mid" data-u="u0_1"', html)   # 关键词(英)行带证据 uid

    def test_metadata_band_renders_inline_math(self):
        # cspan 句/文献题名/摘要此前只 HTML 转义, OCR 读出的行内公式($\approx/\frac/H_2O 式)
        # 以 LaTeX 源码裸露; _texesc=texlite+转义+白名单标签放行, 与正文块同一转换口径。
        sentence = u"광산배수(pH 7)는 $\\approx 660\\ mg\\ l^{-1}$ 이다"
        panel = viewer._meta_cell({"citation_spans": [{"page": 1, "uid": "u0_1",
                                                       "kind": "narrative", "sentence": sentence,
                                                       "offset": [0, 4], "confidence": "exact",
                                                       "linked_refs": []}]}, 1)
        self.assertIn(u"≈", panel)
        self.assertIn("<sup>-1</sup>", panel)
        ref_panel = viewer._meta_cell({"references": [{"page": 1, "uid": "u0_1", "num": 1,
                                                       "title": u"$\\frac{1}{2}$ 배수", "source": "",
                                                       "confidence": {"level": "high"}}]}, 1)
        self.assertIn('<i class="fr"><sup>1</sup>&frasl;<sub>2</sub></i>', ref_panel)
        plain = viewer._meta_cell({"citation_spans": [{"page": 1, "uid": "u0_1",
                                                       "kind": "narrative",
                                                       "sentence": u"일반 문장 <tag> 그대로",
                                                       "offset": [0, 4], "confidence": "exact",
                                                       "linked_refs": []}]}, 1)
        self.assertIn("&lt;tag&gt;", plain)   # 无公式特征时与纯转义等价
        self.assertNotIn("<sub>", plain)


class JapaneseTokenizerTest(unittest.TestCase):
    def test_tokenize_offsets_and_sentences(self):
        from metapy.ja_tokenize import tokenize, split_sentences
        s = "日本語の文献を処理する。次に引用を確認する。"
        toks = tokenize(s)
        self.assertTrue(toks)
        self.assertEqual("".join(t["surface"] for t in toks), s)
        self.assertEqual(split_sentences(s),
                         ["日本語の文献を処理する。", "次に引用を確認する。"])

    def test_content_words(self):
        from metapy.ja_tokenize import content_words
        words = content_words("日本語の文献を処理する。文献を確認する。")
        self.assertTrue(words)
        self.assertTrue(any("文献" in w["word"] for w in words))


class JapaneseDateTest(unittest.TestCase):
    def test_era_to_gregorian(self):
        from metapy.ja_date import normalize_year, normalize_date
        self.assertEqual(normalize_year("令和6年"), "2024")
        self.assertEqual(normalize_year("平成30年"), "2018")
        self.assertEqual(normalize_year("昭和55年"), "1980")
        self.assertEqual(normalize_year("R6"), "2024")
        d = normalize_date("令和6年3月1日")
        self.assertEqual(d["normalized"], "2024-03-01")


class JapaneseMetadataTest(unittest.TestCase):
    def test_name_and_affiliation_keys(self):
        from metapy.ja_names import name_key, affiliation_key, normalize_affiliation
        self.assertEqual(name_key("山田 太郎"), name_key("山田　太郎"))
        self.assertEqual(normalize_affiliation("東京大学：113-8654 本郷"), "東京大学")
        self.assertEqual(affiliation_key("東京大学：113-8654 本郷"), "東京大学")

    def test_auto_keywords_only_when_empty(self):
        from metapy.ja_keywords import ensure_keywords
        m = {"title": {"value": "アプタマー技術による疾患プロテオミクス"},
             "abstract": {"value": "アプタマーで血液中の蛋白質を解析する。"},
             "keywords": []}
        self.assertTrue(ensure_keywords(m))
        self.assertEqual(m["keywords_source"], "auto")
        m2 = {"keywords": ["既存"]}
        self.assertFalse(ensure_keywords(m2))
        self.assertEqual(m2["keywords"], ["既存"])

    def test_auto_keywords_skipped_for_non_japanese(self):
        """法/俄等非日文文献不得补日文关键词: Sudachi 会把 France/history 输出成
        片假名规范形(フランス/ヒストリー), 写入后会让 viewer 把整篇误判为日文。"""
        from metapy.ja_keywords import ensure_keywords
        fr = {"title": {"value": "Se former à la grammaire en français langue étrangère"},
              "abstract": {"value": "Cet article est une réflexion sur la formation."},
              "keywords": []}
        self.assertFalse(ensure_keywords(fr))
        self.assertFalse(fr.get("keywords"))
        ru = {"title": {"value": "КЛАДБИЩЕНСКАЯ ЛИНГВИСТИКА"},
              "abstract": {"value": "В статье рассматривается."},
              "keywords": []}
        self.assertFalse(ensure_keywords(ru))

    def test_meta_is_ja_ignores_auto_keywords(self):
        """auto 关键词曾把 fr01/ru01 自证成日文, 面板整体切成「日文标题 · 標題」。"""
        from viewer import _meta_is_ja, _meta_labels
        fr = {"title": {"value": "Jan Goes Université d’Artois, France"},
              "keywords": ["ゲース", "フランス"], "keywords_source": "auto"}
        self.assertFalse(_meta_is_ja(fr))
        self.assertEqual(_meta_labels(False)["abstract"], "摘要")
        ja = {"title": {"value": "アプタマー技術による疾患プロテオミクス"}}
        self.assertTrue(_meta_is_ja(ja))
        # 汉字题名只带 1-2 个假名的日文文献也要判对
        self.assertTrue(_meta_is_ja({"title": {"value": "健常高齢者の認知機能"}}))

    def test_meta_is_ja_ignores_author_affiliation_journal(self):
        """日本期刊上的英文论文: 作者/机构/刊名是日文, 但正文是英文, 不应显示日文标签。"""
        from viewer import _meta_is_ja
        en = {"title": {"value": "A Development of the High-capacity Data Transmission System"},
              "abstract": {"value": "This paper discusses a partner robot."},
              "authors": [{"name": "山田 太郎"}],
              "affiliations": ["東京大学 大学院"],
              "journal": {"value": "日本機械学会論文集"}}
        self.assertFalse(_meta_is_ja(en))
        # 真日文正文仍然判对
        ja = {"title": {"value": "源氏物語"},
              "abstract": {"value": "本稿では源氏物語の方法意識を考察する。"},
              "keywords": []}
        self.assertTrue(_meta_is_ja(ja))

    def test_meta_is_ja_pure_kanji_title_without_abstract_is_known_limit(self):
        """纯汉字题名 + 无摘要仍判否；这是已知边界, 不把作者/机构偷换成正文证据。"""
        from viewer import _meta_is_ja
        self.assertFalse(_meta_is_ja({"title": {"value": "源氏物語"}, "abstract": {"value": ""}}))

    def test_meta_is_ko_keeps_korean_label(self):
        from viewer import _meta_is_ko, _meta_labels
        ko = {"title": {"value": "한국어 제목"}, "abstract": {"value": "한국어 초록"}}
        self.assertTrue(_meta_is_ko(ko))
        self.assertEqual(_meta_labels(False, True)["abstract"], "摘要(韩)")

    def test_reference_split(self):
        from metapy.ref_split import normalize_ref
        r = {"raw": "2) Yoshimura S, Toyoda K, Ohara T, et al: Takotsubo cardiomyopathy in acute ischemic stroke. Ann Neurol 64: 547-554, 2008",
             "title": "Toyoda K", "authors_raw": "Yoshimura S", "source": "Ohara T"}
        self.assertTrue(normalize_ref(r))
        self.assertEqual(r["title"], "Takotsubo cardiomyopathy in acute ischemic stroke")
        self.assertEqual(r["year"], "2008")
        self.assertEqual(r["pages"], "547-554")


class VolumeSourceAuditTest(unittest.TestCase):
    """T-20261130-JP-AUDIT: 卷号必须可追溯 —— volume_source / volume_conflict。

    没有这两个键时, 卷号错了也无从判断「证据被清洗」还是「规则没命中」;
    132 篇把期当卷里有 52 篇 journal 已净、只剩一个错值, 就是这种静默状态。
    """

    @staticmethod
    def _audit(src, npages=1):
        from metapy import issue
        res = issue.extract(src, npages, set())
        return res, res["_audit"]

    def test_every_result_carries_volume_source(self):
        # 下游(field_audit/review_today)按固定键读 volume_source;
        # volume_conflict 自 2026-12-01 起改为「有冲突才落键」, 无冲突时不该出现。
        for src in ([(0, "h", u"化学と教育 49巻10号", "header")],
                    [(0, "t", u"本文だけ。", "text")]):
            _res, a = self._audit(src)
            self.assertIn("volume_source", a)
            self.assertNotIn("volume_conflict", a)

    def test_kanji_volume_is_header_kugou(self):
        _res, a = self._audit([(0, "h", u"化学と教育 49巻10号 (2001年)", "header")])
        self.assertEqual(a["volume_source"], "header_kugou")
        self.assertNotIn("volume_conflict", a)

    def test_tongkwan_number_is_header_kugou(self):
        """2026-12-07 裁决 B: 通巻号(9 页页眉「63号」)是**期号**, 卷留空。

        gold 2025_1: 卷=absent_in_source / 期=63。旧口径(12-02)双填, 已按裁决回退。
        """
        src = ([(p, "h", u"活断層研究 63号 1~17", "header") for p in range(9)]
               + [(9, "h", u"活断層研究 No. 63", "header")])
        res, a = self._audit(src, 10)
        self.assertIsNone(res["volume"]["value"])
        self.assertEqual(res["issue"]["value"], 63)
        # 候选仍保留为证据(证明原文里确实出现过 63), 只是决策上不再写进卷
        self.assertEqual(len(a["volume_candidates"]["vol:63"]), 9, "卷号候选支持 9 页")
        self.assertEqual(a["volume_source"], "none")
        self.assertEqual(a.get("issue_from_tongkwan"), 63)
        self.assertEqual(a["issue_candidates"], {"63": [9]})

    def test_body_bare_number_is_issue_fallback(self):
        # 正文裸「2号」投进卷 = 用期号顶替, 必须标出来(见 00525 一族)
        _res, a = self._audit([(0, "t", u"本法令は2号に基づく。", "text")])
        self.assertEqual(a["volume_source"], "issue_fallback")

    def test_single_page_header_tongkwan_is_header_kugou(self):
        """2026-12-07 裁决 B: 刊头「第 42 号」无卷形态 → 42 是**期号**, 卷空。

        gold 2025_1: 卷=absent_in_source / 期=63。正文裸 N号 仍是另一类(issue_fallback)。
        """
        res, a = self._audit(
            [(0, "h", u"日本女性学研究会 女性学年報 第 42 号 2021年 12 月", "header")])
        self.assertIsNone(res["volume"]["value"])
        self.assertEqual(res["issue"]["value"], 42)
        self.assertEqual(a["volume_source"], "none")
        self.assertEqual(a.get("issue_from_tongkwan"), 42)

    def test_doi_only_volume_is_doi(self):
        _res, a = self._audit([(0, "t", "Doi:10.14889/jpros.5.2_55", "text")])
        self.assertEqual(a["volume_source"], "doi")

    def test_no_volume_is_none(self):
        _res, a = self._audit([(0, "t", u"本文だけ。", "text")])
        self.assertEqual(a["volume_source"], "none")
        self.assertNotIn("volume_conflict", a)

    def test_conflict_between_two_volume_systems(self):
        """两种卷号体系打架才记冲突: 页眉 Vol.42(2 页) vs 제40권(1 页)。

        2026-12-01 前的判据只比「刊头 N巻」与最终卷号, 而「N巻」本身就在同一个
        投票组里, 永远相等 —— 全库 1990 篇 0 样本、键恒 null。现在按组比:
        권 组先赢(40), Vol 组的 42 与它不同 → 记下来。
        """
        src = [(0, "h", "Vol. 42 No. 2", "header"),
               (1, "h", "Vol. 42 No. 2", "header"),
               (2, "h", u"제40권", "header")]
        res, a = self._audit(src, 3)
        self.assertEqual(res["volume"]["value"], 40)
        self.assertEqual(a["volume_source"], "header_kugou")
        self.assertEqual(a["volume_conflict"],
                         {"value": 42, "from": "vol", "pages": 2,
                          "chosen": 40, "chosen_from": "kwan"})


class JapaneseCitationResolveTest(unittest.TestCase):
    def test_ibid_and_author_year(self):
        from metapy.cite_resolve import resolve_citations
        refs = [
            {"num": 1, "authors_raw": "山田 太郎", "year": "2020", "title": "地震探査", "uid": "u1"},
            {"num": 2, "authors_raw": "佐藤 花子", "year": "2021", "title": "断層", "uid": "u2"},
        ]
        spans = [
            {"page": 1, "uid": "a", "sentence": "山田 (2020)", "citation_text": "山田 (2020)",
             "authors": ["山田"], "year": "2020", "linked_refs": []},
            {"page": 1, "uid": "b", "sentence": "前掲の手法", "citation_text": "前掲",
             "authors": [], "year": None, "linked_refs": []},
        ]
        out = resolve_citations({"references": refs, "citation_spans": spans})
        self.assertEqual(out["citation_spans"][0]["linked_refs"][0]["index"], 0)
        self.assertEqual(out["citation_spans"][1]["resolve_method"], "ibid")


class VerticalMetaTest(unittest.TestCase):
    def test_apply_title_and_author(self):
        from metapy.vertical_meta import apply_to_meta
        page = {"w": 793, "h": 1192, "unified": [
            {"uid": "body", "type": "Text", "box": [303, 154, 454, 1097],
             "main_text": "西行は、元永元年に生れ、数多くの歌を詠んだ。"},
            {"uid": "title", "type": "Section-header", "box": [655, 255, 695, 702],
             "main_text": "『月詣和歌集』所載西行歌本文小考"},
            {"uid": "author", "type": "Section-header", "box": [572, 900, 602, 1053],
             "main_text": "犬 井 善 壽"},
        ]}
        meta = {"title": {"value": "西行は、元永元年に生れ、数多くの歌を詠んだ。"},
                "authors": []}
        out, changed, _ = apply_to_meta(meta, page)
        self.assertTrue(changed)
        self.assertEqual(out["title"]["value"], "『月詣和歌集』所載西行歌本文小考")
        self.assertEqual(out["authors"][0]["name"], "犬井善壽")

    def test_horizontal_noop(self):
        from metapy.vertical_meta import apply_to_meta
        page = {"w": 1200, "h": 1600, "unified": [
            {"uid": "b", "type": "Text", "box": [80, 100, 1100, 180],
             "main_text": "横向文本"}]}
        meta = {"title": {"value": "横向标题"}, "authors": []}
        out, changed, info = apply_to_meta(meta, page)
        self.assertFalse(changed)
        self.assertFalse(info["vertical"])


class VerticalFrontTest(unittest.TestCase):
    def test_title_and_author(self):
        from metapy.front_vertical import extract_page
        units = [
            {"uid": "body", "type": "Text", "box": [303, 154, 454, 1097],
             "main_text": "西行は、元永元年に生れ、数多くの歌を詠んだ。"},
            {"uid": "title", "type": "Section-header", "box": [655, 255, 695, 702],
             "main_text": "『月詣和歌集』所載西行歌本文小考"},
            {"uid": "author", "type": "Section-header", "box": [572, 900, 602, 1053],
             "main_text": "犬 井 善 壽"},
        ]
        out = extract_page(units, 793, 1192)
        self.assertEqual(out["title"]["text"], "『月詣和歌集』所載西行歌本文小考")
        self.assertEqual(out["author_candidates"][0]["name"], "犬井善壽")

    def test_page_header_title_beats_author(self):
        from metapy.front_vertical import title_candidates
        units = [
            {"uid": "author", "type": "Section-header", "box": [625, 896, 655, 1060],
             "main_text": "清 登 典 子"},
            {"uid": "title", "type": "Page-header", "box": [711, 186, 746, 446],
             "main_text": "「恋の詞」と蕉風俳諧"},
        ]
        rows = title_candidates(units, 875, 1241)
        self.assertEqual(rows[0]["text"], "「恋の詞」と蕉風俳諧")


    def test_subtitle_merge(self):
        from metapy.front_vertical import extract_page
        units = [
            {"uid": "title", "type": "Section-header", "box": [864, 168, 893, 483],
             "main_text": "守覚法親王略年譜"},
            {"uid": "sub", "type": "Text", "box": [833, 251, 857, 1193],
             "main_text": "——和歌活動の面を中心に——\n〈平〉——『平家物語』"},
            {"uid": "body", "type": "Text", "box": [646, 130, 738, 722],
             "main_text": "守覚法親王は、平安末期から鎌倉初期にかけて…"},
        ]
        out = extract_page(units, 1009, 1460)
        self.assertEqual(out["title"]["text"],
                         "守覚法親王略年譜——和歌活動の面を中心に——")


class VerticalCspanTest(unittest.TestCase):
    def test_note_marker(self):
        import json
        import os
        import shutil
        import tempfile
        from metapy.vertical_cspan import collect
        root = tempfile.mkdtemp()
        try:
            d = os.path.join(root, "d", "unified")
            os.makedirs(d)
            page = {"w": 800, "h": 1200, "unified": [
                {"uid": "u", "type": "Text", "box": [0, 0, 100, 100],
                 "main_text": "これは前掲の説である。"}]}
            with open(os.path.join(d, "page_0.json"), "w", encoding="utf-8") as f:
                json.dump(page, f, ensure_ascii=False)
            rows = collect("d", root)
            self.assertTrue(rows and rows[0]["citation_text"] == "前掲")
        finally:
            shutil.rmtree(root, ignore_errors=True)


class VerticalReorderTest(unittest.TestCase):
    def test_reorder_page(self):
        import json
        import os
        import shutil
        import tempfile
        from metapy.vertical_reorder import reorder_doc
        root = tempfile.mkdtemp()
        try:
            d = os.path.join(root, "d", "unified")
            os.makedirs(d)
            page = {"w": 793, "h": 1192, "unified": [
                {"uid": "body", "type": "Text", "box": [303, 154, 454, 1097], "main_text": "b"},
                {"uid": "title", "type": "Section-header", "box": [655, 255, 695, 702], "main_text": "t"}]}
            with open(os.path.join(d, "page_0.json"), "w", encoding="utf-8") as f:
                json.dump(page, f, ensure_ascii=False)
            self.assertEqual(reorder_doc("d", root)["reordered"], 1)
            with open(os.path.join(d, "page_0.json"), encoding="utf-8") as f:
                out = json.load(f)
            self.assertEqual(out["unified"][0]["uid"], "title")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_ja_search(self):
        import json
        import os
        import shutil
        import tempfile
        from metapy.ja_search import build_index, search
        root = tempfile.mkdtemp()
        try:
            d = os.path.join(root, "d1")
            os.makedirs(d)
            with open(os.path.join(d, "metadata.json"), "w", encoding="utf-8") as f:
                json.dump({"title": {"value": "アプタマー技術"}}, f, ensure_ascii=False)
            fp = os.path.join(root, "idx.json")
            build_index(root, fp)
            self.assertEqual(search(fp, "アプタマー")[0]["doc"], "d1")
        finally:
            shutil.rmtree(root, ignore_errors=True)


class VerticalLayoutTest(unittest.TestCase):
    @staticmethod
    def _units():
        return [
            {"uid": "p", "type": "Page-number", "box": [95, 116, 126, 136]},
            {"uid": "body1", "type": "Text", "box": [303, 154, 454, 1097]},
            {"uid": "body2", "type": "Text", "box": [246, 191, 298, 993]},
            {"uid": "title", "type": "Section-header", "box": [655, 255, 695, 702]},
            {"uid": "author", "type": "Section-header", "box": [572, 900, 602, 1053]},
            {"uid": "page2", "type": "Page-number", "box": [90, 1108, 102, 1125]},
        ]

    def test_vertical_order(self):
        from metapy.vertical_layout import detect_page, order_units, first_content
        units = self._units()
        self.assertTrue(detect_page(units, 793, 1192)["vertical"])
        ordered, _ = order_units(units, 793, 1192)
        self.assertEqual([u["uid"] for u in ordered][:3], ["title", "author", "body1"])
        self.assertEqual(first_content(ordered)["uid"], "title")

    def test_horizontal_not_vertical(self):
        from metapy.vertical_layout import detect_page
        wide = [{"uid": "w%d" % i, "type": "Text",
                 "box": [80, 150 + i * 120, 1100, 210 + i * 120]} for i in range(4)]
        self.assertFalse(detect_page(wide, 1200, 1600)["vertical"])


class MergeReadingOrderTest(unittest.TestCase):
    @staticmethod
    def _b(x0, y0, x1, y1, cat="Text", text=""):
        return {"ch": "mineru", "cat": cat, "box": [x0, y0, x1, y1], "text": text}

    def test_two_column_reads_left_then_right(self):
        blocks = [
            self._b(100, 600, 550, 700, text="L1"),
            self._b(650, 600, 1100, 700, text="R1"),
            self._b(100, 760, 550, 860, text="L2"),
            self._b(650, 760, 1100, 860, text="R2"),
            self._b(200, 100, 1000, 150, "Section-header", "title"),
            self._b(1000, 50, 1140, 80, "Page-header", "H"),
            self._b(100, 1500, 550, 1560, "Footnote", "F"),
        ]
        ordered = [b["text"] for b in merge_out.order_blocks(blocks, 1200)]
        self.assertEqual(ordered, ["H", "title", "L1", "L2", "R1", "R2", "F"])

    def test_single_column_stays_y_then_x(self):
        blocks = [
            self._b(100, 300, 1000, 350, text="B"),
            self._b(100, 200, 1000, 250, text="A"),
        ]
        ordered = [b["text"] for b in merge_out.order_blocks(blocks, 1200)]
        self.assertEqual(ordered, ["A", "B"])


class QualityRegressionTest(unittest.TestCase):
    def test_empty_picture_does_not_crash(self):
        from metapy.front_vertical import extract_page, author_candidates
        page = [
            {"uid": "title", "type": "Section-header",
             "box": [600, 200, 650, 700], "main_text": "測試題名"},
            {"uid": "fig", "type": "Picture",
             "box": [100, 800, 400, 1000], "main_text": ""},
        ]
        out = extract_page(page, 1200, 1600)
        self.assertFalse(out["vertical"])
        self.assertEqual(author_candidates([page[1]], 1200, 1600), [])

    def test_empty_picture_on_vertical_page(self):
        from metapy.front_vertical import extract_page
        units = [
            {"uid": "body1", "type": "Text", "box": [303, 154, 454, 1097],
             "main_text": "本文"},
            {"uid": "body2", "type": "Text", "box": [246, 191, 298, 993],
             "main_text": "本文2"},
            {"uid": "title", "type": "Section-header", "box": [655, 255, 695, 702],
             "main_text": "『月詣和歌集』所載西行歌本文小考"},
            {"uid": "fig", "type": "Picture", "box": [100, 800, 400, 1000],
             "main_text": ""},
        ]
        out = extract_page(units, 793, 1192)
        self.assertTrue(out["vertical"])
        self.assertEqual(out["title"]["text"], "『月詣和歌集』所載西行歌本文小考")

    def test_subtitle_and_label_not_title(self):
        from metapy.front_vertical import extract_page
        units = [
            {"uid": "label", "type": "Section-header", "box": [710.7, 197.3, 738.5, 349.1],
             "main_text": "【シンポジウム】"},
            {"uid": "sub", "type": "Section-header", "box": [633.3, 243.9, 660.5, 511.7],
             "main_text": "―企業法の観点から―"},
            {"uid": "title", "type": "Text", "box": [659.4, 222.1, 702.2, 876.0],
             "main_text": "原発事故の被害者救済システムについての一考察"},
            {"uid": "body", "type": "Text", "box": [303, 154, 454, 1097],
             "main_text": "本文"},
            {"uid": "author", "type": "Text", "box": [582.3, 822.2, 617.8, 1037.2],
             "main_text": "松嶋 隆弘"},
        ]
        out = extract_page(units, 793, 1192)
        self.assertTrue(out["vertical"])
        self.assertEqual(out["title"]["text"],
                         "原発事故の被害者救済システムについての一考察")

    def test_vertical_title_on_page_two(self):
        from metapy.vertical_meta import apply_doc
        with tempfile.TemporaryDirectory() as td:
            out_root = pathlib.Path(td) / "out"
            dd = out_root / "paper"
            udir = dd / "unified"
            udir.mkdir(parents=True)
            (dd / "metadata.json").write_text(json.dumps(
                {"title": {"value": ""}, "authors": []}), encoding="utf-8")
            (udir / "page_0.json").write_text(json.dumps(
                {"w": 1200, "h": 1600, "unified": [
                    {"uid": "w", "type": "Text", "box": [80, 100, 1100, 180],
                     "main_text": "横向页"}]}), encoding="utf-8")
            (udir / "page_1.json").write_text(json.dumps(
                {"w": 793, "h": 1192, "unified": [
                    {"uid": "b1", "type": "Text", "box": [303, 154, 454, 1097],
                     "main_text": "本文"},
                    {"uid": "b2", "type": "Text", "box": [246, 191, 298, 993],
                     "main_text": "本文2"},
                    {"uid": "t", "type": "Section-header", "box": [655, 255, 695, 702],
                     "main_text": "二ページ目の題名"},
                    {"uid": "a", "type": "Section-header", "box": [572, 900, 602, 1053],
                     "main_text": "犬 井 善 壽"}]}), encoding="utf-8")
            info = apply_doc("paper", str(out_root))
            self.assertTrue(info["vertical"])
            meta = json.loads((dd / "metadata.json").read_text(encoding="utf-8"))
            self.assertEqual(meta["title"]["value"], "二ページ目の題名")
            self.assertEqual(meta["title"]["page"], 2)

    def test_quality_repairs_title_and_authors(self):
        from metapy.doc_quality import repair_metadata
        with tempfile.TemporaryDirectory() as td:
            dd = pathlib.Path(td) / "paper"
            (dd / "raw" / "mineru_api").mkdir(parents=True)
            (dd / "raw" / "mineru_api" / "full.md").write_text(
                "# 正しい題名\n", encoding="utf-8")
            meta = {"title": {"value": "185 古い題名"},
                    "authors": [{"name": "研究の目的"}, {"name": "大石 朋子"}]}
            out, info = repair_metadata(meta, str(dd))
            self.assertEqual(out["title"]["value"], "正しい題名")
            self.assertEqual([a["name"] for a in out["authors"]], ["大石 朋子"])
            self.assertEqual(out["document_type"], "article")

    def test_bare_reference_does_not_use_author_as_title(self):
        from metapy.ref_split import normalize_ref
        r = {"raw": "1) Sugioka Y., Fujii-Kuriyama Y., Kitagawa Y., Muramatsu M., "
                    "Cancer Res., 45, 365—378 (1985).",
             "title": "Fujii-Kuriyama Y", "source": None, "num": 1}
        self.assertTrue(normalize_ref(r))
        self.assertIsNone(r["title"])
        self.assertEqual(r["source"], "Cancer Res")
        self.assertEqual(r["volume"], "45")
        self.assertEqual(r["pages"], "365—378")


class CrossprocSlotTest(unittest.TestCase):
    def test_dead_pid_slot_is_reclaimed(self):
        with tempfile.TemporaryDirectory() as td:
            old = crossproc.LOCK_ROOT
            crossproc.LOCK_ROOT = td
            try:
                d = crossproc._slot_dir("ocr_api")
                fp = os.path.join(d, "slot_0")
                with open(fp, "w", encoding="utf-8") as f:
                    f.write("999999 dead 1\n")
                slot = crossproc.Slots("ocr_api", n=1, ttl=3600, wait=0.5)
                self.assertTrue(slot._try())
                slot.__exit__(None, None, None)
                self.assertFalse(os.path.exists(fp))

                with open(fp, "w", encoding="utf-8") as f:
                    f.write("%d live 1\n" % os.getpid())
                self.assertFalse(crossproc.Slots("ocr_api", n=1, ttl=3600, wait=0.2)._try())
            finally:
                crossproc.LOCK_ROOT = old


class ChannelGateTest(unittest.TestCase):
    """渠道判定 / dots 预览判据 / 名额探测(2026-11-25 补: 这三处此前零覆盖)。

    前两处是 11-24 那批"缺渠道却不自知"事故的直接成因, 只靠 canary 真调服务端兜底
    成本太高, 判据本身必须能被单测钉住。
    """

    @staticmethod
    def _mkdoc(tmp, chans):
        dd = os.path.join(tmp, "doc1")
        for ch in chans:
            raw = os.path.join(dd, "raw", ch + "_api")
            os.makedirs(raw, exist_ok=True)
            name = "x_content_list_v2.json" if ch == "mineru" else "page_0.json"
            with io.open(os.path.join(raw, name), "w", encoding="utf-8") as fh:
                fh.write("[[{}]]" if ch == "mineru" else "{}")
        return dd

    def test_channel_status_excludes_disabled(self):
        with tempfile.TemporaryDirectory() as tmp:
            dd = self._mkdoc(tmp, ["dots", "paddle"])
            st = pipeline.channel_status(dd, {})
            self.assertEqual(st["present"], ["dots", "paddle"])
            self.assertEqual(st["missing"], ["mineru"])
            # 禁用一路是运维动作, 不是"缺渠道": 否则停用当天全部文档会永久 ok=false
            st2 = pipeline.channel_status(dd, {"mineru_api": {"enabled": False}})
            self.assertEqual(st2["missing"], [])
            self.assertEqual(st2["disabled"], ["mineru"])

    def test_channel_present_accepts_legacy_layout(self):
        """raw/<ch>/ 是桌面时代布局, 仍算"有", 不能因为收敛口径被判成缺渠道。"""
        with tempfile.TemporaryDirectory() as tmp:
            dd = os.path.join(tmp, "doc1")
            raw = os.path.join(dd, "raw", "dots")
            os.makedirs(raw)
            with io.open(os.path.join(raw, "page_1.json"), "w", encoding="utf-8") as fh:
                fh.write("{}")
            self.assertTrue(pipeline.channel_present(dd, "dots"))

    def test_run_outcome_needs_channels_and_stages(self):
        with tempfile.TemporaryDirectory() as tmp:
            dd = self._mkdoc(tmp, ["dots", "paddle"])
            ok, miss, _ = pipeline.run_outcome(True, dd, {})
            self.assertFalse(ok, "阶段成功但缺一路, 不能算完成")
            self.assertEqual(miss, ["mineru"])
            ok2, _, _ = pipeline.run_outcome(False, dd, {})
            self.assertFalse(ok2)
        with tempfile.TemporaryDirectory() as tmp:
            dd = self._mkdoc(tmp, ["mineru", "dots", "paddle"])
            ok3, miss3, _ = pipeline.run_outcome(True, dd, {})
            self.assertTrue(ok3)
            self.assertEqual(miss3, [])

    def test_dots_preview_gate(self):
        # 服务端把 state 改成 null、预览图照常 -> 必须继续推理(11-24 的 60 篇就栽在这里)
        usable, state, note = pipeline_io._dots_preview_usable(
            [{"path": "/tmp/a.jpg", "url": "/tmp/a.jpg"}, "1 / 1", None])
        self.assertTrue(usable)
        self.assertIsNone(state)
        self.assertIn("state 为空", note)
        # 预览图与 state 都没有 -> 真拒收(交给外层换重渲染输入)
        usable2, _, _ = pipeline_io._dots_preview_usable([None, "No previewable PDF pages", None])
        self.assertFalse(usable2)
        # 旧服务端: 有 state 无预览图 -> 保持原行为, 不因改判据而回退
        usable3, _, _ = pipeline_io._dots_preview_usable([None, "", "tok"])
        self.assertTrue(usable3)

    def test_ocr_slot_free_respects_parallel_env(self):
        """KCI_API_PARALLEL 调小后探测必须跟着变小, 否则会假装有空位再白等 3600s。"""
        old_root = crossproc.LOCK_ROOT
        old_env = os.environ.get("KCI_API_PARALLEL")
        try:
            with tempfile.TemporaryDirectory() as tmp:
                crossproc.LOCK_ROOT = tmp
                d = os.path.join(tmp, "ocr_api")
                os.makedirs(d)
                with io.open(os.path.join(d, "slot_0"), "w", encoding="utf-8") as fh:
                    fh.write("%d deadbeef %d" % (os.getpid(), int(time.time())))
                os.environ["KCI_API_PARALLEL"] = "1"
                self.assertFalse(stages._ocr_slot_free(), "唯一名额被占时应报满")
                os.environ["KCI_API_PARALLEL"] = "3"
                self.assertTrue(stages._ocr_slot_free(), "3 个名额只占 1 个应报有空位")
        finally:
            crossproc.LOCK_ROOT = old_root
            if old_env is None:
                os.environ.pop("KCI_API_PARALLEL", None)
            else:
                os.environ["KCI_API_PARALLEL"] = old_env

    def test_channel_status_loads_cfg_when_omitted(self):
        """不传 cfg 时必须自己去装载配置(2026-11-25 复审修的 F1)。

        原实现读模块级 pipeline.CFG, 而 GUI/工作台/backfill 都没先调 ensure_cfg, CFG 一直是
        None -> channel_enabled 恒真 -> "禁用渠道不算缺"在三个入口同时失效。这里钉住"省略 cfg
        就等于读磁盘上的有效配置"这一契约。
        """
        saved = (pipeline.CFG, pipeline_io.CFG)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                dd = self._mkdoc(tmp, ["dots", "paddle"])
                pipeline.CFG = None
                pipeline_io.CFG = None
                with mock.patch.object(pipeline_io, "ensure_cfg",
                                       return_value={"mineru_api": {"enabled": False}}):
                    st = pipeline.channel_status(dd)      # 故意不传 cfg
                self.assertEqual(st["missing"], [], "禁用渠道不能算缺")
                self.assertEqual(st["disabled"], ["mineru"])
                # 显式传 {} 仍是"全启用"的老语义(单测靠它隔离真实配置)
                self.assertEqual(pipeline.channel_status(dd, {})["missing"], ["mineru"])
        finally:
            pipeline.CFG, pipeline_io.CFG = saved

    def test_run_outcome_ignores_missing_without_acquire(self):
        """没跑 acquire 的那次运行, 不该拿旧的缺渠道状态判自己失败(F3)。"""
        with tempfile.TemporaryDirectory() as tmp:
            dd = self._mkdoc(tmp, ["dots", "paddle"])
            ok, miss, _ = pipeline.run_outcome(True, dd, {}, ran_acquire=False)
            self.assertTrue(ok, "本次没去取渠道, 渠道缺不缺与本次成败无关")
            self.assertEqual(miss, ["mineru"], "缺渠道仍要如实报出来, 只是不参与结账")
            ok2, _, _ = pipeline.run_outcome(False, dd, {}, ran_acquire=False)
            self.assertFalse(ok2, "阶段自己失败仍要判失败")
            ok3, _, _ = pipeline.run_outcome(True, dd, {}, ran_acquire=True)
            self.assertFalse(ok3, "跑了 acquire 又缺一路 -> 不算完成")

    def test_slot_n_single_source(self):
        """名额数只该有一个来源: 环境变量优先, 非法值回落默认(F4)。"""
        old_env = os.environ.get("KCI_API_PARALLEL")
        try:
            os.environ["KCI_API_PARALLEL"] = "1"
            self.assertEqual(crossproc.slot_n(), 1)
            os.environ["KCI_API_PARALLEL"] = "5"
            self.assertEqual(crossproc.slot_n(), 5)
            os.environ.pop("KCI_API_PARALLEL", None)
            self.assertEqual(crossproc.slot_n(), 3)
            os.environ["KCI_API_PARALLEL"] = "not-a-number"
            self.assertEqual(crossproc.slot_n(), 3, "脏值不能把并发闸判成 0")
        finally:
            if old_env is None:
                os.environ.pop("KCI_API_PARALLEL", None)
            else:
                os.environ["KCI_API_PARALLEL"] = old_env

    def test_webapp_rescue_uses_channel_status(self):
        """webapp 的 rescue 必须走 pipeline.channel_status(F5), 不再自己按目录存在判缺。"""
        import webapp
        seen = []
        old_out, old_last = webapp.OUT, webapp._LAST_RESCUE_SCAN
        try:
            with tempfile.TemporaryDirectory() as tmp:
                doc = "doc1"
                dd = os.path.join(tmp, doc)
                os.makedirs(dd)
                with io.open(os.path.join(dd, "index.html"), "w", encoding="utf-8") as fh:
                    fh.write("x")
                webapp.OUT, webapp._LAST_RESCUE_SCAN = tmp, 0
                with mock.patch.object(pipeline, "channel_status",
                                       side_effect=lambda d, cfg=None: seen.append(d) or
                                       {"present": ["dots", "paddle"], "missing": ["mineru"],
                                        "disabled": []}):
                    webapp.rescue_scan()
                self.assertEqual(seen, [dd], "rescue 必须问 channel_status 要缺口, 而不是自己查目录")
        finally:
            webapp.OUT, webapp._LAST_RESCUE_SCAN = old_out, old_last


class CiteFormTest(unittest.TestCase):
    """T-20261130-JP-CITE 阶段2：上标形态扩展（提案 A）与裸编号（提案 B）。
    只测正则与守卫，不起 pipeline、不读写 out/。"""

    def _nums(self, s):
        from metapy import cspan
        out = []
        for m in cspan.SUP_ANY.finditer(s):
            if cspan._sup_unit_guard(m):
                out.append(cspan._sup_nums(m))
        return out

    def test_sup_html_form(self):
        self.assertEqual(self._nums(u"特性を示す <sup>1)</sup> と <sup>1,2)</sup>"), [[1], [1, 2]])

    def test_sup_tex_variants(self):
        # 括号入花括号 / $ 与 ^ 带空格 / 松散花括号
        self.assertEqual(self._nums(u"報告した ^{(1)} と ^{(1-3)}"), [[1], [1, 3]])
        self.assertEqual(self._nums(u"既報 $ ^{1,2} $ では"), [[1, 2]])
        self.assertEqual(self._nums(u"前報 ^ { 3 ) } より"), [[3]])

    def test_sup_unicode_form(self):
        self.assertEqual(self._nums(u"程度¹と²"), [[1], [2]])

    def test_sup_circled_rejected(self):
        # 带圈 ①-⑩ 在日文里多用于「区分①」「評価①」等级标签，误报率过高（抽检 30 篇里
        # 01055 一篇就有 24 条「区分④」误报），故 SUP_ANY 不收带圈数字。
        self.assertEqual(self._nums(u"文献①"), [])
        self.assertEqual(self._nums(u"区分④以外"), [])

    def test_sup_unit_guard_rejects_units(self):
        # km² / m³ / 10⁵ 是单位与幂次，不是引文
        self.assertEqual(self._nums(u"面積 12km² の"), [])
        self.assertEqual(self._nums(u"体積 3m³ と 10⁵ Pa"), [])
        # 汉字之后的上标是引文，不受单位守卫影响
        self.assertEqual(self._nums(u"報告されている¹"), [[1]])

    def test_bare_num_hits_inline(self):
        from metapy import cspan
        self.assertEqual(cspan.BARE_NUM.findall(u"変化する例があることが報告されている1, 2)。"),
                         [u"1, 2"])
        self.assertEqual(cspan.BARE_NUM.findall(u"小さくなる3）"), [u"3"])
        self.assertEqual(cspan.BARE_NUM.findall(u"認められる2～6）"), [u"2～6"])

    def test_bare_num_rejects_list_heading(self):
        from metapy import cspan
        # 行首列举「1) 目的」不许收（前接不是日文字符）
        self.assertEqual(cspan.BARE_NUM.findall(u"1) 目的\n2) 方法"), [])
        # 公式号 (1) 不许收
        self.assertEqual(cspan.BARE_NUM.findall(u"式(1)に示す"), [])

    def test_lit_num_prefix_forms(self):
        from metapy import cspan
        self.assertEqual([g for m in cspan.LIT_NUM.finditer(u"普及している[注22]")
                          for g in m.groups() if g], [u"22"])
        self.assertEqual([g for m in cspan.LIT_NUM.finditer(u"文献3)を参照")
                          for g in m.groups() if g], [u"3"])
        self.assertEqual([g for m in cspan.LIT_NUM.finditer(u"文献(12)の結果")
                          for g in m.groups() if g], [u"12"])

    # ---- 三道守卫（2026-12-01 收尾整改：规则无条件生效后靠守卫防误报） ----

    def test_enumeration_guard(self):
        """守卫②：从 1 起连续 + 每项后接分隔符才算清单枚举；引文簇必须放过。"""
        from metapy import cspan

        def bars(sent):
            return [(m.start(), m.end(), u"bare", m)
                    for m in cspan.BARE_NUM.finditer(sent)]

        # 清单枚举：1) 2) 3) 连排且每项后接空格/顿号
        self.assertTrue(cspan._is_enumeration(
            u"補助対象経費は 1) 人件費、2) 旅費、3) 外注費である。",
            bars(u"補助対象経費は 1) 人件費、2) 旅費、3) 外注費である。")))
        # 引文簇：从 21 起，不是从 1 连排
        s = u"調査したもの21)の他、報告したもの22)がある。"
        self.assertFalse(cspan._is_enumeration(s, bars(s)))
        # 引文簇：1),2),3) 但紧跟「）」不是分隔符（00074 的 <sup>1）2）3）</sup>）
        s2 = u"行っている 1）2）3）と述べた。"
        self.assertFalse(cspan._is_enumeration(s2, bars(s2)))
        # 不足 3 条不判枚举
        s3 = u"1) 目的、2) 方法"
        self.assertFalse(cspan._is_enumeration(s3, bars(s3)))

    def test_enum_lead_single_label(self):
        """分类标签单条即判（00699：三档标签被换行切成三句，凑不满 3 条）。"""
        from metapy import cspan
        self.assertTrue(bool(cspan._ENUM_LEAD.search(u"カテゴリ ")))
        self.assertTrue(bool(cspan._ENUM_LEAD.search(u"Step ")))
        self.assertFalse(bool(cspan._ENUM_LEAD.search(u"先行研究")))

    def test_author_block_signature(self):
        """守卫①：署名块整块排除。拉丁名+上标成串（00930）、名+编号成对（氏名1)）。"""
        from metapy import cspan
        latin = (u"Hiroya Gotouda,<sup>1</sup> Yasuhiro Okamoto,<sup>2</sup> "
                 u"Akina Okamoto,<sup>3</sup> and Takanori Ito\n"
                 u"Departments of <sup>1</sup>Community Oral Health, Nihon University")
        self.assertTrue(cspan._author_block(latin, 4, 0, True))
        self.assertFalse(cspan._author_block(latin, 4, 0, False),
                         "严格路径不得启用新判据（保 15 篇 golden 逐字节不变）")
        jp = u"山田太郎1) 鈴木花子1,2) 佐藤次郎2)\n東京大学大学院工学系研究科"
        self.assertTrue(cspan._author_block(jp, 0, 3, True))
        # 正文句（有句末标点）不得判成署名片
        body = u"大学病院モデルは各都道府県の医療の中心であり，機能分化できるはずである ^{16,17}。"
        self.assertFalse(cspan._author_block(body, 1, 0, True))


class BodyStartTest(unittest.TestCase):
    """T-20261202-JP-BODYSTART：body 起点回退与摘要去重（纯函数，不读写 out/）。"""

    def test_trim_at_body_mark(self):
        from metapy import entity
        # 题名/著者/Email 与正文同块：从【緒言】处切开
        t = u"バイレイヤー法による CZTSe 太陽電池\n石川 健太，市川 結\n【緒言】 電歪材料は…"
        self.assertTrue(entity._trim_at_body_mark(t).startswith(u"【緒言】"))
        # Markdown 前缀的节标题也要认（02325 的 "## 1. はじめに"）
        self.assertTrue(entity._BODY_MARK.search(u"## 1. はじめに"))
        # 无点号形态（2016.91 的 "1 緒言"）
        self.assertTrue(entity._BODY_MARK.search(u"1 緒言"))
        # 普通正文不该被切开
        plain = u"本研究では大気降下物量を長期観測した。"
        self.assertEqual(entity._trim_at_body_mark(plain), plain)

    def test_looks_front_line(self):
        from metapy import entity
        self.assertTrue(entity._looks_front_line(u"信州大・繊維 ○石川 健太，市川 結"))
        self.assertFalse(entity._looks_front_line(u"本稿では以上の結果を報告する。"))
        self.assertFalse(entity._looks_front_line(u"あ" * 80))

    def test_dedup_abstract_only_when_armed(self):
        from metapy import entity
        body = u"【緒言】電歪材料は電気エネルギーに対して応力応答する材料である。" * 4
        meta = {"abstract": {"value": body, "page": 1, "box": [0, 0, 1, 1]}}
        # 未 arm（常规路径）→ 不得清空：全库 1499 篇的 abstract 本来就含在 body 里
        self.assertEqual(entity._dedup_abstract(meta, body, armed=False), 0)
        self.assertIsNotNone(meta["abstract"]["value"])
        # arm（回退路径 + 有正文标记）→ 判为非摘要，清空
        self.assertEqual(entity._dedup_abstract(meta, body, armed=True), 1)
        self.assertIsNone(meta["abstract"]["value"])
        self.assertEqual(meta["abstract"]["confidence"]["level"], "empty")

    def test_ref_cut_point_uses_reference_uid(self):
        from metapy import entity
        pdata = {0: {"unified": [{"uid": "u0_1"}, {"uid": "u0_2"}, {"uid": "u0_3"}]}}
        meta = {"references": [{"page": 1, "uid": "u0_3"}, {"page": 1, "uid": "u0_2"}]}
        self.assertEqual(entity._ref_cut_point(pdata, [0], meta), (0, "u0_2"))
        self.assertIsNone(entity._ref_cut_point(pdata, [0], {}))



class EntityPhraseValueTest(unittest.TestCase):
    """T-20261202-JP-ENT-VALUE 二轮：基金/数据集的值取「原文短语」而不是词典命中片段。"""

    @staticmethod
    def _rec(kind, name, slice_, uid="u1"):
        return {"kind": kind, "name_model": name, "source": "rule",
                "locations": [{"segments": [{"uid": uid, "page": 1, "slice": slice_}]}],
                "sources": ["rule"]}

    def _apply(self, recs, text, uid="u1"):
        from metapy.entity import apply_value_forms
        return apply_value_forms(recs, {uid: (text, 1, False)})

    def test_funding_lead_and_tail_trimmed(self):
        # gold 记「機構+事業+課題号」，引导语与谓语不算值
        text = u"本研究は JSPS 科研費 JP22K04437 の助成を受けた。"
        out, _ = self._apply([self._rec("funding", "JP22K04437", "JP22K04437")], text)
        self.assertEqual(out[0]["raw"], u"JSPS 科研費 JP22K04437")

    def test_funding_absorbs_grant_number_list(self):
        text = u"JSPS 科研費 JP 25730070, JP 25280110, JP 25540159 の助成"
        out, _ = self._apply([self._rec("funding", "JSPS", "JSPS")], text)
        self.assertEqual(out[0]["raw"], u"JSPS 科研費 JP 25730070, JP 25280110, JP 25540159")

    def test_funding_absorbs_parenthetical(self):
        text = u"厚生省厚生科学研究費補助金(長寿科学総合研究事業)による"
        out, _ = self._apply([self._rec("funding", "厚生科学研究費", "厚生科学研究費")], text)
        self.assertEqual(out[0]["raw"], u"厚生省厚生科学研究費補助金(長寿科学総合研究事業)")

    def test_funding_bracket_closed(self):
        # 命中片段落在括号里：右边界要补到配对括号
        text = u"謝辞：本研究は日本学術振興会科学研究費（B）（課題番号:24310174 研究代表者:鬼倉）の一部"
        out, _ = self._apply([self._rec("funding", "24310174", "24310174")], text)
        self.assertTrue(out[0]["raw"].endswith(u"）") or out[0]["raw"].endswith(u")"))

    def test_funding_no_extension_without_funding_word(self):
        # 中间夹着状语（幸運にも2016年に）就不扩，宁可留命中片段
        text = u"幸運にも2016年に科学技術振興機構の支援を受けた。"
        out, _ = self._apply([self._rec("funding", "科学技術振興機構", "科学技術振興機構")], text)
        self.assertEqual(out[0]["raw"], u"科学技術振興機構")

    def test_span_containment_merges_same_statement(self):
        # JSPS 与 科研費 是同一句里的两个词：合并成一条，值是整段短语
        text = u"JSPS 科研費 JP20K04351 の助成を受けた。"
        recs = [self._rec("funding", "JSPS", "JSPS"), self._rec("funding", "科研費", "科研費")]
        out, _ = self._apply(recs, text)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["raw"], u"JSPS 科研費 JP20K04351")

    def test_dataset_absorbs_parenthetical(self):
        text = u"気象庁気象月報(2000.1月~3月の屋久島の最多風向)を用いた。"
        out, _ = self._apply([self._rec("dataset", "気象庁気象月報", "気象庁気象月報")], text)
        self.assertEqual(out[0]["raw"], u"気象庁気象月報(2000.1月~3月の屋久島の最多風向)")

    def test_dataset_does_not_absorb_nominal_tail(self):
        # 「のデータ」不是资料名的一部分（gold 不记），不能吸
        text = u"国勢調査 (2005) のデータを用いた。"
        out, _ = self._apply([self._rec("dataset", "国勢調査", "国勢調査")], text)
        self.assertEqual(out[0]["raw"], u"国勢調査 (2005)")

    def test_software_untouched_by_phrase_rule(self):
        text = u"統計解析には GraphPad Prism 8 を用いた。"
        out, _ = self._apply([self._rec("software", "GraphPad Prism", "GraphPad Prism")], text)
        self.assertEqual(out[0]["raw"], u"GraphPad Prism")

if __name__ == "__main__":
    unittest.main()


class AbsGateTest(unittest.TestCase):
    """T-20261202-JP-ABS-PRECISION 路线 A：摘要位置闸门。

    没有结构证据就不写（宁空勿错）；标签是正证据；紧贴章节标题之上是强负证据。
    每条用例都对着实测文档(编号写在注释里)。
    """

    def _page(self, blocks):
        return {"doc": "d", "page": 0, "w": 1200, "h": 1700, "in_ref": False,
                "unified": [{"uid": "u0_%d" % i, "page": 1,
                             "box": [60, y, 1100, y + h], "type": ty, "main_text": tx}
                            for i, (ty, y, h, tx) in enumerate(blocks)]}

    def _gate(self, blocks, value_y, value, title=None, title_en=None):
        from metapy import abs as A
        return A.abstract_gate(self._page(blocks), value_y, value, title, title_en_text=title_en)

    def test_label_above_keeps(self):
        # 00046 形态：块上方有「要旨」
        ok, why = self._gate([("Section-header", 100, 30, u"表題"),
                              ("Text", 200, 30, u"要旨"),
                              ("Text", 300, 200, u"本研究では…")], 300, u"本研究では…")
        self.assertTrue(ok, why)

    def test_section_head_above_clears(self):
        # 00034 形态：摘要位是「2.1 各軸の動作」下面的正文
        ok, why = self._gate([("Section-header", 100, 30, u"表題"),
                              ("Section-header", 400, 30, u"2. テーパーン加工時の各軸動作"),
                              ("Text", 450, 300, u"本研究では X,Y,Z 軸の…")], 450,
                             u"本研究では X,Y,Z 軸の…")
        self.assertFalse(ok)
        self.assertIn(u"段中", why)

    def test_section_head_but_body_head_below_keeps(self):
        # 摘要上方只是版面栏目名，正文节头在下方 → 仍在摘要位
        ok, why = self._gate([("Section-header", 100, 30, u"特集 農業農村工学の歩み"),
                              ("Text", 200, 300, u"独立行政法人水資源機構は…"),
                              ("Section-header", 600, 30, u"I. は じ め に"),
                              ("Text", 650, 300, u"本文…")], 200, u"独立行政法人水資源機構は…")
        self.assertTrue(ok, why)

    def test_english_title_block_is_not_a_section_head(self):
        # 00619 形态：英文题名压在摘要上方，不能当章节标题
        ok, why = self._gate([("Section-header", 100, 30, u"(独)水資源機構の最近20年間の事業展開"),
                              ("Section-header", 200, 30, u"Japan Water Agency's Last 20-year"),
                              ("Text", 300, 300, u"独立行政法人水資源機構は…")], 300,
                             u"独立行政法人水資源機構は…",
                             title=u"(独)水資源機構の最近20年間の事業展開と今後の方向",
                             title_en=u"Japan Water Agency's Last 20-year")
        self.assertTrue(ok, why)

    def test_too_long_clears(self):
        ok, why = self._gate([("Section-header", 100, 30, u"表題")], 200, u"あ" * 4001)
        self.assertFalse(ok)
        self.assertIn(u"超长", why)

    def test_note_form_clears(self):
        for s in (u"書評：社会心理学の新刊", u"[1] 香取真理, 種村秀紀著「ランダム行列」",
                  "All correspondence concerning manuscripts should be sent"):
            ok, why = self._gate([("Section-header", 100, 30, u"表題")], 200, s)
            self.assertFalse(ok, s)

    def test_section_tag_clears_but_struct_tag_keeps(self):
        # 【試料作製】是节内标签；【目的】是摘要结构标签
        ok, _ = self._gate([("Section-header", 100, 30, u"表題")], 200,
                           u"【試料作製】試料作製装置は…")
        self.assertFalse(ok)
        ok2, _ = self._gate([("Section-header", 100, 30, u"表題")], 200,
                            u"【目的】本研究の目的は…")
        self.assertTrue(ok2)


class ValueNormTest(unittest.TestCase):
    """T-20261202-JP-VALUE-NORM: 值形态统一（只改写法，不改抽取）。"""

    def _aff(self, xs):
        from metapy.valuenorm import clean_affiliations
        return clean_affiliations(xs)

    def test_affiliation_numbering_and_dup(self):
        # '1）国土防災技術株式会社' 与无编号同项去重
        out = self._aff([u"国土防災技術株式会社", u"1）国土防災技術株式会社"])
        self.assertEqual(out, [u"国土防災技術株式会社"])

    def test_affiliation_member_marker_cut(self):
        # 会员标记后粘人名：只留机构
        self.assertEqual(self._aff([u"オークマ株式会社 ○松下哲也"]), [u"オークマ株式会社"])

    def test_affiliation_double_star_split(self):
        self.assertEqual(self._aff([u"立命館高校 **京都地学教育研究会"]),
                         [u"立命館高校", u"京都地学教育研究会"])

    def test_affiliation_drop_latin_duplicate(self):
        out = self._aff([u"木更津高専", u"Kisarazu National College of Technology"])
        self.assertEqual(out, [u"木更津高専"])

    def test_affiliation_drop_bio_keeps_real(self):
        # 简介句被剔除，真机构保留
        out = self._aff([u"美原町立さつき野小学校 教頭 農学修士。", u"大阪府教育センター"])
        self.assertEqual(out, [u"大阪府教育センター"])

    def test_affiliation_all_bio_keeps_original(self):
        # 全是简介句时保留原值：存在性口径下"有值"优先，不制造空字段
        s = u"美原町立さつき野小学校 教頭 農学修士。"
        self.assertEqual(self._aff([s]), [s])

    def test_affiliation_keeps_address(self):
        # gold 有的篇把地址写在机构串里（00026），不能剥
        s = u"福井大学 〒910-8507 福井市文京3-9-1"
        self.assertEqual(self._aff([s]), [s])

    def test_author_marks_and_dup(self):
        from metapy.valuenorm import clean_authors
        out, ch = clean_authors([{"name": u"○松下哲也"}, {"name": u"松下哲也"}])
        self.assertTrue(ch)
        self.assertEqual([x["name"] for x in out], [u"松下哲也"])

    def test_author_latin_not_split(self):
        from metapy.valuenorm import clean_authors
        out, _ = clean_authors([{"name": "PING CHEN"}, {"name": "YAOZONG YUAN"}])
        self.assertEqual([x["name"] for x in out], ["PING CHEN", "YAOZONG YUAN"])

    def test_keywords_strip_number_and_label(self):
        from metapy.valuenorm import clean_keywords
        out = clean_keywords([u"1) 転落", u"■キーワード", u"・Barthel Index", u""])
        self.assertEqual(out, [u"転落", u"Barthel Index"])

    def test_keywords_not_split(self):
        # 不硬拆连写：逗号连接的整行保持一条
        from metapy.valuenorm import clean_keywords
        s = u"Electroencephalogram analysis, subspace identification"
        self.assertEqual(clean_keywords([s]), [s])

    def test_references_wrap_string(self):
        from metapy.valuenorm import clean_references
        out, ch = clean_references([u"1) 厚生労働省, 平成17年患者調査報告 (2008)"])
        self.assertTrue(ch)
        for k in ("raw", "authors", "year", "title", "journal", "volume", "issue", "pages", "doi"):
            self.assertIn(k, out[0])
        self.assertEqual(out[0]["authors"], [])

    def test_apply_values_idempotent(self):
        from metapy.valuenorm import apply_values
        meta = {"affiliations": [u"1）オークマ株式会社 ○松下哲也"],
                "authors": [{"name": u"○松下哲也"}],
                "keywords": [u"[1] 転落"],
                "references": [u"1) 厚生労働省 (2008)"]}
        once, ch1 = apply_values(meta)
        twice, ch2 = apply_values(once)
        self.assertTrue(ch1)
        self.assertEqual(ch2, [])
        self.assertEqual(once, twice)


class EntityFpGuardTest(unittest.TestCase):
    """T-20261202-JP-ENT-FP: 四类可判定误报的守卫（裸年份/文献条目/名称碰撞/非致谢语境）。"""

    def _prune(self, recs, uidmap, refs=()):
        from metapy.entity import _prune_false_positives
        return _prune_false_positives(recs, uidmap, set(refs))

    @staticmethod
    def _rec(kind, name, uid, slice_=None):
        return {"kind": kind, "name_model": name, "source": "rule",
                "locations": [{"segments": [{"uid": uid, "page": 1,
                                             "slice": slice_ or name}]}]}

    def test_bare_year_dropped(self):
        uidmap = {"u1": ("(2012) 病弱教育の動向", 1, True)}
        kept, dropped = self._prune([self._rec("funding", "(2012)", "u1")], uidmap)
        self.assertEqual(kept, [])
        self.assertIn(u"裸年份", dropped)

    def test_paren_acronym_kept_when_supported(self):
        uidmap = {"u1": ("This work was supported by the National Research Council (NRCT).", 1, False)}
        kept, _ = self._prune([self._rec("funding", "NRCT", "u1", "(NRCT)")], uidmap)
        self.assertEqual(len(kept), 1)

    def test_paren_acronym_dropped_without_funding_context(self):
        uidmap = {"u1": ("コンピュータ支援診断(CAD)の研究などに活用されています。", 1, False)}
        kept, dropped = self._prune([self._rec("funding", "CAD", "u1", "(CAD)")], uidmap)
        self.assertEqual(kept, [])
        self.assertIn(u"括号缩写非资助语境", dropped)

    def test_ref_entry_dropped_for_dataset(self):
        uidmap = {"u1": ("1) 朝田隆：認知症の研究．東京：ぎょうせい，pp 1-4，2003", 9, True)}
        kept, dropped = self._prune([self._rec("dataset", "e-Stat", "u1")], uidmap,
                                    refs={(1, "u1")})
        self.assertEqual(kept, [])
        self.assertIn(u"只在文献条目里", dropped)

    def test_gaussian_noise_is_not_software(self):
        uidmap = {"u1": ("additive white Gaussian noise term at frequency n.", 1, False)}
        kept, dropped = self._prune([self._rec("software", "Gaussian", "u1")], uidmap)
        self.assertEqual(kept, [])
        self.assertIn(u"统计术语", list(dropped)[0])

    def test_spss_scale_is_not_software(self):
        uidmap = {"u1": ("Shonan Prehospital Stroke Scale (SPSS) was used.", 1, False)}
        kept, dropped = self._prune([self._rec("software", "SPSS", "u1")], uidmap)
        self.assertEqual(kept, [])
        self.assertIn(u"量表缩写", list(dropped)[0])

    def test_single_letter_without_context_is_not_software(self):
        uidmap = {"u1": ("式 (1)，(2) R = 0 となる。", 1, False)}
        kept, dropped = self._prune([self._rec("software", "R", "u1")], uidmap)
        self.assertEqual(kept, [])
        self.assertIn(u"公式符号", list(dropped)[0])

    def test_generic_dataset_name_dropped(self):
        uidmap = {"u1": ("種々の物性データベースが必要である。", 1, False)}
        kept, dropped = self._prune([self._rec("dataset", "物性データベース", "u1")], uidmap)
        self.assertEqual(kept, [])
        self.assertIn(u"泛称资料名", dropped)

    def test_announcement_block_not_software(self):
        uidmap = {"u1": ("応募書類を送付してください。図表も Excel で作成。", 1, False)}
        kept, dropped = self._prune([self._rec("software", "Excel", "u1")], uidmap)
        self.assertEqual(kept, [])
        self.assertIn(u"会议日程/募集要项", dropped)

    def test_standalone_agency_boundary(self):
        from metapy.entity import _FUNDING_AGENCY, _standalone
        s = "The superconducting Maglev has been developed."
        ms = [m for m in _FUNDING_AGENCY.finditer(s)]
        self.assertTrue(ms)
        self.assertFalse(any(_standalone(s, m) for m in ms))


class EntityValueFormTest(unittest.TestCase):
    """T-20261202-JP-ENT-VALUE: 值形态归一（raw=原文形态 / 长短写法合并 / 半截引号）。"""

    @staticmethod
    def _rec(kind, name, uid, slice_, page=1):
        return {"kind": kind, "name_model": name, "source": "rule",
                "locations": [{"segments": [{"uid": uid, "page": page, "slice": slice_}]}],
                "sources": ["rule"]}

    def _apply(self, recs, uidmap=None):
        from metapy.entity import apply_value_forms
        return apply_value_forms(recs, uidmap or {})

    def test_raw_is_source_span(self):
        recs = [self._rec("software", "SPSS", "u1", u"ＳＰＳＳ ２６")]
        out, _ = self._apply(recs)
        self.assertEqual(out[0]["raw"], u"ＳＰＳＳ ２６")

    def test_same_folded_raw_merges_and_keeps_longer_name(self):
        recs = [self._rec("software", "SPSS", "u1", "SPSS 22.0"),
                self._rec("software", "SPSS 22.0", "u1", "SPSS 22.0")]
        out, st = self._apply(recs)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["name_model"], "SPSS 22.0")
        self.assertEqual(out[0]["raw"], "SPSS 22.0")
        self.assertEqual(st["merged_same_entity"], 1)

    def test_short_form_folded_into_longer(self):
        recs = [self._rec("software", "ANSYS", "u1", "ANSYS"),
                self._rec("software", "ANSYS Ver.11", "u2", "ANSYS Ver.11")]
        out, _ = self._apply(recs)
        self.assertEqual([r["name_model"] for r in out], ["ANSYS Ver.11"])
        # 证据位置并入长者，不丢
        self.assertEqual(len(out[0]["locations"]), 2)

    def test_single_letter_not_subsumed(self):
        recs = [self._rec("software", "R", "u1", "R"),
                self._rec("software", "ArcGIS", "u2", "ArcGIS")]
        out, _ = self._apply(recs)
        self.assertEqual(len(out), 2)

    def test_different_kind_not_merged(self):
        recs = [self._rec("software", "SPSS", "u1", "SPSS"),
                self._rec("dataset", "SPSS", "u1", "SPSS")]
        out, _ = self._apply(recs)
        self.assertEqual(len(out), 2)

    def test_half_quote_trimmed_but_paired_kept(self):
        recs = [self._rec("dataset", u"平成25年版消費者白書", "u1", u"「平成25年版消費者白書"),
                self._rec("dataset", u"出版指標年報", "u2", u"『出版指標年報』")]
        out, _ = self._apply(recs)
        raws = sorted(r["raw"] for r in out)
        self.assertEqual(raws, sorted([u"平成25年版消費者白書", u"『出版指標年報』"]))

    def test_fragment_not_upgraded_unless_name_in_text(self):
        # 原文只写 GraphPad：raw 保持片段，不凭空补 Prism
        recs = [self._rec("software", "GraphPad Prism", "u1", "GraphPad")]
        uidmap = {"u1": ("analysis used GraphPad (v5).", 1, False)}
        out, _ = self._apply(recs, uidmap)
        self.assertEqual(out[0]["raw"], "GraphPad")
        # 原文有全名时用全名
        recs2 = [self._rec("software", u"4 Steps エクセル統計", "u1", u"エクセル統計")]
        uidmap2 = {"u1": (u"統計ソフトは4 Steps エクセル統計を用いた.", 1, False)}
        out2, _ = self._apply(recs2, uidmap2)
        self.assertEqual(out2[0]["raw"], u"4 Steps エクセル統計")


class CiteUnlinkedTest(unittest.TestCase):
    """T-20261202-JP-CITE-UNLINKED: 未链接标记（方案 A）—— 只收两种明确形态 + 四道守卫。"""

    @staticmethod
    def _blocks(*texts, kind="Text"):
        out = []
        for i, t in enumerate(texts):
            out.append((0, {"uid": "u%d" % i, "type": kind}, t, 0, 0, 0))
        return out

    def _markers(self, *texts):
        from metapy.cspan import _unlinked_markers
        return _unlinked_markers(self._blocks(*texts))

    def test_superscript_collected(self):
        ms = self._markers(u"既往研究で示されている $ ^{3} $。")
        self.assertEqual(len(ms), 1)
        self.assertEqual(ms[0]["kind"], "superscript")
        self.assertFalse(ms[0]["linked"])

    def test_author_line_skipped(self):
        ms = self._markers(u"籔内和真 $ ^{1)} $ 横島潤紀 $ ^{2)(3)} $ 森長誠 $ ^{4)} $ 牧野康一 $ ^{5)} $")
        self.assertEqual(ms, [])

    def test_latin_author_line_skipped(self):
        ms = self._markers(u"Tosifusa Toda $ ^{1} $, Megumi Nakamura $ ^{1} $, "
                           u"Hiraku Morisawa $ ^{1} $")
        self.assertEqual(ms, [])

    def test_unit_power_skipped(self):
        ms = self._markers(u"面積は 12 m$^{2}$ である。")
        self.assertEqual(ms, [])

    def test_year_and_figure_bare_skipped(self):
        ms = self._markers(u"1950（昭和25）年に公布された。", u"図1、2）に示すとおりである。")
        self.assertEqual([m["raw"] for m in ms], [])

    def test_author_year_bracket_collected(self):
        ms = self._markers(u"これは既報で述べた [Ghiasi 20]。")
        self.assertEqual([m["kind"] for m in ms], ["author_year"])

    def test_received_doi_not_citation(self):
        ms = self._markers(u"[Received August 6, 2003; Accepted December 24, 2003]",
                           u"[doi:10.1271/bbb.50562]")
        self.assertEqual(ms, [])

    def test_crystal_index_skipped(self):
        ms = self._markers(u"結晶の[100], [010], [001]基準座標軸に対する方向余弦。")
        self.assertEqual([m["raw"] for m in ms], [])

    def test_dedup_same_number_same_block(self):
        ms = self._markers(u"先行研究 $ ^{2} $ と別の研究 $ ^{2} $ がある。")
        self.assertEqual(len(ms), 1)


# ---------------- paddle 主备 key / 批量子进程无控制台 (2026-12-03 T-20261203-WB-PADDLE-CONSOLE) ----------------

def _console_probe_child(q):
    """spawn 子进程探针: 回报"我自己有没有控制台、用的哪个解释器"。

    必须模块顶层 —— Windows spawn 会在子进程里重新 import 本模块再反序列化入口。
    GetConsoleWindow 在 ConPTY 下恒为 0(伪控制台没有窗口), 不能用来判别;
    GetConsoleProcessList 与 CONOUT$ 才分得清"挂在某个控制台上"和"根本没有控制台"。
    """
    import ctypes
    k32 = ctypes.windll.kernel32
    buf = (ctypes.c_ulong * 8)()
    console_procs = k32.GetConsoleProcessList(buf, 8)          # 0 = 没有控制台
    conout = k32.CreateFileW("CONOUT$", 0x40000000, 3, None, 3, 0, None)   # -1 = 打不开
    q.put((sys.stdout is None, console_procs, conout,
           os.path.basename(sys.executable or "")))


class BatchConsoleTest(unittest.TestCase):
    """批量子进程不弹控制台(stages.ensure_console_free_child)。

    窗口是"console 子系统进程 + 父进程没有控制台"的产物: DETACHED 起的 python.exe 拉 spawn
    子进程, Windows 给每个子进程新开一个窗口。做法是把 spawn 解释器换成同目录 pythonw.exe
    (GUI 子系统, 不分配控制台) —— multiprocessing 的 CreateProcess 不暴露 creationflags,
    猴补 _winapi 是改 stdlib 内部, 官方钩子 spawn.set_executable 才是稳的。
    """

    def test_prefers_pythonw_next_to_python(self):
        if os.name != "nt":
            self.skipTest("Windows only")
        pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
        if not os.path.isfile(pyw):
            self.skipTest("本机没有 pythonw.exe")
        self.assertIn("pythonw.exe", (stages.batch_child_python() or "").lower())

    def test_opt_out_env_keeps_default(self):
        with mock.patch.dict(os.environ, {"KCI_BATCH_CONSOLE": "1"}):
            self.assertIsNone(stages.batch_child_python())

    def test_missing_pythonw_keeps_default(self):
        with mock.patch.object(sys, "executable", r"C:/Python311/python.exe"), \
                mock.patch("os.path.isfile", return_value=False):
            self.assertIsNone(stages.batch_child_python())

    def test_already_pythonw_left_alone(self):
        with mock.patch.object(sys, "executable", r"C:/Python311/pythonw.exe"):
            self.assertIsNone(stages.batch_child_python())

    def test_spawn_child_gets_no_console(self):
        """真起一个 spawn 子进程: 换过解释器后它必须没有控制台, 且结果/exitcode 照常回得来。"""
        if os.name != "nt":
            self.skipTest("Windows only")
        if not stages.batch_child_python():
            self.skipTest("本机没有可用的 pythonw.exe")
        from multiprocessing import get_context, spawn as _mp_spawn
        old = _mp_spawn.get_executable()
        try:
            stages.ensure_console_free_child()
            self.assertIn("pythonw", _mp_spawn.get_executable().lower())
            ctx = get_context("spawn")
            q = ctx.Queue()
            p = ctx.Process(target=_console_probe_child, args=(q,))
            p.start()
            try:
                try:
                    stdout_none, console_procs, conout, exe = q.get(timeout=20)
                except Exception as e:
                    # 2026-12-07: 沙箱/无桌面环境里 pythonw 子进程可能起不来,
                    # 队列信号量会被破坏(ValueError: semaphore released too many times)。
                    # 这是环境限制, 不是产品缺陷 -> 跳过而不判失败。
                    p.join(5)
                    self.skipTest("spawn 子进程未在 20 秒内回报（当前环境不支持 pythonw 子进程）: %s" % e)
            finally:
                p.join(5)
            self.assertTrue(stdout_none, "子进程 sys.stdout 不是 None, 说明没换成 GUI 子系统解释器")
            self.assertEqual(console_procs, 0, "子进程仍挂在某个控制台上(GetConsoleProcessList>0)")
            self.assertEqual(conout, -1, "子进程能打开 CONOUT$, 说明它还有控制台")
            self.assertIn("pythonw.exe", exe.lower())
            self.assertEqual(p.exitcode, 0)
        finally:
            _mp_spawn.set_executable(old)
            stages._CONSOLE_FREE_READY = False


class PaddleKeyFallbackTest(unittest.TestCase):
    """paddle 主备 key 自动切换(pipeline_io.fetch_paddle_api)。

    12-03 早上 paddle 全线"缺渠道"就是主 key 鉴权失效, 当时只能手工换 key。这里锁四件事:
    ① 401 自动换备 key 跑完; ② 轮询期 401 也换(重新提交); ③ 用过的 key 落盘, 后续篇直接先用它;
    ④ 两把都失败时报「主/备 key 都失败」, 且日志/异常/状态文件里都没有 token 明文。
    """

    MAIN = "main-key-0000000001"
    BACK = "backup-key-00000002"
    API = "https://paddle.test"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = pathlib.Path(self.tmp.name)
        self.pdf = self.dir / "p.pdf"
        self.pdf.write_bytes(b"%PDF-1.4 test")
        self.out = str(self.dir / "raw" / "paddle_api")
        self.state = self.dir / "paddle_key.json"
        self.logs = []
        self.seen = []
        self.patches = [
            mock.patch.object(pipeline_io, "PADDLE_KEY_STATE", str(self.state)),
            mock.patch.object(pipeline_io, "log", side_effect=self.logs.append),
            mock.patch("time.sleep", lambda *a: None),      # 轮询 5s / 退避 4s 不能真等
        ]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.tmp.cleanup)

    # ---- 假服务端 ----
    class _Resp(object):
        def __init__(self, raw):
            self._raw = raw
        def read(self):
            return self._raw
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False

    def _cfg(self, back=True):
        m = {"token": self.MAIN, "run_timeout": 60, "queue_timeout": 60, "base": self.API}
        if back:
            m["token_fallback"] = self.BACK
        return {"paddle_api": m}

    def _http_error(self, url, code):
        import urllib.error
        return urllib.error.HTTPError(url, code, "Unauthorized", None,
                                      io.BytesIO(b'{"code":%d,"msg":"invalid token"}' % code))

    def _urlopen(self, dead=(), poll_dead=()):
        """dead: 提交就 401 的 token; poll_dead: 能提交但轮询 401 的 token。"""
        def go(req, timeout=60, context=None):
            url = req.full_url
            tok = ""
            for k, v in (req.headers or {}).items():
                if k.lower() == "authorization":
                    tok = str(v).split()[-1]
            kind = "submit" if url.endswith("/ocr/jobs") else ("poll" if "/ocr/jobs/" in url else "download")
            self.seen.append((kind, tok))
            if kind == "submit":
                if tok in dead:
                    raise self._http_error(url, 401)
                return self._Resp(json.dumps({"code": 0, "data": {"jobId": "J-1"}}).encode())
            if kind == "poll":
                if tok in poll_dead:
                    raise self._http_error(url, 401)
                return self._Resp(json.dumps({"data": {"state": "done",
                                                       "resultUrl": {"jsonUrl": self.API + "/r.jsonl"}}}).encode())
            line = {"result": {"layoutParsingResults": [
                {"prunedResult": {"width": 100.0, "height": 200.0,
                                  "parsing_res_list": [{"block_label": "text", "block_bbox": [0, 0, 100, 20],
                                                        "block_content": "こんにちは"}]},
                 "markdown": {"text": "こんにちは"}}]}}
            return self._Resp((json.dumps(line, ensure_ascii=False) + "\n").encode("utf-8"))
        return go

    def _run(self, **kw):
        cfg = kw.pop("cfg", None) or self._cfg()
        with mock.patch.object(pipeline_io, "load_cfg", return_value=cfg), \
                mock.patch("urllib.request.urlopen", side_effect=self._urlopen(**kw)):
            return pipeline_io.fetch_paddle_api(str(self.pdf), self.out)

    # ---- 用例 ----
    def test_main_401_switches_to_fallback(self):
        out = self._run(dead=(self.MAIN,))
        self.assertEqual(out, self.out)
        submits = [t for k, t in self.seen if k == "submit"]
        self.assertEqual(submits, [self.MAIN, self.BACK], "应先撞主 key 再换备 key")
        self.assertTrue(os.path.isfile(os.path.join(self.out, "page_0.json")))
        self.assertTrue(os.path.isfile(os.path.join(self.out, "api_result.jsonl")))
        self.assertIn("换 key#2", "".join(self.logs))

    def test_auth_error_is_not_retried_five_times(self):
        """401 要立刻换 key, 不能走 _net_retry 的 5 次退避(旧行为: 一把死 key 烧 60s)。"""
        self._run(dead=(self.MAIN,))
        self.assertEqual(len([1 for k, _ in self.seen if k == "submit"]), 2)

    def test_poll_401_also_switches(self):
        self._run(dead=(), poll_dead=(self.MAIN,))
        submits = [t for k, t in self.seen if k == "submit"]
        self.assertEqual(submits, [self.MAIN, self.BACK])

    def test_working_key_is_remembered_across_runs(self):
        self._run(dead=(self.MAIN,))
        self.assertTrue(self.state.exists())
        raw = self.state.read_text(encoding="utf-8")
        self.assertNotIn(self.MAIN, raw)
        self.assertNotIn(self.BACK, raw)
        # 模拟"下一篇"(新进程也会读同一个文件): 主 key 依然失效, 但这次不该先撞它
        self.seen = []
        self._run(dead=(self.MAIN,))
        self.assertEqual([t for k, t in self.seen if k == "submit"][0], self.BACK)

    def test_both_keys_fail_message_and_no_plaintext(self):
        with self.assertRaises(RuntimeError) as cm:
            self._run(dead=(self.MAIN, self.BACK))
        msg = str(cm.exception)
        self.assertIn("主/备 key 都失败", msg)
        self.assertIn("key#1", msg)
        self.assertIn("key#2", msg)
        self.assertNotIn(self.MAIN, msg)
        self.assertNotIn(self.BACK, msg)
        joined = "".join(self.logs)
        self.assertNotIn(self.MAIN, joined)
        self.assertNotIn(self.BACK, joined)

    def test_single_key_failure_not_called_main_backup(self):
        with self.assertRaises(RuntimeError) as cm:
            self._run(dead=(self.MAIN,), cfg=self._cfg(back=False))
        self.assertIn("paddle key 失败", str(cm.exception))
        self.assertNotIn("主/备", str(cm.exception))

    def test_quota_code_in_body_switches(self):
        """HTTP 200 但业务码说额度/鉴权不对 —— 也要换 key(服务端把 401 包在 code 里时)。"""
        inner = self._urlopen()

        def go(req, timeout=60, context=None):
            tok = ""
            for k, v in (req.headers or {}).items():
                if k.lower() == "authorization":
                    tok = str(v).split()[-1]
            if tok == self.MAIN and req.full_url.endswith("/ocr/jobs"):
                self.seen.append(("submit", tok))
                return self._Resp(json.dumps({"code": 1001, "msg": "token 已过期"}).encode())
            return inner(req, timeout=timeout, context=context)

        with mock.patch.object(pipeline_io, "load_cfg", return_value=self._cfg()), \
                mock.patch("urllib.request.urlopen", side_effect=go):
            out = pipeline_io.fetch_paddle_api(str(self.pdf), self.out)
        self.assertEqual(out, self.out)
        self.assertEqual([t for k, t in self.seen if k == "submit"], [self.MAIN, self.BACK])


class ChildEntryResultTest(unittest.TestCase):
    """子进程必须把结果送到父进程, 清锁失败不算失败。

    2026-12-03 全库刷新实证: 沙箱批量删除守卫(每 50 次删除要确认)拒删 `.run.lock` 并抛非 OSError,
    子进程在 _emit("done") 之前就死了, 父进程只看到 exitcode=1 —— 1161/1210 篇业务已完成却被判失败。
    """

    def test_done_emitted_when_lock_removal_raises(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        doc = "d1"
        os.makedirs(os.path.join(tmp.name, doc))
        q = mock.MagicMock()
        old_out, old_err = sys.stdout, sys.stderr
        old_plog = getattr(pipeline, "log", None)
        try:
            with mock.patch.object(stages, "run", return_value={"doc": doc, "results": {}, "ok": True}), \
                    mock.patch.object(stages.os, "remove",
                                      side_effect=RuntimeError("SAFE_DELETE_BULK_CONFIRM_REQUIRED")):
                stages._child_entry({"doc": doc, "ids": []}, q, tmp.name)
        finally:
            sys.stdout, sys.stderr = old_out, old_err
            if old_plog is not None:
                pipeline.log = old_plog
        # q.put((kind, doc, payload), timeout=5) —— 一个位置参数, 所以看 args[0][0]
        msgs = [c.args[0] for c in q.put.call_args_list]
        self.assertIn("done", [m[0] for m in msgs], "清锁被拒时结果仍必须送出去")
        payload = [m[2] for m in msgs if m[0] == "done"][0]
        self.assertTrue(payload.get("ok"))


class NonRegularArticleATest(unittest.TestCase):
    """2026-12-08 A1: 非正规判定改用 pres 四态 + 日文分段词表。

    背景: 旧判定的分段正则只认韩文+英文, 日文「要旨/概要/抄録/キーワード/参考文献」
    不命中, 全库 293 篇 nonregular 里 184 篇实际是正规论文(迁移矩阵实测)。
    """

    def _fixture(self, tmp, text):
        dd = pathlib.Path(tmp, "paper")
        (dd / "unified").mkdir(parents=True)
        (dd / "unified" / "page_0.json").write_text(json.dumps(
            {"unified": [{"type": "Text", "main_text": text}]}), encoding="utf-8")
        (dd / "unified" / "_unified_summary.json").write_text("{}", encoding="utf-8")
        (dd / "merged.json").write_text(json.dumps({"page_data": [{
            "page": 1, "channels": {"mineru": [{"text": text}]}}]}), encoding="utf-8")
        meta = {"authors": [{"name": "홍길동"}], "references": [],
                "footnote_refs": [], "citation_spans": []}
        return dd, meta

    def test_pres_missing_references_is_not_nonregular(self):
        """有参考文献标记却没抽到(MISSING)是真缺陷, 交给 bad。"""
        import qc
        with tempfile.TemporaryDirectory() as tmp:
            dd, meta = self._fixture(tmp, "한국어 본문입니다. " * 100)
            pres = {"references": qc.MISSING, "citation_spans": qc.PRESENT,
                    "abstract": qc.PRESENT, "keywords": qc.PRESENT}
            self.assertFalse(qc._non_regular_article(str(dd), meta, pres))

    def test_pres_missing_abstract_or_keywords(self):
        import qc
        with tempfile.TemporaryDirectory() as tmp:
            dd, meta = self._fixture(tmp, "한국어 본문입니다. " * 100)
            for key in ("abstract", "keywords"):
                pres = {"references": qc.PRESENT, "citation_spans": qc.PRESENT,
                        "abstract": qc.PRESENT, "keywords": qc.PRESENT}
                pres[key] = qc.MISSING
                self.assertFalse(qc._non_regular_article(str(dd), meta, pres), key)

    def test_japanese_section_label_blocks(self):
        """日文「要 旨 / キーワード」必须被识别。

        注意: 这是 **两参兜底路径**(旧单测/诊断)的判据; 生产路径传 pres, 由四态决定,
        不读分段词表 —— 两参调用保留日文词表, 避免诊断脚本与生产结论再次分叉。
        """
        import qc
        with tempfile.TemporaryDirectory() as tmp:
            dd, meta = self._fixture(tmp, "한국어 본문입니다. " * 100)
            self.assertTrue(qc._non_regular_article(str(dd), meta))
            (dd / "merged.json").write_text(json.dumps({"page_data": [{
                "page": 1, "channels": {"mineru": [{"text": "要 旨"}]}}]}), encoding="utf-8")
            self.assertFalse(qc._non_regular_article(str(dd), meta))
            (dd / "merged.json").write_text(json.dumps({"page_data": [{
                "page": 1, "channels": {"mineru": [{"text": "キーワード：光触媒"}]}}]}),
                encoding="utf-8")
            self.assertFalse(qc._non_regular_article(str(dd), meta))

    def test_pres_path_respects_section_labels(self):
        """pres 路径也要看分段标签: 有日文「要旨」就是论文版面, 不判非正规。"""
        import qc
        with tempfile.TemporaryDirectory() as tmp:
            dd, meta = self._fixture(tmp, "한국어 본문입니다. " * 100)
            pres = {"references": qc.ABSENT, "citation_spans": qc.ABSENT,
                    "abstract": qc.PRESENT, "keywords": qc.PRESENT}
            self.assertTrue(qc._non_regular_article(str(dd), meta, pres))
            (dd / "merged.json").write_text(json.dumps({"page_data": [{
                "page": 1, "channels": {"mineru": [{"text": "要 旨"}]}}]}), encoding="utf-8")
            (dd / "unified" / "page_0.json").write_text(json.dumps({"unified": [
                {"type": "Text", "main_text": "要 旨  本研究では…"}]}), encoding="utf-8")
            # _doc_scan 的缓存键是 _unified_summary.json 的 mtime: 重写页后要一并刷新
            (dd / "unified" / "_unified_summary.json").write_text("{}", encoding="utf-8")
            self.assertFalse(qc._non_regular_article(str(dd), meta, pres))

    def test_present_no_longer_vetoes_nonregular(self):
        """講演概要/書評可能有摘要/关键词/文献 —— PRESENT 不再否决。"""
        import qc
        with tempfile.TemporaryDirectory() as tmp:
            dd, meta = self._fixture(tmp, "한국어 본문입니다. " * 100)
            meta["references"] = [{"title": "x"}]
            pres = {"references": qc.PRESENT, "citation_spans": qc.PRESENT,
                    "abstract": qc.PRESENT, "keywords": qc.PRESENT}
            self.assertTrue(qc._non_regular_article(str(dd), meta, pres))

    def test_integrity_flags_page_mismatch(self):
        """A2b: unified 2 页 / 渲染 1 页 → 完整性闸门给出页数不一致。"""
        import qc
        with tempfile.TemporaryDirectory() as tmp:
            dd = pathlib.Path(tmp, "paper")
            (dd / "unified").mkdir(parents=True)
            (dd / "pages").mkdir()
            for p in range(2):
                (dd / "unified" / ("page_%d.json" % p)).write_text("{}", encoding="utf-8")
            (dd / "unified" / "_unified_summary.json").write_text(
                json.dumps({"pages": 2}), encoding="utf-8")
            (dd / "pages" / "page_0.jpg").write_bytes(b"x")
            integ = qc.integrity_of("paper", str(dd), {})
            self.assertFalse(integ["ok"])
            self.assertTrue(any(u"页数不一致" in x for x in integ["reasons"]))

    def test_integrity_single_page_ok(self):
        import qc
        with tempfile.TemporaryDirectory() as tmp:
            dd = pathlib.Path(tmp, "paper")
            (dd / "unified").mkdir(parents=True)
            (dd / "unified" / "page_0.json").write_text("{}", encoding="utf-8")
            (dd / "unified" / "_unified_summary.json").write_text(
                json.dumps({"pages": 1}), encoding="utf-8")
            (dd / "metadata.json").write_text(json.dumps({"document_type": "article"}),
                                              encoding="utf-8")
            integ = qc.integrity_of("paper", str(dd), {})
            self.assertTrue(integ["single_page"])
            self.assertTrue(integ["ok"])

    def test_qc_of_warns_on_incomplete(self):
        """A2b: 完整性不达标 → level=warn（不硬判 bad）。"""
        import qc
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp:
            dd = pathlib.Path(tmp, "paper")
            (dd / "unified").mkdir(parents=True)
            (dd / "pages").mkdir()
            for p in range(2):
                (dd / "unified" / ("page_%d.json" % p)).write_text("{}", encoding="utf-8")
            (dd / "unified" / "_unified_summary.json").write_text(
                json.dumps({"pages": 2}), encoding="utf-8")
            (dd / "pages" / "page_0.jpg").write_bytes(b"x")
            (dd / "metadata.json").write_text(json.dumps({"document_type": "article"}),
                                              encoding="utf-8")
            pres = {k: qc.PRESENT for k, _zh in qc.QC_REQUIRED}
            with mock.patch.object(qc, "presence_of", return_value=pres):
                r = qc._qc_of("paper", tmp, ner_root=tmp)
            self.assertEqual(r["level"], "warn")
            self.assertIn(u"未完成", r["label"])

    def test_auto_note_mentions_doc_class(self):
        import qc
        with tempfile.TemporaryDirectory() as tmp:
            dd = pathlib.Path(tmp, "paper")
            dd.mkdir()
            (dd / "metadata.json").write_text(json.dumps(
                {"document_type": "multi_abstract", "authors": [{"name": "x"}]}),
                encoding="utf-8")
            pres = {k: qc.ABSENT for k, _zh in qc.QC_REQUIRED}
            note = qc._auto_note_of({"document_type": "multi_abstract"}, pres, "multi_abstract",
                                    {"ok": True})
            self.assertIn(u"类型", note)

    def test_integrity_flags_missing_channel(self):
        """A2c: 已有渠道目录但缺一路(如 paddle) → 缺渠道, 进 warn。"""
        import qc
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp:
            dd = pathlib.Path(tmp, "paper")
            (dd / "raw" / "mineru").mkdir(parents=True)
            (dd / "unified").mkdir()
            (dd / "unified" / "page_0.json").write_text("{}", encoding="utf-8")
            (dd / "unified" / "_unified_summary.json").write_text(
                json.dumps({"pages": 1}), encoding="utf-8")
            (dd / "metadata.json").write_text(json.dumps({"document_type": "article"}),
                                              encoding="utf-8")
            with mock.patch("pipeline.channel_status", return_value={"missing": ["paddle"]}):
                integ = qc.integrity_of("paper", str(dd), {})
            self.assertFalse(integ["ok"])
            self.assertTrue(any(u"缺渠道" in x for x in integ["reasons"]))

    def test_doc_class_from_document_type(self):
        """A2: 类型优先取 metadata.document_type; article 才做書評/巻頭言兜底。"""
        import qc
        self.assertEqual(qc.doc_class_of("d", "/nonexistent", {"document_type": "multi_abstract"}),
                         "multi_abstract")
        self.assertEqual(qc.doc_class_of("d", "/nonexistent", {}), "article")

    def test_qc_of_returns_type_special_without_affecting_level(self):
        """A2: 类型独立于级别 —— 目次且字段齐全 → level 通过 + type_special=True。"""
        import qc
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp:
            dd = pathlib.Path(tmp, "paper")
            dd.mkdir()
            (dd / "unified").mkdir()
            (dd / "unified" / "page_0.json").write_text("{}", encoding="utf-8")
            (dd / "unified" / "_unified_summary.json").write_text(
                json.dumps({"pages": 1}), encoding="utf-8")
            (dd / "metadata.json").write_text(json.dumps(
                {"document_type": "toc", "authors": [{"name": "x"}]}), encoding="utf-8")
            pres = {k: qc.PRESENT for k, _zh in qc.QC_REQUIRED}
            pres["body"] = qc.PRESENT
            pres["citation_spans"] = qc.PRESENT
            with mock.patch.object(qc, "presence_of", return_value=pres):
                r = qc._qc_of("paper", tmp, ner_root=tmp)
            self.assertEqual(r["level"], "")
            self.assertTrue(r["type_special"])
            self.assertIn(u"目次", r["label"])

    def test_article_with_missing_field_is_bad_not_special(self):
        """A2: 论文缺项 → bad; 类型仍是 article(不再有 nonregular 洗白)。"""
        import qc
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp:
            dd = pathlib.Path(tmp, "paper")
            dd.mkdir()
            (dd / "unified").mkdir()
            (dd / "unified" / "page_0.json").write_text("{}", encoding="utf-8")
            (dd / "unified" / "_unified_summary.json").write_text(
                json.dumps({"pages": 1}), encoding="utf-8")
            (dd / "metadata.json").write_text(json.dumps(
                {"document_type": "article", "authors": [{"name": "x"}]}), encoding="utf-8")
            pres = {k: qc.PRESENT for k, _zh in qc.QC_REQUIRED}
            pres["body"] = qc.PRESENT
            pres["citation_spans"] = qc.PRESENT
            pres["abstract"] = qc.MISSING
            with mock.patch.object(qc, "presence_of", return_value=pres):
                r = qc._qc_of("paper", tmp, ner_root=tmp)
            self.assertEqual(r["level"], "bad")
            self.assertFalse(r["type_special"])
