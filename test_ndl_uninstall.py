# -*- coding: utf-8 -*-
"""NDL 卸载的回归闸门(2026-11-26)。

背景: NDLOCR-Lite 作为第 4 渠道接入后, 对 16 类实体准确率无收益(抽取器只读 unified/,
ndl 只进 merged/channels, delta 严格为 0), 于 31f80b7 整体卸载。卸载本身没有回归网:
只要有人在 pipeline/merge_out 里再写一个 `chans.setdefault("ndl")`, 或在 channels.json
里加回 ndl 段, 现有 208 个用例一个都不会红, 而第 4 渠道会静默复活。

这里把"卸载后的形状"钉住: 活跃代码里不得出现 NDL 渠道标识, 渠道三元组固定三家,
ndl_shadow 工具不回到仓库。文案里的 "NDL Search"(书目数据库, 用于排除误抽)不算渠道,
所以匹配的是带引号的 "ndl" / KCI_NDL / ndl_shadow / __ndl / ndlocr 这些实现标识。
"""
import io
import json
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))

# 这三类 token 只会出现在"渠道实现"语境, 不会出现在自然语言里
FORBIDDEN_TOKENS = ("KCI_NDL", "ndl_shadow", "__ndl", "ndlocr", '"ndl"', "'ndl'")

# 用户点名的五个文件 + 同一条链上的其他入口(改了它们也能让渠道复活)
ACTIVE_FILES = (
    "pipeline.py", "merge_out.py", "pipeline_io.py", "viewer.py", "stages.py",
    "gui.py", "webapp.py", "app.js", "start.bat", "start.sh",
    "requirements.txt", "local_task_window.py", "ner_lite.py",
)

THREE = ("mineru", "dots", "paddle")


def _read(name):
    p = os.path.join(HERE, name)
    if not os.path.isfile(p):
        return None
    return io.open(p, encoding="utf-8", errors="replace").read()


class NdlTokenTest(unittest.TestCase):
    def test_no_ndl_channel_tokens_in_active_code(self):
        offenders = {}
        for f in ACTIVE_FILES:
            t = _read(f)
            if t is None:
                continue          # 文件不存在不算残留(例如 start.sh 未来可能被删)
            hits = [k for k in FORBIDDEN_TOKENS if k in t]
            if hits:
                offenders[f] = hits
        self.assertEqual(offenders, {}, "第 4 渠道标识又回到活跃代码: %r" % offenders)

    def test_ndl_shadow_tool_is_gone(self):
        # 已随 31f80b7 删除, 内容归档在 coordination/backups/ 下; 不允许再回到 tools/
        self.assertFalse(os.path.exists(os.path.join(HERE, "tools", "ndl_shadow.py")))


class ChannelTripleTest(unittest.TestCase):
    """渠道三元组: merge_out / gui / pipeline 三处必须都是三家, 且顺序一致。"""

    def _tuple_of(self, fname, var):
        t = _read(fname)
        self.assertIsNotNone(t, fname)
        m = re.search(r"^%s\s*=\s*\(([^)]*)\)" % re.escape(var), t, re.M)
        self.assertIsNotNone(m, "%s 里找不到 %s = (...)" % (fname, var))
        return tuple(x.strip().strip("\"'") for x in m.group(1).split(",") if x.strip())

    def test_merge_out_channels(self):
        self.assertEqual(self._tuple_of("merge_out.py", "CH"), THREE)

    def test_gui_channels(self):
        self.assertEqual(self._tuple_of("gui.py", "CH"), THREE)

    def test_pipeline_channel_order(self):
        self.assertEqual(self._tuple_of("pipeline.py", "CH_ORDER"), THREE)

    def test_viewer_columns_have_no_ndl(self):
        t = _read("viewer.py")
        self.assertIsNotNone(t)
        m = re.search(r"chs\s*=\s*tuple\(k for k in \(([^)]*)\)", t)
        self.assertIsNotNone(m, "viewer.py 的列元组结构变了, 请同步本测试")
        cols = [x.strip().strip("\"'") for x in m.group(1).split(",") if x.strip()]
        self.assertEqual(tuple(cols), THREE + ("pdf_text",))


class ChannelsConfigTest(unittest.TestCase):
    def test_channels_json_has_no_ndl_section(self):
        p = os.path.join(HERE, "channels.json")
        if not os.path.isfile(p):
            self.skipTest("channels.json 不在工作树")
        j = json.load(io.open(p, encoding="utf-8"))
        self.assertNotIn("ndl", j)
        self.assertNotIn('"ndl"', json.dumps(j))


if __name__ == "__main__":
    unittest.main(verbosity=2)
