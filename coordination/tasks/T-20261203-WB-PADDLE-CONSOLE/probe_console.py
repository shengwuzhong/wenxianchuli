# -*- coding: utf-8 -*-
"""证据脚本: spawn 子进程换 pythonw 后确实没有控制台, 且队列/退出码照常。

用法(仓库根目录):
    python coordination/tasks/T-20261203-WB-PADDLE-CONSOLE/probe_console.py

它做两件事, 各自起一个真子进程:
  ① 默认解释器(sys.executable) —— 对照;
  ② 走 stages.ensure_console_free_child() 之后 —— 生产路径实际用的那套。

子进程回报三样东西: sys.stdout 是否为 None(GUI 子系统解释器没有标准流)、
GetConsoleWindow() 句柄(0 = 没有控制台窗口)、实际解释器文件名。
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def _probe_child(q):
    """子进程体。必须模块顶层: Windows spawn 会在子进程里重新 import 本文件。

    判别用 GetConsoleProcessList + CONOUT$, 不用 GetConsoleWindow —— 后者在 ConPTY
    (伪控制台)下恒为 0, 分不出"挂在控制台上"和"根本没有控制台"。
    """
    import ctypes
    k32 = ctypes.windll.kernel32
    buf = (ctypes.c_ulong * 8)()
    console_procs = k32.GetConsoleProcessList(buf, 8)                      # 0 = 没有控制台
    conout = k32.CreateFileW("CONOUT$", 0x40000000, 3, None, 3, 0, None)   # -1 = 打不开
    q.put((sys.stdout is None, console_procs, conout, os.path.basename(sys.executable or "")))


def _run_one(tag, use_pythonw):
    from multiprocessing import get_context, spawn as _mp_spawn
    import stages
    import time

    old = _mp_spawn.get_executable()
    try:
        if use_pythonw:
            stages.ensure_console_free_child(print)
        ctx = get_context("spawn")
        q = ctx.Queue()
        t0 = time.time()
        p = ctx.Process(target=_probe_child, args=(q,))
        p.start()
        try:
            got = q.get(timeout=120)
        finally:
            p.join(120)
        print("%-8s -> stdout_is_none=%s console_procs=%s CONOUT$=%s exe=%s exitcode=%s  %.1fs"
              % (tag, got[0], got[1], "打不开" if got[2] == -1 else "可打开", got[3], p.exitcode,
                 time.time() - t0))
    finally:
        _mp_spawn.set_executable(old)
        stages._CONSOLE_FREE_READY = False


def main():
    import stages
    print("python      :", sys.executable)
    print("pythonw 候选:", stages.batch_child_python())
    print("平台        :", os.name)
    _run_one("default", False)
    _run_one("pythonw", True)
    print("\n判读: pythonw 那行应为 stdout_is_none=True、console_procs=0、CONOUT$ 打不开、"
          "\n      exe=pythonw.exe 且 exitcode=0 —— 子进程完全没有控制台(Windows 不会给它分配窗口),"
          "\n      但 mp.Queue 与退出码完全正常; 对照组 python.exe 则挂在某个控制台上(console_procs>0)。")


if __name__ == "__main__":
    main()
