#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-20261130-JP-METRICS 的单元测试: 快照口径不能悄悄漂移。

只测纯函数 compute()/has_volume_proof(), 不读真实语料, 因此可离线跑。
"""
import unittest

from coordination.eval import jp_metrics_snapshot as M


def meta(**kw):
    """构造一条 metadata: 标量字段自动包成 {"value": ...}。"""
    scalars = ("title", "journal", "journal_en", "year", "volume", "issue", "pages", "abstract")
    out = {"authors": [], "affiliations": [], "references": [], "funding": [],
           "software": [], "datasets": [], "keywords": [], "keywords_auto": [],
           "citation_spans": [], "footnote_refs": [], "body": ""}
    for k, v in kw.items():
        out[k] = {"value": v} if k in scalars else v
    return out


class VolumeIsIssueTest(unittest.TestCase):
    """把期当卷: volume == 目录名里的期号, 且 != 目录名里的卷号。"""

    def test_counts_issue_as_volume(self):
        res = M.compute([("00001_abc_42_3_42_x", meta(volume="3", issue="3"), "")])
        b = res["bugs"]["volume_is_issue"]
        self.assertEqual((b["docs"], b["denom"], b["rate"]), (1, 1, 1.0))

    def test_correct_volume_not_counted(self):
        res = M.compute([("00001_abc_42_3_42_x", meta(volume="42", issue="3"), "")])
        self.assertEqual(res["bugs"]["volume_is_issue"]["docs"], 0)

    def test_tongkan_issue_equals_volume_not_counted(self):
        # 通巻刊: 目录名 vol==issue(如 _6_6_), 值等于两者都不算"把期当卷"
        res = M.compute([("00001_abc_6_6_6_x", meta(volume="6", issue="6"), "")])
        self.assertEqual(res["bugs"]["volume_is_issue"]["docs"], 0)

    def test_empty_volume_not_counted_here(self):
        # 空卷是「缺卷」的账, 不能混进「把期当卷」
        res = M.compute([("00001_abc_42_3_42_x", meta(volume="", issue="3"), "")])
        self.assertEqual(res["bugs"]["volume_is_issue"]["docs"], 0)
        self.assertEqual(res["bugs"]["missing_volume"]["docs"], 1)

    def test_unparseable_doc_name_excluded_from_denominator(self):
        res = M.compute([("9_1", meta(volume="1", issue="1"), ""),
                         ("00001_abc_42_3_42_x", meta(volume="42", issue="3"), "")])
        self.assertEqual(res["bugs"]["volume_is_issue"]["denom"], 1)

    def test_residue_and_proof_subcounts(self):
        items = [("00001_abc_42_3_42_x", meta(volume="3", issue="3",
                                              journal=u"日本消化器病学会雑誌 42巻"),
                  u"\u65e5\u672c\u6d88\u5316\u5668\u75c5\u5b66\u4f1a\u96d1\u8a8c 42\u5dfb")]
        b = M.compute(items)["bugs"]["volume_is_issue"]
        self.assertEqual((b["journal_residue"], b["journal_residue_tail"], b["source_proven"]),
                         (1, 1, 1))


class VolumeProofTest(unittest.TestCase):
    """原文可证: 严格三条字面判定, 与工单 §0.1 一致。"""

    def test_three_literal_forms(self):
        self.assertTrue(M.has_volume_proof(u"第42巻 第3号", "42"))
        self.assertTrue(M.has_volume_proof(u"第 42 巻", "42"))
        self.assertTrue(M.has_volume_proof("Vol. 42, No. 3", "42"))

    def test_no_false_positive_on_issue_or_year(self):
        self.assertFalse(M.has_volume_proof(u"第3号 2015年", "42"))
        self.assertFalse(M.has_volume_proof("", "42"))

    def test_vol_without_space_is_not_proof(self):
        # 工单口径只认 'Vol. N'; 放宽成 Vol.N 会让基线 73 变 74, 故明确钉住
        self.assertFalse(M.has_volume_proof("VOL.42", "42"))


class PagesTest(unittest.TestCase):

    def test_year_span_rejected(self):
        res = M.compute([("00001_abc_42_3_42_x", meta(pages="2015-2016"), "")])
        self.assertEqual(res["bugs"]["pages_year_span"]["docs"], 1)

    def test_normal_page_range_ok(self):
        res = M.compute([("00001_abc_42_3_42_x", meta(pages="1245-1253"), "")])
        self.assertEqual(res["bugs"]["pages_year_span"]["docs"], 0)

    def test_year_span_with_spaces(self):
        res = M.compute([("00001_abc_42_3_42_x", meta(pages="2015 - 2016"), "")])
        self.assertEqual(res["bugs"]["pages_year_span"]["docs"], 1)


class EmptySemanticsTest(unittest.TestCase):
    """空值判定: 列表看长度, dict 看 value, 正文看 strip。"""

    def test_blank_string_is_empty(self):
        res = M.compute([("d", meta(title="   ", volume="", issue=""), "")])
        self.assertEqual(res["classes"][u"标题"]["empty"], 1)
        self.assertEqual(res["classes"][u"卷"]["empty"], 1)

    def test_list_field(self):
        res = M.compute([("d", meta(authors=[{"name": "x"}]), "")])
        self.assertEqual(res["classes"][u"作者"]["nonempty"], 1)

    def test_citation_or_footnote(self):
        one = M.compute([("d", meta(citation_spans=[{"page": 0}]), "")])
        self.assertEqual(one["classes"][u"引文句/脚注"]["nonempty"], 1)
        two = M.compute([("d", meta(footnote_refs=[{"page": 0}]), "")])
        self.assertEqual(two["classes"][u"引文句/脚注"]["nonempty"], 1)
        none = M.compute([("d", meta(), "")])
        self.assertEqual(none["classes"][u"引文句/脚注"]["empty"], 1)
        self.assertEqual(none["bugs"]["cite_foot_both_empty"]["docs"], 1)


class AuthorAndKeywordTest(unittest.TestCase):

    def test_author_empty_but_body_not_empty(self):
        res = M.compute([("d", meta(body="hello"), ""), ("e", meta(body="  "), "")])
        self.assertEqual(res["bugs"]["authors_empty_body"]["docs"], 1)

    def test_keywords_empty_but_auto_present(self):
        res = M.compute([("d", meta(keywords_auto=["a", "b"]), ""),
                         ("e", meta(keywords=["a"], keywords_auto=["a"]), "")])
        self.assertEqual(res["bugs"]["keywords_empty_auto"]["docs"], 1)


class ShapeTest(unittest.TestCase):
    """产物形状: 16 类齐、bug 键齐、纯函数可重复。"""

    def test_sixteen_classes(self):
        res = M.compute([])
        self.assertEqual(len(res["classes"]), 16)
        self.assertEqual(list(res["classes"]), [c[0] for c in M.CLASSES])

    def test_bug_keys(self):
        keys = set(M.compute([])["bugs"])
        for k in ("volume_is_issue", "missing_volume_or_issue", "missing_volume",
                  "missing_issue", "pages_year_span", "authors_empty_body",
                  "cite_foot_both_empty", "citation_nonempty", "footnote_nonempty",
                  "keywords_empty_auto"):
            self.assertIn(k, keys)

    def test_deterministic(self):
        items = [("00001_abc_42_3_42_x", meta(volume="3", issue="3", pages="2015-2016"), ""),
                 ("00002_def_7_2_7_y", meta(volume="7", issue="2"), "")]
        self.assertEqual(M.compute(items), M.compute(items))

    def test_empty_corpus_no_crash(self):
        res = M.compute([])
        self.assertEqual(res["n_docs"], 0)
        self.assertEqual(res["bugs"]["volume_is_issue"]["rate"], 0.0)


class CorpusRegressionTest(unittest.TestCase):
    """真实语料上的防退化区间断言(工单 METRICS 验收第 3 条)。

    只设"上限", 不锁定具体值 —— 分母还在增长, 锁死数字会天天红。
    阈值取值比 16:32 基线(9.48% / 1.21% / 47.44%)宽出一倍以上, 只用来拦
    "规则改坏了"这种量级的漂移, 不是验收口径。
    """

    @classmethod
    def setUpClass(cls):
        import os
        if not os.path.isdir(os.path.join(M.ROOT, "out")):
            raise unittest.SkipTest("无 out/ 语料, 跳过")
        cls.res = M.collect(M.ROOT, "test")

    def test_corpus_present(self):
        self.assertGreater(self.res["n_docs"], 1000)

    def test_volume_is_issue_not_worse(self):
        b = self.res["bugs"]["volume_is_issue"]
        self.assertLessEqual(b["rate"], 0.15, u"把期当卷比例异常升高: %r" % b)

    def test_pages_year_span_not_worse(self):
        self.assertLessEqual(self.res["bugs"]["pages_year_span"]["rate"], 0.05)

    def test_cite_both_empty_not_worse(self):
        self.assertLessEqual(self.res["bugs"]["cite_foot_both_empty"]["rate"], 0.65)

    def test_class_rates_sane(self):
        cls = self.res["classes"]
        for label in (u"标题", u"期刊", u"页码"):
            self.assertGreater(cls[label]["rate"], 0.5, label)


if __name__ == "__main__":
    unittest.main()
