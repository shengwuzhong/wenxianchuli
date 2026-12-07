# -*- coding: utf-8 -*-
"""清锁脚本的回归：**不许起子进程**（2026-12-03 桌面被黑框堆满的事故）。

事故复盘：清扫 1161 个陈旧 `.run.lock` 时逐个 `subprocess.run(["tasklist", ...])`，
父进程是无控制台的 python.exe，Windows 于是给每个 tasklist 新开一个控制台窗口 —— 一次
清扫弹出上千个黑框。判活必须走 `workbench_state.pid_alive()`（OpenProcess，纯 ctypes）。
"""
import io
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "coordination", "tasks", "T-20261203-JP-REFRESH"))

import sweep_locks                      # noqa: E402


class SweepLocksTest(unittest.TestCase):

    def test_no_subprocess_in_source(self):
        """静态闸：**代码**里出现 tasklist/subprocess 就说明又走回起进程判活的老路。

        只看代码 token（注释与文档字符串剔除）—— 文件头注释里正记着这次事故，不该被判违规。
        """
        import tokenize
        path = os.path.join(ROOT, "coordination", "tasks", "T-20261203-JP-REFRESH", "sweep_locks.py")
        code = []
        with io.open(path, "rb") as f:
            for tok in tokenize.tokenize(f.readline):
                if tok.type in (tokenize.COMMENT, tokenize.STRING):
                    continue
                if tok.type == getattr(tokenize, "ENCODING", -1):
                    continue
                code.append(tok.string)
        joined = " ".join(code)
        for bad in ("subprocess", "tasklist", "Popen", "os.system"):
            self.assertNotIn(bad, joined, "判活不许起子进程（会弹出控制台窗口）：%s" % bad)
        self.assertIn("pid_alive", joined, "应该走 workbench_state.pid_alive")

    def test_sweep_keeps_live_and_drops_dead(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        a = os.path.join(tmp, "A")
        b = os.path.join(tmp, "B")
        for d in ("doc_live", "doc_dead", "doc_nopid"):
            os.makedirs(os.path.join(a, d))
        os.makedirs(os.path.join(b, "doc_dead_b"))
        # 活着的那条用当前进程 pid，死的用 99999999（一定不存在）
        io.open(os.path.join(a, "doc_live", ".run.lock"), "w").write(str(os.getpid()))
        io.open(os.path.join(a, "doc_dead", ".run.lock"), "w").write("99999999")
        io.open(os.path.join(a, "doc_nopid", ".run.lock"), "w").write("")
        io.open(os.path.join(b, "doc_dead_b", ".run.lock"), "w").write("99999999")

        zones, logs = dict(sweep_locks.ZONES), []
        sweep_locks.ZONES = {"A": a, "B": b}
        try:
            res = sweep_locks.sweep(apply=False, log=logs.append)
            self.assertEqual((res["total"], res["dead"], res["live"]), (4, 3, 1))
            self.assertTrue(os.path.isfile(os.path.join(a, "doc_dead", ".run.lock")),
                            "干跑不能删文件")
            res = sweep_locks.sweep(apply=True, log=logs.append)
            self.assertEqual(res["dead"], 3)
            self.assertFalse(os.path.exists(os.path.join(a, "doc_dead", ".run.lock")))
            self.assertFalse(os.path.exists(os.path.join(b, "doc_dead_b", ".run.lock")))
            self.assertFalse(os.path.exists(os.path.join(a, "doc_nopid", ".run.lock")))
            self.assertTrue(os.path.isfile(os.path.join(a, "doc_live", ".run.lock")),
                            "活着的 pid 的锁不能删")
            self.assertEqual(sweep_locks.sweep(apply=True, log=logs.append)["total"], 1,
                             "再扫一次应只剩活锁（幂等）")
        finally:
            sweep_locks.ZONES = zones

    def test_zone_filter(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        for z in ("A", "B"):
            os.makedirs(os.path.join(tmp, z, "d"))
            io.open(os.path.join(tmp, z, "d", ".run.lock"), "w").write("99999999")
        zones = dict(sweep_locks.ZONES)
        sweep_locks.ZONES = {"A": os.path.join(tmp, "A"), "B": os.path.join(tmp, "B")}
        try:
            res = sweep_locks.sweep(apply=True, zone="B", log=lambda *_: None)
            self.assertEqual(res["total"], 1)
            self.assertTrue(os.path.isfile(os.path.join(tmp, "A", "d", ".run.lock")))
            self.assertFalse(os.path.exists(os.path.join(tmp, "B", "d", ".run.lock")))
        finally:
            sweep_locks.ZONES = zones


if __name__ == "__main__":
    unittest.main()
