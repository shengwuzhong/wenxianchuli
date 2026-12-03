# -*- coding: utf-8 -*-
"""T-20261203-NOWINDOW：全仓 subprocess 调用必须有「不弹控制台」参数。

事故背景：父进程没有控制台时（GUI 用 pythonw 起、或 agent 起的 python.exe），Windows 会给
**每一个** console 子进程新开一个窗口 —— 重定向到 PIPE 也挡不住。2026-12-03 桌面被堆满两次：
一次是清锁脚本逐个 `tasklist`（1161 次），一次是沙箱删除守卫每删一个文件起一个 node.exe。
AGENTS.md §8 只禁了用 tasklist 判活，其它 subprocess 调用照样弹。这里用静态扫描把口子堵上：

  * `subprocess.run/Popen/call/check_call/check_output/...` 的调用源码里必须出现
    `no_window_kwargs` / `creationflags` / `CREATE_NO_WINDOW` / `DETACHED_PROCESS` 之一；
  * 判活不许 `tasklist`/`taskkill`/`wmic`（用 `workbench_state.pid_alive()`）。

扫描范围是本卡的允许改动范围（根目录 / metapy / tools / stages.py 等）；`coordination/` 与
`俄葡法/` 是协作脚本与独立子项目，**本卡不允许改**，列在 EXEMPT 里并注明待办。
"""
import ast
import io
import os
import unittest

ROOT = os.path.dirname(os.path.abspath(__file__))

CALL_ATTRS = {"run", "Popen", "call", "check_call", "check_output", "getoutput", "getstatusoutput"}
ALLOW_MARKERS = ("no_window_kwargs", "creationflags", "CREATE_NO_WINDOW", "DETACHED_PROCESS")
SKIP_DIRS = {".git", ".venv", "out", "out_llm_trial", "archive", "zones", "uploads", "inbox",
             "worktrees", ".worktrees", "node_modules", "__pycache__", "coordination", "俄葡法",
             "docs", ".workbuddy", "eval", "golden", "backups"}
# 本卡允许范围之外、但已知还缺参数的文件：留档待办，不在此卡修改。
EXEMPT = {
    "gui.py": "Integrator 维护；已改用 DETACHED_PROCESS（不弹窗），不改",
    "tools/eval_corpus25_raw_regen.py": "评估脚本，不在本卡允许改动清单（只给了 tools/batch_submit.py）；"
                                        "待 Integrator 补 no_window_kwargs()",
    "test_nowindow.py": "本文件（扫描器自身）",
}


def iter_sources():
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for fn in files:
            if fn.endswith(".py"):
                yield os.path.join(base, fn)


def scan_file(path):
    """返回 [(lineno, func_name, snippet)]，缺少不弹窗参数的调用点。"""
    try:
        with io.open(path, encoding="utf-8", errors="ignore") as fh:
            src = fh.read()
        tree = ast.parse(src)
    except SyntaxError:
        return []
    bad = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn = node.func
        name = None
        if isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name) \
                and fn.value.id == "subprocess" and fn.attr in CALL_ATTRS:
            name = "subprocess." + fn.attr
        if not name:
            continue
        seg = ast.get_source_segment(src, node) or ""
        if any(m in seg for m in ALLOW_MARKERS):
            continue
        bad.append((node.lineno, name, " ".join(seg.split())[:120]))
    return bad


class NoWindowStaticTest(unittest.TestCase):

    def test_every_subprocess_call_has_no_window_flags(self):
        offenders = []
        for path in iter_sources():
            rel = os.path.relpath(path, ROOT).replace("\\", "/")
            if rel in EXEMPT:
                continue
            for lineno, name, seg in scan_file(path):
                offenders.append("%s:%d %s  ->  %s" % (rel, lineno, name, seg))
        self.assertEqual(offenders, [], "这些 subprocess 调用没带 no_window_kwargs()/creationflags：\n"
                         + "\n".join(offenders))

    def test_target_files_are_actually_scanned(self):
        """防止扫描器因为目录名写错而空跑（空集合永远是绿的）。"""
        seen = {os.path.relpath(p, ROOT).replace("\\", "/") for p in iter_sources()}
        for must in ("crossproc.py", "stages.py", "pipeline_io.py", "mineru_drive.py",
                     "metapy/entity.py", "tools/batch_submit.py"):
            self.assertIn(must, seen, "扫描范围漏了 %s" % must)

    def test_no_tasklist_used_for_liveness(self):
        """禁止 tasklist/taskkill/wmic 判活（kill 整棵进程树用 taskkill 是允许的，但必须带参数）。"""
        bad = []
        for path in iter_sources():
            rel = os.path.relpath(path, ROOT).replace("\\", "/")
            if rel in EXEMPT:
                continue
            with io.open(path, encoding="utf-8", errors="ignore") as fh:
                src = fh.read()
            for i, line in enumerate(src.splitlines(), 1):
                # 只认「拿 tasklist 查某个 PID」这种判活用法；注释/文档里提到不算
                if "PID eq" in line and "subprocess" in src:
                    bad.append("%s:%d %s" % (rel, i, line.strip()[:100]))
        self.assertEqual(bad, [], "判活请用 workbench_state.pid_alive()：\n" + "\n".join(bad))

    def test_helper_shape(self):
        from crossproc import no_window_kwargs
        kw = no_window_kwargs()
        if os.name == "nt":
            import subprocess
            self.assertEqual(kw, {"creationflags": subprocess.CREATE_NO_WINDOW})
        else:
            self.assertEqual(kw, {})


class SourceCommitCacheTest(unittest.TestCase):
    """`_source_commit` 每篇都调，但同一进程只能起一次 git。"""

    def setUp(self):
        from metapy import entity
        self.entity = entity
        entity._SOURCE_COMMIT[:] = []          # 清缓存，用例间互不影响
        self.addCleanup(entity._SOURCE_COMMIT.clear)

    def test_called_once_per_process(self):
        from unittest import mock
        with mock.patch.object(self.entity.subprocess, "check_output",
                               return_value="deadbeef\n") as co:
            a = self.entity._source_commit()
            b = self.entity._source_commit()
        self.assertEqual(co.call_count, 1, "同一进程内不该反复起 git.exe")
        self.assertEqual(a, "deadbeef")
        self.assertEqual(a, b)

    def test_passes_no_window_flags(self):
        from unittest import mock
        with mock.patch.object(self.entity.subprocess, "check_output",
                               return_value="cafe\n") as co:
            self.entity._source_commit()
        kwargs = co.call_args[1]
        if os.name == "nt":
            self.assertIn("creationflags", kwargs, "git 子进程没带 CREATE_NO_WINDOW")
            import subprocess
            self.assertEqual(kwargs["creationflags"], subprocess.CREATE_NO_WINDOW)

    def test_failure_is_cached_too(self):
        from unittest import mock
        with mock.patch.object(self.entity.subprocess, "check_output",
                               side_effect=OSError("no git")) as co:
            self.assertEqual(self.entity._source_commit(), "unknown")
            self.assertEqual(self.entity._source_commit(), "unknown")
        self.assertEqual(co.call_count, 1, "环境坏时也不必每篇重试")


if __name__ == "__main__":
    unittest.main()
