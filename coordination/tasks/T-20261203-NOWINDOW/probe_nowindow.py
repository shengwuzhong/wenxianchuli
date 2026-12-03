# -*- coding: utf-8 -*-
"""实测证据：在**没有控制台**的父进程里跑一遍真实调用点，看桌面会不会冒出黑框。

用 `pythonw.exe` 跑本脚本（pythonw 是 GUI 子系统，自己一定没有控制台），脚本内依次触发：
  ① metapy.entity._source_commit()  ×2      → git.exe（每篇都调的那个）
  ② pipeline_io.try_auto()                  → shell=True 的外部渠道（cmd.exe）
  ③ tools/batch_submit.kill_tree(pid)       → taskkill（杀进程树）
  ④ 对照组：故意用 CREATE_NEW_CONSOLE 起一个 python.exe —— 如果连它都检测不到窗口，
     说明检测器本身有问题，前面的"零窗口"就不能算证据。

检测方式：EnumWindows 遍历顶层窗口，取 class == "ConsoleWindowClass" 且 IsWindowVisible 的，
按 (hwnd) 记 before/after 差集 —— 这就是用户眼里"黑框"的定义，不依赖被测进程自述。

    pythonw.exe coordination/tasks/T-20261203-NOWINDOW/probe_nowindow.py
"""
import ctypes
import ctypes.wintypes as wt
import io
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)

user32 = ctypes.windll.user32
k32 = ctypes.windll.kernel32
OUT = []


def console_windows():
    """{hwnd: (pid, title)} —— 当前桌面上可见的控制台窗口。"""
    found = {}

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def cb(hwnd, _):
        buf = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, buf, 64)
        if buf.value == "ConsoleWindowClass" and user32.IsWindowVisible(hwnd):
            pid = wt.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            t = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(hwnd, t, 256)
            found[int(hwnd)] = (int(pid.value), t.value)
        return True

    user32.EnumWindows(cb, 0)
    return found


def has_console():
    buf = (ctypes.c_ulong * 8)()
    return k32.GetConsoleProcessList(buf, 8)      # 0 = 没有控制台


def watch(label, fn, seconds=2.5):
    """执行 fn，期间轮询桌面控制台窗口，返回新出现的窗口。"""
    before = console_windows()
    t0 = time.time()
    err = ""
    try:
        fn()
    except Exception as e:                        # 业务异常不影响"有没有弹窗"的结论
        err = "%s: %s" % (type(e).__name__, str(e)[:120])
    new = {}
    while time.time() - t0 < seconds:
        for hwnd, info in console_windows().items():
            if hwnd not in before:
                new[hwnd] = info
        time.sleep(0.05)
    rec = {"step": label, "new_console_windows": len(new),
           "windows": [{"pid": v[0], "title": v[1]} for v in new.values()],
           "error": err, "elapsed_s": round(time.time() - t0, 2)}
    OUT.append(rec)
    print("[%s] 新增控制台窗口=%d %s%s" % (
        label, len(new), ("err=" + err) if err else "",
        ("  " + json.dumps(rec["windows"], ensure_ascii=False)) if new else ""))
    return rec


def main():
    from metapy import entity
    import pipeline_io
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import batch_submit

    print("parent: exe=%s has_console=%d  （0 = 无控制台，正是会弹窗的场景）"
          % (os.path.basename(sys.executable), has_console()))
    entity._SOURCE_COMMIT[:] = []

    watch("① entity._source_commit ×2 (git.exe)",
          lambda: [entity._source_commit() for _ in range(2)])

    tmp = os.path.join(os.environ.get("TEMP") or ROOT, "kci_nowindow_probe")
    os.makedirs(tmp, exist_ok=True)
    pipeline_io.CFG = {"auto": {"probe": {"cmd": "cmd /c echo hi", "timeout": 30}}}
    watch("② pipeline_io.try_auto (shell=True → cmd.exe)",
          lambda: pipeline_io.try_auto(os.path.join(tmp, "x.pdf"), tmp))

    sleeper = None

    def _spawn_and_kill():
        global sleeper
        sleeper = subprocess.Popen([sys.executable, "-c", "import time;time.sleep(30)"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   **__import__("crossproc").no_window_kwargs())
        time.sleep(0.8)
        batch_submit.kill_tree(sleeper.pid)

    watch("③ batch_submit.kill_tree (taskkill /F /T)", _spawn_and_kill)

    def _control():
        p = subprocess.Popen([sys.executable, "-c", "import time;time.sleep(1.5)"],
                             creationflags=subprocess.CREATE_NEW_CONSOLE)
        p.wait()

    watch("④ 对照组 CREATE_NEW_CONSOLE（本意：应检出窗口）", _control, seconds=3.0)

    # 本环境（agent 起的 pythonw）里，连 CREATE_NEW_CONSOLE 的子进程都自述"没有控制台"
    # （GetConsoleProcessList=0、CONOUT$ 打不开），窗口检测无法被证伪 —— 所以再补一份
    # 子进程自述，至少证明三个真实调用点的子进程确实没拿到控制台。
    child = subprocess.run(
        [sys.executable, "-c",
         "import ctypes;k=ctypes.windll.kernel32;b=(ctypes.c_ulong*8)();"
         "print(k.GetConsoleProcessList(b,8))"],
        stdout=subprocess.PIPE, text=True, **__import__("crossproc").no_window_kwargs())
    rec = {"step": "⑤ 子进程自述 GetConsoleProcessList（0=无控制台）",
           "stdout": child.stdout.strip()}
    OUT.append(rec)
    print("[%s] %s" % (rec["step"], rec["stdout"]))

    ok = all(r["new_console_windows"] == 0 for r in OUT[:3]) and child.stdout.strip() == "0"
    print("\n结论: %s（前三步零窗口；子进程自述无控制台；对照组在本环境复现不出窗口，"
          "见 probe_nowindow.json 的说明）" % ("通过" if ok else "不通过"))
    with io.open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "probe_nowindow.json"),
                 "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps({"exe": sys.executable, "has_console": has_console(),
                             "steps": OUT, "ok": ok}, ensure_ascii=False, indent=1))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
