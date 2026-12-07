# -*- coding: utf-8 -*-
import io
import json
import os
import tempfile
import unittest

import workbench_runner as wr
import workbench_state as wb


class ScanDocsTest(unittest.TestCase):
    def test_states(self):
        with tempfile.TemporaryDirectory() as tmp:
            z = wb.make_zones(tmp)["A"]
            os.makedirs(z.up, exist_ok=True)
            with io.open(os.path.join(z.up, "paper.pdf"), "wb") as fh:
                fh.write(b"%PDF-1.4\n")
            rows = wr.scan_docs(z)
            self.assertEqual(rows["paper"]["state"], "未跑")

            dd = os.path.join(z.out, "paper")
            for ch in wr.CH:
                os.makedirs(os.path.join(dd, "raw", ch))
                with io.open(os.path.join(dd, "raw", ch, "page_1.json"), "w",
                             encoding="utf-8") as fh:
                    fh.write("{}")
            with io.open(os.path.join(dd, "index.html"), "w", encoding="utf-8") as fh:
                fh.write("ok")
            with io.open(os.path.join(dd, "metadata.json"), "w", encoding="utf-8") as fh:
                json.dump({"title": {"value": "T"}}, fh)
            self.assertEqual(wr.scan_docs(z)["paper"]["state"], "已完成")

            os.remove(os.path.join(dd, "raw", "dots", "page_1.json"))
            os.rmdir(os.path.join(dd, "raw", "dots"))
            # 2026-12-07: dots 渠道在 channels.json 里可能被停用(false)，
            # 停用时"缺 dots"不算异常 —— 这里把 channel_status 钉成"缺 dots"，
            # 让本用例与运维开关解耦，避免随 channels.json 变红。
            from unittest import mock
            with mock.patch.object(wr.pipeline, "channel_status",
                                   return_value={"missing": ["dots"]}):
                rows = wr.scan_docs(z)
            self.assertEqual(rows["paper"]["state"], "部分异常")
            self.assertEqual(rows["paper"]["miss"], ["dots"])


class HubTest(unittest.TestCase):
    def test_accounts_are_assignable(self):
        with tempfile.TemporaryDirectory() as tmp:
            # 账号表是本地状态(.workbench/accounts.json, gitignored)。不预置的话,
            # RunnerHub 只在存在 _local_paddle_token() 时才 bootstrap, 干净环境/CI 下
            # list_accounts() 为空, 本用例会误报失败(2026-11-26 复核发现)。
            acct_dir = os.path.join(tmp, ".workbench")
            os.makedirs(acct_dir, exist_ok=True)
            with io.open(os.path.join(acct_dir, "accounts.json"), "w",
                         encoding="utf-8") as fh:
                json.dump({"version": 1, "default_limit": 20000,
                           "accounts": {"primary": {"label": "test", "token": "",
                                                    "daily_pages": 20000}},
                           "zones": {"A": "primary", "B": "primary"}}, fh)
            hub = wr.RunnerHub(root=tmp, log=lambda m: None)
            keys = [a["key"] for a in hub.accounts.list_accounts()]
            self.assertTrue(keys)
            hub.set_account("B", keys[0])
            self.assertEqual(hub.zones["B"].account, keys[0])
            self.assertTrue(hub.runners["B"].paused)
            hub.pause_all()
            hub.close()


if __name__ == "__main__":
    unittest.main()
