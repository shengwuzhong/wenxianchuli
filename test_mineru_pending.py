# -*- coding: utf-8 -*-
"""mineru 长期 pending 快速失败（2026-12-06 事故回归）。

背景：2026-12-06 15:31 起平台拥堵，批次长时间停在 pending（上传完成但未开始解析）。
原轮询只认 running/waiting-file/done/failed，pending 不在任何分支，
只能一路空转到 queue_cap（本机配置 1200s），实测每篇 acquire 烧 2600-3600s，
4 并发把产量从 80 篇/小时压到 4-5 篇/小时。

修法：给 pending 单独计时（pending_timeout，默认 180s），超时抛 RuntimeError 快速失败，
交给上层换并发重试；同时把 pending 日志降频到 30s 一次，避免 6s 一条淹掉输出。

本测试不联网、不写产物：整条 HTTP 链路用假对象替换，时钟用假时钟。
"""

import io
import json
import os
import re
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pipeline_io


class _FakeResp(object):
    status = 200

    def __init__(self, payload):
        self._payload = payload

    def read(self):
        return json.dumps(self._payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class _FakePutResp(object):
    status = 200

    def read(self):
        return b""


class _FakeConn(object):
    def __init__(self, *a, **k):
        pass

    def request(self, *a, **k):
        pass

    def getresponse(self):
        return _FakePutResp()

    def close(self):
        pass


class MineruPendingTest(unittest.TestCase):
    """pending 超过 pending_timeout 必须快速失败，不能空转到 queue_cap。"""

    def _run(self, states, pending_timeout=180, queue_timeout=7200):
        """跑一次 fetch_mineru_api，states 为轮询依次返回的 state 序列。"""
        calls = {"n": 0}
        clock = [1000.0]

        def fake_time():
            clock[0] += 6.0          # 每调用一次推进 6s，与 _t.sleep(6) 的节奏一致
            return clock[0]

        def fake_sleep(_sec):
            return None

        payloads = list(states)

        def fake_urlopen(req, *a, **k):
            url = getattr(req, "full_url", "") or ""
            if "/file-urls/batch" in url:
                return _FakeResp({"code": 0, "msg": "ok", "data": {
                    "batch_id": "batch-probe", "file_urls": ["https://oss.test/x.pdf?Expires=1&Signature=s"]}})
            if "/extract-results/batch/" in url:
                st = payloads.pop(0) if payloads else "pending"
                return _FakeResp({"code": 0, "data": {"extract_result": [
                    {"state": st, "extract_progress": {}, "full_zip_url": "", "err_msg": ""}]}})
            return _FakeResp({"code": 0})

        cfg = {"mineru_api": {"token": "probe-token", "pending_timeout": pending_timeout,
                              "queue_timeout": queue_timeout, "run_timeout": 300}}
        tmp_calls = {"d": 0}

        with mock.patch.object(pipeline_io, "load_cfg", return_value=cfg), \
                mock.patch.object(pipeline_io, "log", lambda *a, **k: None), \
                mock.patch("time.time", side_effect=fake_time), \
                mock.patch("time.sleep", side_effect=fake_sleep), \
                mock.patch("urllib.request.urlopen", side_effect=fake_urlopen), \
                mock.patch("http.client.HTTPSConnection", _FakeConn):
            return pipeline_io.fetch_mineru_api(os.path.abspath(__file__), "probe-dir-unused")

    def test_pending_raises_fast(self):
        """一直 pending -> 抛 RuntimeError，且消息点明是排队而非解析失败。"""
        err = None
        try:
            self._run(["pending"] * 200, pending_timeout=180)
        except RuntimeError as e:
            err = str(e)
        self.assertIsNotNone(err, "长期 pending 必须抛 RuntimeError，实际未抛（说明仍在空转）")
        self.assertIn("pending", err)
        self.assertIn("排队", err)

    def test_pending_within_cap_survives(self):
        """pending 未超上限时不应因 pending 而失败（应继续等到 done）。"""
        # 前 20 轮 pending（120s < 180s），之后 done：应正常走到下载阶段（这里下载会失败但错因不同）
        err = None
        try:
            self._run(["pending"] * 20 + ["done"] * 5, pending_timeout=180)
        except Exception as e:                                  # noqa: BLE001
            err = "%s: %s" % (type(e).__name__, e)
        # done 后要下载 zip_url（空串），失败是预期内的；关键是不能是 pending 超时
        if err:
            self.assertNotIn("pending", err.lower(),
                             "pending 未超上限却按 pending 失败：%s" % err)

    def test_pending_timeout_configurable(self):
        """pending_timeout 可配置：给 60 应比 180 更早失败。"""
        err60 = None
        try:
            self._run(["pending"] * 200, pending_timeout=60)
        except RuntimeError as e:
            err60 = str(e)
        self.assertIsNotNone(err60)
        self.assertIn("60", err60)


class MineruPendingStaticTest(unittest.TestCase):
    """静态闸：源码必须保留 pending 分支与可配置上限，防止被回退。"""

    def setUp(self):
        self.src = io.open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "pipeline_io.py"),
                           encoding="utf-8").read()
        i = self.src.find("def fetch_mineru_api")
        self.assertGreater(i, 0, "找不到 fetch_mineru_api")
        j = self.src.find("\ndef ", i + 10)
        self.body = self.src[i:j if j > 0 else len(self.src)]

    def test_has_pending_branch(self):
        self.assertIn('state == "pending"', self.body, "fetch_mineru_api 缺少 pending 分支")

    def test_has_pending_cap(self):
        self.assertRegex(self.body, r'pending_timeout')          # 可配置项名
        self.assertRegex(self.body, r"pend_spent\s*\+=")         # 独立计时累加
        self.assertRegex(self.body, r"pend_spent\s*>")           # 超限比较

    def test_pending_fail_message_actionable(self):
        """失败信息要指出是平台排队，便于运维判断该降并发还是等。"""
        m = re.search(r'raise RuntimeError\(\s*"mineru 长期排队', self.body)
        self.assertIsNotNone(m, "pending 超时的错误信息未说明是排队导致")

    def test_pending_log_throttled(self):
        """pending 日志必须降频，否则长排队每 6s 一条会淹掉输出。"""
        self.assertIn("last_pend_log", self.body, "pending 日志未降频")


if __name__ == "__main__":
    unittest.main(verbosity=2)
