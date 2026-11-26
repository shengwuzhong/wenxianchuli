# -*- coding: utf-8 -*-
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

import field_audit as fa
import workbench_state as wb


class FieldAuditTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="field_audit_")
        self.z = wb.Zone(
            "T", "测试区", self.root,
            os.path.join(self.root, "uploads"),
            os.path.join(self.root, "out"),
            os.path.join(self.root, "archive"),
            os.path.join(self.root, "gui_runs.jsonl"),
            os.path.join(self.root, "prefs.json"),
            os.path.join(self.root, ".workbench", "state.db"),
            os.path.join(self.root, "out_llm_trial"),
        ).ensure()
        self.doc = "d1"
        self.dd = os.path.join(self.z.out, self.doc)
        os.makedirs(self.dd)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def _write(self, name, obj):
        fp = os.path.join(self.dd, name)
        with open(fp, "w", encoding="utf-8") as fh:
            json.dump(obj, fh, ensure_ascii=False)

    def _meta(self):
        return {
            "title": {"value": "题名", "confidence": {"level": "high", "source": "vertical"}},
            "authors": [{"name": "作者甲"}, {"name": "作者乙"}],
            "journal": {"value": "某刊", "confidence": {"level": "high"}},
            "year": {"value": None, "confidence": {"level": "low"}},
            "volume": {"value": "12"},
            "issue": {"value": None, "confidence": {"source": "volume_only"}},
            "pages": {"value": "1-10"},
            "keywords": ["关键词"],
            "abstract": {"value": None},
            "affiliations": [],
            "references": [],
            "reference_candidates": [{"title": "候选"}],
            "citation_spans": [],
            "footnote_refs": [],
            "citation_resolve": {"total": 0, "unresolved": 0},
            "footnote_ref_validation": {"applicability": {"status": "none", "reason": "无脚注"}},
        }

    def test_sixteen_fields_and_statuses(self):
        self._write("metadata.json", self._meta())
        rows = fa.field_statuses(self.doc, self.z)
        self.assertEqual(16, len(rows))
        by = {r["id"]: r for r in rows}
        self.assertEqual("present", by["title"]["status"])
        self.assertEqual("present", by["authors"]["status"])
        self.assertEqual("not_checked", by["year"]["status"])
        self.assertEqual("not_applicable", by["issue"]["status"])
        self.assertEqual("uncertain", by["references"]["status"])
        self.assertEqual("not_checked", by["body"]["status"])
        self.assertEqual("not_checked", by["abstract"]["status"])
        # 空列表不是缺失证据；没有元数据审计时仍为未查
        self.assertEqual("not_checked", by["datasets"]["status"])
        self.assertEqual(16, len({r["id"] for r in rows}))

    def test_non_article_title_not_applicable(self):
        m = self._meta()
        m["title"] = {"value": None}
        m["document_type"] = "cover"
        m["quality"] = {"flags": ["title_not_applicable"]}
        self._write("metadata.json", m)
        by = {r["id"]: r for r in fa.field_statuses(self.doc, self.z)}
        self.assertEqual("not_applicable", by["title"]["status"])
        self.assertEqual("文档类型 cover，无单篇题名，不是漏抽", by["title"]["reason"])
        self.assertFalse(by["title"]["needs_audit"])

    def test_missing_metadata(self):
        rows = fa.field_statuses(self.doc, self.z)
        self.assertEqual(16, len(rows))
        by = {r["id"]: r for r in rows}
        self.assertEqual("extraction_failed", by["title"]["status"])
        self.assertEqual("not_checked", by["body"]["status"])
        self.assertEqual("not_checked", by["funding"]["status"])

    def test_entities_absent_confirmed_and_failed(self):
        self._write("metadata.json", self._meta())
        nd = os.path.join(self.z.ner, "fds_extract", "ner_lite", self.doc)
        os.makedirs(nd)
        with open(os.path.join(nd, "ner_lite.json"), "w", encoding="utf-8") as fh:
            json.dump({"records": [{"kind": "dataset", "name_model": "数据集A"}]}, fh,
                      ensure_ascii=False)
        udir = os.path.join(self.dd, "unified")
        os.makedirs(udir, exist_ok=True)
        with open(os.path.join(udir, "page_1.json"), "w", encoding="utf-8") as fh:
            json.dump({"unified": []}, fh)
        from metapy.entity import input_fingerprint
        fingerprint, pages = input_fingerprint(self.doc, self.z.out)
        with open(os.path.join(nd, "ner_lite_audit.json"), "w", encoding="utf-8") as fh:
            json.dump({"counts": {"blocks": 1, "batches": 1, "errors_network": 0,
                                  "dropped_parse_fail": 0, "dropped_anchor_miss": 0},
                       "llm_completed": True, "extraction_mode": "rules+llm",
                       "provenance": {"unified_sha256": fingerprint,
                                      "unified_pages": pages}}, fh)
        by = {r["id"]: r for r in fa.field_statuses(self.doc, self.z)}
        self.assertEqual("present", by["datasets"]["status"])
        self.assertEqual("数据集A", by["datasets"]["value"])
        self.assertEqual("absent_confirmed", by["funding"]["status"])
        self.assertTrue(by["funding"]["negative"]["method"])

        with open(os.path.join(nd, "ner_lite_audit.json"), encoding="utf-8") as fh:
            failed_audit = json.load(fh)
        failed_audit["counts"]["errors_network"] = 2
        failed_audit["llm_completed"] = False
        with open(os.path.join(nd, "ner_lite_audit.json"), "w", encoding="utf-8") as fh:
            json.dump(failed_audit, fh)
        by = {r["id"]: r for r in fa.field_statuses(self.doc, self.z)}
        self.assertEqual("extraction_failed", by["funding"]["status"])

    def test_summary(self):
        self._write("metadata.json", self._meta())
        s = fa.summary(self.doc, self.z)
        self.assertEqual(16, s["total"])
        self.assertEqual(5, s["core_total"])
        self.assertGreaterEqual(s["needs_audit"], 1)

    def test_entity_stage_merges_rule_and_llm_to_one_product(self):
        import stages
        from metapy import entity
        self.assertIn("entity", stages.META_IDS)
        self.assertLess(stages.ORDER.index("entity"), stages.ORDER.index("normalize"))
        self._write("metadata.json", self._meta())
        udir = os.path.join(self.dd, "unified")
        os.makedirs(udir, exist_ok=True)
        with open(os.path.join(udir, "page_1.json"), "w", encoding="utf-8") as fh:
            json.dump({"unified": []}, fh)
        block = {"uid": "u1", "page": 1, "type": "Text", "box": [0, 0, 100, 20],
                 "text": "統計解析にはSPSS 26.0を用いた。"}
        with mock.patch.object(entity, "load_body_blocks", return_value=[block]), \
                mock.patch.object(entity, "_build_body", return_value="本文"):
            entity.entity_doc(self.doc, self.z.out, ner_root=self.z.ner)
            st = wb.entity_statuses(self.doc, self.z)
            self.assertEqual("present", st["software"]["status"])
            self.assertEqual("not_checked", st["funding"]["status"])
            llm_product = {"doc": self.doc, "records": [
                {"kind": "dataset", "name_model": "GenBank", "locations": []}]}
            llm_audit = {"doc": self.doc, "model": "mock", "nominations": [],
                         "counts": {"blocks": 1, "batches": 1, "nominations": 0,
                                    "admitted": 0, "dropped_anchor_miss": 0,
                                    "dropped_parse_fail": 0, "errors_network": 0}}
            entity.entity_doc(self.doc, self.z.out, ner_root=self.z.ner,
                              llm_product=llm_product, llm_audit=llm_audit)
        product_fp, audit_fp = wb.entity_paths(self.doc, self.z)
        with open(product_fp, encoding="utf-8") as fh:
            product = json.load(fh)
        with open(audit_fp, encoding="utf-8") as fh:
            audit = json.load(fh)
        with open(os.path.join(self.dd, "metadata.json"), encoding="utf-8") as fh:
            metadata = json.load(fh)
        names = {(r["kind"], r["name_model"]) for r in product["records"]}
        self.assertEqual({("software", "SPSS"), ("dataset", "GenBank")}, names)
        self.assertEqual({("software", "SPSS"), ("dataset", "GenBank")},
                         {(r["kind"], r["name_model"]) for k in ("software", "datasets")
                          for r in metadata[k]})
        self.assertTrue(audit["llm_completed"])
        self.assertEqual("mock", audit["provenance"]["model"])
        self.assertTrue(audit["provenance"]["unified_sha256"])
        self.assertTrue(audit["provenance"]["source_commit"])
        rows = {r["id"]: r for r in fa.field_statuses(self.doc, self.z)}
        self.assertEqual("GenBank", rows["datasets"]["value"])
        self.assertEqual("SPSS", rows["software"]["value"])
        self.assertEqual("absent_confirmed", rows["funding"]["status"])
        with mock.patch.dict(os.environ, {"KCI_LLM_KEY": "", "KCI_ZJLAB_KEY": ""}):
            ctx = {"doc": self.doc, "out_root": self.z.out, "log": lambda _s: None}
            stages._st_ner(ctx)
        self.assertEqual("not_checked", ctx["ner_status"])
    def test_p1_entity_boundaries_and_normalization(self):
        from metapy import entity
        block = {"uid": "u1", "page": 1, "type": "Text", "in_ref": False}
        sentence = "本研究は科研費(JP18H05224)と科研費(22J21462)の助成を受けた。"
        grants = entity._dedup(entity._extract_funding([dict(block, text=sentence)]))
        self.assertEqual({"JP18H05224", "22J21462"}, {g["grant_no"] for g in grants})
        self.assertTrue(all(g["name"] in sentence and all(
            loc["evidence_span"] in sentence for loc in g["locations"]) for g in grants))
        software = entity._dedup(entity._extract_software([
            dict(block, text="SPSS 26とSPSS 27を用い、NumPy 2とPython 3も使用した。")]))
        self.assertEqual({("SPSS", "26"), ("SPSS", "27")},
                         {(s["name"], s["version"]) for s in software if s["name"] == "SPSS"})
        self.assertIn("NumPy", {s["name"] for s in software})
        datasets = entity._extract_datasets([dict(block, text="ICD-10、DSM-5、CiNii、NDL Searchを参照した。")])
        self.assertEqual([], datasets)
        merged = entity._merge_records([], [
            {"kind": "software", "name_model": "Slice Omatic", "locations": []},
            {"kind": "software", "name_model": "sliceomatic", "locations": []},
            {"kind": "software", "name_model": "SPSS", "version": "26", "locations": []},
            {"kind": "software", "name_model": "SPSS", "version": "27", "locations": []},
            {"kind": "software", "name_model": "AMOS", "annotations": ["mention_in_biblio_footnote"],
             "locations": []},
        ])
        self.assertEqual({("Slice Omatic", None), ("SPSS", "26"), ("SPSS", "27")},
                         {(r["name_model"], r.get("version")) for r in merged})


if __name__ == "__main__":
    unittest.main()
