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
        self.assertEqual((b["journal_residue_in_bug_block"],
                          b["journal_residue_in_bug_block_tail"],
                          b["source_proven"]),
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
        self.assertEqual(res["bugs"]["pages_year_span"]["docs_net"], 1)

    def test_normal_page_range_ok(self):
        res = M.compute([("00001_abc_42_3_42_x", meta(pages="1245-1253"), "")])
        self.assertEqual(res["bugs"]["pages_year_span"]["docs"], 0)

    def test_year_span_with_spaces(self):
        res = M.compute([("00001_abc_42_3_42_x", meta(pages="2015 - 2016"), "")])
        self.assertEqual(res["bugs"]["pages_year_span"]["docs"], 1)

    def test_provable_year_span_is_deducted(self):
        # 2026-12-01[METRICS-FIX] 真页码落在年份区间(化学/材料/年会予稿集):
        # 文件名首页码 2036 == derived.first 且 offset 2 页同票 -> 从净口径扣掉
        der = {"first": 2036, "last": 2037, "offset": 2036, "support": 2}
        items = [("00485_gee_53_8_53_8_2036", meta(pages="2036-2037"), "", der),
                 ("00001_abc_42_3_42_x", meta(pages="2015-2016"), "", None)]
        b = M.compute(items)["bugs"]["pages_year_span"]
        self.assertEqual((b["docs"], b["source_proven"], b["docs_net"]), (2, 1, 1))

    def test_provable_needs_both_evidence(self):
        # 只有文件名一致、offset 单页支持 -> 不算可证(与 JP-PAGES-2 R-单页闸同口径)
        one_page = {"first": 2036, "last": 2037, "offset": 2036, "support": 1}
        self.assertFalse(M.pages_provable("00485_gee_53_8_53_8_2036", one_page))
        # 文件名首页码对不上 -> 不算可证
        mismatch = {"first": 2040, "last": 2041, "offset": 2040, "support": 3}
        self.assertFalse(M.pages_provable("00485_gee_53_8_53_8_2036", mismatch))
        # 无 pages_derived -> 不算可证
        self.assertFalse(M.pages_provable("00485_gee_53_8_53_8_2036", None))


class JournalResidueTest(unittest.TestCase):
    """2026-12-01[METRICS-FIX] 块内残留与全库残留分开记, 别把 0/4 当成「全库没有」。"""

    def test_in_bug_block_and_global_are_separate(self):
        items = [
            # 把期当卷且刊名残留卷号 -> 两个口径都算
            ("00001_abc_42_3_42_x", meta(volume="3", issue="3",
                                         journal=u"日本消化器病学会雑誌 42巻"), ""),
            # 卷号正常但刊名仍残留 N巻 -> 只进全库口径
            ("00002_def_7_2_7_y", meta(volume="7", issue="2",
                                       journal=u"地盤工学会誌 55巻"), ""),
        ]
        b = M.compute(items)["bugs"]
        self.assertEqual(b["volume_is_issue"]["journal_residue_in_bug_block"], 1)
        self.assertEqual(b["journal_vol_residue"]["docs"], 2)
        self.assertEqual(b["journal_vol_residue"]["docs_tail"], 2)
        self.assertEqual(b["journal_vol_residue"]["denom"], 2)

    def test_clean_journal_not_counted(self):
        res = M.compute([("00001_abc_42_3_42_x", meta(journal=u"日本消化器病学会雑誌"), "")])
        self.assertEqual(res["bugs"]["journal_vol_residue"]["docs"], 0)


class GuardTest(unittest.TestCase):
    """2026-12-01[METRICS-FIX] 防退化断言改「绝对上限 + 相对基线」双判。

    工单验收: 回退到 volume_is_issue 9.48% 时必须红。
    """

    def test_revert_to_9_48_percent_is_red(self):
        bad = M.guard_fail("volume_is_issue", 0.0948)
        self.assertTrue(bad, u"回退到 9.48% 必须报红")
        self.assertIn(u"绝对上限", bad[0])

    def test_current_value_is_green(self):
        self.assertEqual(M.guard_fail("volume_is_issue", 0.0029), [])
        self.assertEqual(M.guard_fail("cite_foot_both_empty", 0.4271), [])

    def test_relative_ceiling_catches_slow_drift(self):
        # 0.012 低于绝对上限 0.02 -> 只靠绝对上限会漏; 相对上限 0.0029×3=0.0087 把它抓住
        bad = M.guard_fail("volume_is_issue", 0.012)
        self.assertFalse(any(u"绝对上限" in x for x in bad))
        self.assertTrue(any(u"相对上限" in x for x in bad))

    def test_cite_revert_to_47_44_is_red(self):
        self.assertTrue(M.guard_fail("cite_foot_both_empty", 0.4744))

    def test_pages_net_zero_uses_absolute_cap(self):
        self.assertEqual(M.guard_fail("pages_year_span", 0.0), [])
        self.assertTrue(M.guard_fail("pages_year_span", 0.02))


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
        for k in ("volume_is_issue", "journal_vol_residue", "missing_volume_or_issue",
                  "missing_volume", "missing_issue", "pages_year_span",
                  "authors_empty_body", "cite_foot_both_empty", "citation_nonempty",
                  "footnote_nonempty", "keywords_empty_auto"):
            self.assertIn(k, keys)
        # 旧键名必须消失: 它只在 bug 块内统计, 名字容易被读成全库口径
        self.assertNotIn("journal_residue", M.compute([])["bugs"]["volume_is_issue"])

    def test_deterministic(self):
        items = [("00001_abc_42_3_42_x", meta(volume="3", issue="3", pages="2015-2016"), ""),
                 ("00002_def_7_2_7_y", meta(volume="7", issue="2"), "")]
        self.assertEqual(M.compute(items), M.compute(items))

    def test_empty_corpus_no_crash(self):
        res = M.compute([])
        self.assertEqual(res["n_docs"], 0)
        self.assertEqual(res["bugs"]["volume_is_issue"]["rate"], 0.0)


class CorpusRegressionTest(unittest.TestCase):
    """真实语料上的防退化断言(工单 METRICS-FIX 验收第 3 条)。

    2026-12-01 由「单绝对上限」改为 **双判**(见 `M.GUARD` / `M.guard_fail`):
      * 绝对上限 —— 硬顶, 回退到修复前基线必红(旧口径 0.15 比 9.48% 还宽 1.6 倍, 起不到作用);
      * 相对上限 —— 相对修复后实测(0.0029)取 k 倍, 抓「没到大红但不该有的漂移」。
    `GuardTest.test_revert_to_9_48_percent_is_red` 已单测验证回退必红, 这里只做语料侧复核。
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
        self.assertEqual(M.guard_fail("volume_is_issue", b["rate"]), [],
                         u"把期当卷比例异常升高: %r" % b)

    def test_pages_year_span_not_worse(self):
        # 用扣减后的净口径(与 JP-PAGES-2 一致); 同时给原始篇数一个绝对上限,
        # 防止「可证判定被放宽」把真缺陷洗成扣减项
        b = self.res["bugs"]["pages_year_span"]
        self.assertEqual(M.guard_fail("pages_year_span", b["rate_net"]), [],
                         u"pages 年份区间(净)异常: %r" % b)
        self.assertLessEqual(b["docs"], 30, u"年份形态原始篇数异常升高: %r" % b)

    def test_cite_both_empty_not_worse(self):
        b = self.res["bugs"]["cite_foot_both_empty"]
        self.assertEqual(M.guard_fail("cite_foot_both_empty", b["rate"]), [],
                         u"引文+脚注双空比例异常升高: %r" % b)

    def test_journal_vol_residue_reported_globally(self):
        # 块内 0/4 不能代表全库: 全库口径必须独立存在。
        # 2026-12-03[T-20261203-JP-REFRESH] 旧断言是 docs > volume_is_issue.docs（"语料里还有 N巻 残留"）。
        # issue 抽取补齐通巻号双填后，全库残留已清零（实测 0 篇），旧断言变成"永远红"的数据断言。
        # 改为：口径仍在、且残留不再多于 volume_is_issue（出现回潮会立刻红）。
        b = self.res["bugs"]
        self.assertEqual(b["volume_is_issue"]["journal_residue_in_bug_block"], 0)
        self.assertGreaterEqual(b["journal_vol_residue"]["docs"], 0)
        self.assertLessEqual(b["journal_vol_residue"]["docs"], b["volume_is_issue"]["docs"])

    def test_class_rates_sane(self):
        cls = self.res["classes"]
        for label in (u"标题", u"期刊", u"页码"):
            self.assertGreater(cls[label]["rate"], 0.5, label)


if __name__ == "__main__":
    unittest.main()
