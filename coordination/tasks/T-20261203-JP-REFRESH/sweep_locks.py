# -*- coding: utf-8 -*-
"""清掉进程已死的 `.run.lock`（不弹任何窗口）。

**为什么单独写这个脚本**：2026-12-03 我用 `subprocess.run(["tasklist", ...])` 逐个查 pid，
一次清扫 1161 个锁 → 1161 个 `tasklist.exe` → Windows 给每个控制台子进程新开一个窗口，
桌面被黑框堆满（父进程是 WorkBuddy 起的无控制台 python.exe）。教训：
**判活不要起子进程**。这里直接调 `workbench_state.pid_alive`（OpenProcess + GetExitCodeProcess，
纯 ctypes，零子进程、零窗口）。

用法：
    python sweep_locks.py                 # 干跑，只列
    python sweep_locks.py --apply         # 真删
    python sweep_locks.py --apply --zone B
"""
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)

from workbench_state import pid_alive   # noqa: E402

ZONES = {"A": os.path.join(ROOT, "out"), "B": os.path.join(ROOT, "zones", "zone_b", "out")}


def scan(zone=None):
    """返回 [(zone, doc, pid, alive, lock_path)]。"""
    out = []
    for z, base in ZONES.items():
        if zone and z != zone:
            continue
        if not os.path.isdir(base):
            continue
        for doc in sorted(os.listdir(base)):
            fp = os.path.join(base, doc, ".run.lock")
            if not os.path.isfile(fp):
                continue
            try:
                with io.open(fp, encoding="utf-8", errors="ignore") as f:
                    pid = int(f.read().strip() or 0)
            except Exception:
                pid = 0
            out.append((z, doc, pid, bool(pid) and pid_alive(pid), fp))
    return out


def sweep(apply=False, zone=None, log=print):
    rows = scan(zone)
    dead = [r for r in rows if not r[3]]
    live = [r for r in rows if r[3]]
    for z, doc, pid, _, fp in dead:
        if apply:
            try:
                os.remove(fp)
            except OSError as e:          # 权限/占用: 记下来, 不中断整批
                log("  删除失败 %s/%s: %s" % (z, doc, e))
    log("锁 %d 个：陈旧 %d，仍活着 %d%s" % (
        len(rows), len(dead), len(live), "（已删）" if apply else "（干跑，未删）"))
    for z, doc, pid, _, _ in live[:10]:
        log("  保留 %s/%s pid=%d" % (z, doc, pid))
    return {"total": len(rows), "dead": len(dead), "live": len(live),
            "applied": bool(apply)}


if __name__ == "__main__":
    res = sweep(apply="--apply" in sys.argv,
                zone=(sys.argv[sys.argv.index("--zone") + 1] if "--zone" in sys.argv else None))
    print(json.dumps(res, ensure_ascii=False))
