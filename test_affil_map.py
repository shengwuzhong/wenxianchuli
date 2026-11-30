# -*- coding: utf-8 -*-
"""作者↔机构映射回归(T-20261126-AFFIL-MAP, 2026-11-26)。

覆盖 4 类历史缺陷(全库实证):
  · 作者上标带通讯作者星号 '$ ^{1,*} $' / 多单位 '2,3)' → 旧代码整串比对, 一个脚注都配不上
  · 机构行以 LaTeX/裸上标/Unicode 上标/无右括号编号出现 → 旧代码只认 '1)', 整行漏收
  · 一行并列多个机构(顿号或 '2) … 3) …') → 旧代码把第二家当成第一家的尾巴
  · 兜底 affils_zone[0] 把第 1 作者的机构发给所有人 → 现改为仅"编号匹配/唯一机构/无标记作者"才兜底
"""
import io
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

from metapy import front
from metapy.front import _affil_pieces, _markers_of, front_doc


class AffilPiecesTest(unittest.TestCase):
    def test_latex_multi_marker_inline(self):
        got = _affil_pieces(u"$ ^{1} $Aichi University, $ ^{2} $Hokkaido University")
        self.assertEqual(got, [(["1"], "Aichi University"), (["2"], "Hokkaido University")])

    def test_plain_numbered_line(self):
        got = _affil_pieces(u"2) 長崎大学大学院 研究室, 3) 長崎記念病院 リハビリテーション部")
        self.assertEqual([m for m, _ in got], [["2"], ["3"]])
        self.assertTrue(got[0][1].startswith(u"長崎大学"))

    def test_unicode_superscript_digit(self):
        got = _affil_pieces(u"⁴正会員 (財) 土木研究センター (〒110-0016 台東区)")
        self.assertEqual(got[0][0], ["4"])
        self.assertTrue(got[0][1].startswith(u"正会員"))

    def test_digit_glued_to_role_word(self):
        got = _affil_pieces(u"7正会員 博（工）福岡大学助教 工学部社会デザイン工学科")
        self.assertEqual(got[0][0], ["7"])
        self.assertTrue(got[0][1].startswith(u"正会員"))

    def test_unmarked_line_stays_unmarked(self):
        got = _affil_pieces(u"独立行政法人土木研究所 耐震研究グループ 交流研究員（〒305-8516）")
        self.assertEqual(got, [([], u"独立行政法人土木研究所 耐震研究グループ 交流研究員（〒305-8516）")])

    def test_year_is_not_a_marker(self):
        got = _affil_pieces(u"2015年度の研究")
        self.assertEqual(got, [([], u"2015年度の研究")])

    def test_markers_of_token(self):
        self.assertEqual(_markers_of(u"$ ^{1,*} $"), ["1"])
        self.assertEqual(_markers_of(u"^{2)}"), ["2"])
        self.assertEqual(_markers_of(u"<sup>3</sup>"), ["3"])


def _blk(uid, typ, text, y, h=30):
    return {"uid": uid, "type": typ, "main_text": text,
            "box": [100.0, float(y), 900.0, float(y + h)], "cross_page": {},
            # _conf() 需要块级复核/读数信息(真实 unified 产物由 merge_out 写好)
            "review": False, "confidence": {"level": "high"}, "readings": []}


EN_AFFIL_LINES = (
    u" $ ^{1} $Advanced Nuclear System Research and Development Directorate, "
    u"Japan Atomic Energy Agency, Oarai\n"
    u"4002 Narita-cho, Oarai-machi, Ibaraki 311-1393, Japan\n"
    u" $ ^{2} $Advanced Nuclear System Research and Development Directorate, "
    u"Japan Atomic Energy Agency, Tsuruga\n"
    u"1 Shiraki, Turuga-shi, Fukui 919-1279, Japan\n"
    u" $ ^{3} $Research Laboratory for Nuclear Reactors, Tokyo Institute of "
    u"Technology, 2-12-1 Ohokayama, Meguro-ku, Tokyo 152-8550, Japan"
)
JA_FOOTNOTE = (
    u"1 独日本原子力研究開発機構 次世代原子力システム研究開発部門 大洗駐在\n"
    u"2 独日本原子力研究開発機構 次世代原子力システム研究開発部門 敦賀駐在\n"
    u"$ ^{3} $ 東京工業大学 原子炉工学研究所"
)


class AffilMappingEndToEndTest(unittest.TestCase):
    """仿 00256_taesj: 3 位作者, 1/2 号属 JAEA(日文脚注, 编号无右括号), 3 号属东工大;
    英文机构行以 LaTeX 上标形式混在作者块里(旧代码不认 Agency/Directorate → 只剩第 3 条)。"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.doc = "fake_00256"
        self.udir = os.path.join(self.tmp, self.doc, "unified")
        os.makedirs(self.udir)
        self.page0 = {"w": 1240, "h": 1755, "page": 1, "unified": [
            _blk("u0_1", "Page-header", u"論 文", 147, h=34),
            _blk("u0_2", "Section-header", u"ナトリウム/二酸化炭素反応に関する試験研究", 240, h=40),
            _blk("u0_3", "Text",
                 u"石川 浩康 $ ^{1,*} $，宫原 信哉 $ ^{2} $，吉澤 善男 $ ^{3} $", 320),
            _blk("u0_4", "Text",
                 u"Experimental Study of Sodium/Carbon Dioxide Reaction", 391, h=26),
            _blk("u0_5", "Text",
                 u"Hiroyasu ISHIKAWA $ ^{1,*} $, Shinya MIYAHARA $ ^{2} $ and "
                 u"Yoshio YOSHIZAWA $ ^{3} $\n" + EN_AFFIL_LINES, 495, h=120),
            _blk("u0_6", "Text", u"Supercritical carbon dioxide is being investigated.", 700),
            _blk("u0_7", "Footnote", JA_FOOTNOTE, 1512),
        ]}
        self._write()

    def _write(self):
        with io.open(os.path.join(self.udir, "page_0.json"), "w", encoding="utf-8") as f:
            json.dump(self.page0, f, ensure_ascii=False)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _run(self):
        """绕开标题打分(合成页没有真实字号信息), 直接指定日/英题块。"""
        blocks = {b["uid"]: b for b in self.page0["unified"]}
        jp, en = blocks["u0_2"], blocks["u0_4"]

        def _pick(j, want_hangul, want_japanese=False):
            return jp if want_hangul else en
        with mock.patch.object(front, "_pick_title", side_effect=_pick):
            return front_doc(self.doc, self.tmp)

    def test_each_author_gets_own_affiliation(self):
        meta = self._run()
        got = [(a["name"], a["affiliation"]) for a in meta["authors"]]
        self.assertEqual([n for n, _ in got][:3], [u"石川 浩康", u"宫原 信哉", u"吉澤 善男"])
        self.assertIn(u"大洗駐在", got[0][1] or "")
        self.assertIn(u"敦賀駐在", got[1][1] or "")
        self.assertIn(u"東京工業大学", got[2][1] or "")
        # 通讯作者星号不能污染编号: 1 号只能拿到 1 号机构
        self.assertNotIn(u"東京工業大学", got[0][1] or "")
        # 机构清单不含 LaTeX 标记与"Received"投稿历程尾巴
        for v in meta["affiliations"]:
            self.assertNotIn("$", v)
            self.assertNotIn("Received", v)

    def test_ambiguous_marker_leaves_blank_instead_of_wrong_affil(self):
        """作者编号在机构行里找不到时, 不再把第 1 个机构硬塞给他。"""
        unmarked = EN_AFFIL_LINES.split(u"\n $ ^{3} $")[0]
        self.page0["unified"][4]["main_text"] = (
            u"Hiroyasu ISHIKAWA $ ^{1,*} $, Shinya MIYAHARA $ ^{2} $ and "
            u"Yoshio YOSHIZAWA $ ^{3} $\n" + unmarked)
        self.page0["unified"][6]["main_text"] = (
            u"1 独日本原子力研究開発機構 次世代原子力システム研究開発部門 大洗駐在\n"
            u"2 独日本原子力研究開発機構 次世代原子力システム研究開発部門 敦賀駐在")
        self._write()
        meta = self._run()
        aff = {a["name"]: a["affiliation"] for a in meta["authors"]}
        self.assertIn(u"大洗駐在", aff.get(u"石川 浩康") or "")
        # 3 号既无脚注也无区内编号 → 留空, 不得复用 1/2 号的机构
        self.assertIsNone(aff.get(u"吉澤 善男"))


class JsceMemberLineTest(unittest.TestCase):
    """土木学会式 '^{1} 正会員 工修 東京電力(株) 工務部（〒…）': 公司名不含 大学/研究所 等头词,
    旧判据判否 → 只有含"大学"的那行入区, 其余作者全被挂到那位作者单位(01277 实证)。"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.doc = "fake_01277"
        self.udir = os.path.join(self.tmp, self.doc, "unified")
        os.makedirs(self.udir)
        self.page0 = {"w": 1240, "h": 1755, "page": 1, "unified": [
            _blk("u0_1", "Section-header", u"開削による地盤および既設トンネルのリバウンドに関する予測手法", 142, h=40),
            _blk("u0_2", "Text",
                 u"岡田 仁  ^{1} ・中村益美  ^{2} ・山本 稔  ^{3}\n"
                 u"^{1} 正会員 工修 東京電力(株) 工務部（〒100-0011 東京都千代田区内幸町 1 丁目 1 番 3 号）\n"
                 u"^{2} 正会員 東京都 下水道局 建設部（〒163-8001 東京都新宿区西新宿 2 丁目 8 番 1 号）\n"
                 u"^{3} 正会員 工博 東京都立大学 名誉教授（〒194-0041 東京都町田市玉川学園 1 丁目 15 番）", 309, h=150),
            _blk("u0_3", "Text", u"開削工事に伴う地盤のリバウンド現象について簡易的に事前予測する手法を提案した。", 518),
            _blk("u0_4", "Text", u"Key Words : prediction of influence, open cut", 691),
        ]}
        with io.open(os.path.join(self.udir, "page_0.json"), "w", encoding="utf-8") as f:
            json.dump(self.page0, f, ensure_ascii=False)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_member_lines_without_university_head(self):
        jp = self.page0["unified"][0]
        with mock.patch.object(front, "_pick_title", side_effect=lambda j, w, want_japanese=False: jp):
            meta = front_doc(self.doc, self.tmp)
        got = {a["name"]: a["affiliation"] or "" for a in meta["authors"]}
        self.assertIn(u"東京電力", got.get(u"岡田 仁", ""))
        self.assertIn(u"下水道局", got.get(u"中村益美", ""))
        self.assertIn(u"東京都立大学", got.get(u"山本 稔", ""))


if __name__ == "__main__":
    unittest.main()
