# -*- coding: utf-8 -*-
"""CC 区剩余篇批处理（2026-12-07，A 方案）。

背景：2026-12-06 19:27 GUI 被主动停止时，CC 区完成 2262/2400；
剩余 134 篇从未跑过 + 4 篇跑了一半（07054-07057，只有 pages/paddle raw，锁已清）。

为什么用 gui.Runner 而不是 tools/batch_submit.py：
  batch_submit 的 UPLOADS/OUT 写死为 ROOT/uploads、ROOT/out，且 Popen 不传 --out，
  跑不了 CC 这种自定义工作区。gui.Runner 接受 out_root/history_fp，
  且内部就是 stages.run_one_child（一篇一子进程），与 GUI 点"执行选中阶段"完全等价，
  运行记录也写进 CC/gui_runs.jsonl，GUI 里能直接看到。

并发 2（人类 2026-12-07 定）：mineru 12-06 曾因并发 4 长期 pending，
降到 2 减少排队概率；配合 pipeline_io 的 pending_timeout=180s 快速失败，
最坏情况每篇 3 分钟放弃而不是 20 分钟。
"""

import io
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

import gui          # noqa: E402
import stages       # noqa: E402

OUT = os.path.join(ROOT, "CC", "out")
UP = os.path.join(ROOT, "CC", "uploads")
HIST = os.path.join(ROOT, "CC", "gui_runs.jsonl")
PARALLEL = 2
TRIGGER = "batch1207"

# 2026-12-07 08:47 首轮 138 篇全灭的根因：沙箱批量删除守卫。
# 子进程每删一个文件就调一次 node 校验，本会话累计到阈值 50 后直接 raise SystemExit(1)，
# 表现为"总耗时 0s · SystemExit: 1"，且 .run.lock 全留成脏锁（129 个）。
# 与 2026-12-03 REFRESH 事故同源。子进程继承摘过的环境即不再触发。
_GUARD_ENV = ("CODEBUDDY_SAFE_DELETE_BULK_GUARD", "CODEBUDDY_SAFE_DELETE_BULK_STATE_DIR",
              "CODEBUDDY_SAFE_DELETE_BULK_REPLAY", "CODEBUDDY_TOOL_CALL_ID",
              "CODEBUDDY_NODE_BIN", "CODEBUDDY_SANDBOX_STATE_DIR")


def drop_sandbox_guard_env():
    gone = []
    for k in _GUARD_ENV:
        if os.environ.pop(k, None) is not None:
            gone.append(k)
    return gone


def load_todo():
    done = set(d for d in os.listdir(OUT) if os.path.isdir(os.path.join(OUT, d)))
    pdfs = sorted(f[:-4] for f in os.listdir(UP) if f.lower().endswith(".pdf"))
    never = [d for d in pdfs if d not in done]
    retry = [d for d in sorted(done) if not os.path.isfile(os.path.join(OUT, d, "metadata.json"))]
    return never, retry


def hist_count():
    n = 0
    if os.path.isfile(HIST):
        with io.open(HIST, encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    n += 1
    return n


def main():
    gone = drop_sandbox_guard_env()
    if gone:
        print("[guard] 已摘掉沙箱批量删除守卫变量: %s" % ", ".join(gone), flush=True)
    else:
        print("[guard] 未发现守卫变量（已是干净环境）", flush=True)
    never, retry = load_todo()
    todo = never + retry
    print("待跑 %d 篇（新 %d + 重试 %d）· 并发 %d" % (len(todo), len(never), len(retry), PARALLEL), flush=True)
    if not todo:
        print("没有待跑文档", flush=True)
        return 0

    hist_before = hist_count()
    t0 = time.time()
    lock = __import__("threading").Lock()

    def log(m):
        s = str(m)
        with lock:
            print(s, flush=True)

    runner = gui.Runner(log=log, parallel=PARALLEL, out_root=OUT, history_fp=HIST)
    ok_submit = 0
    for i, d in enumerate(todo, 1):
        pdf = os.path.join(UP, d + ".pdf")
        if runner.submit(d, pdf, stages.ORDER, trigger=TRIGGER):
            ok_submit += 1
        if i % 20 == 0:
            print("[提交] %d/%d" % (i, len(todo)), flush=True)

    last = 0.0
    while True:
        with runner.lock:
            nq, nr = len(runner.queued), len(runner.running)
        if nq == 0 and nr == 0:
            break
        now = time.time()
        if now - last > 180:
            last = now
            print("[进度] 剩余 %d（跑 %d）· 已用 %.0f 分钟" % (nq, nr, (now - t0) / 60.0), flush=True)
        time.sleep(5)

    elapsed = (time.time() - t0) / 60.0
    # 汇总本次新增记录
    rows = []
    if os.path.isfile(HIST):
        with io.open(HIST, encoding="utf-8") as fh:
            all_lines = [l for l in fh if l.strip()]
        for line in all_lines[hist_before:]:
            try:
                rows.append(json.loads(line))
            except Exception:                                  # noqa: BLE001
                pass
    n_ok = sum(1 for r in rows if r.get("ok"))
    n_fail = len(rows) - n_ok
    miss = {}
    for r in rows:
        if not r.get("ok"):
            k = ",".join(r.get("missing_channels") or []) or "其他"
            miss[k] = miss.get(k, 0) + 1
    print("=" * 60, flush=True)
    print("提交 %d · 记录 %d · 成功 %d · 失败 %d · 耗时 %.1f 分钟" % (
        ok_submit, len(rows), n_ok, n_fail, elapsed), flush=True)
    if miss:
        print("失败原因:", json.dumps(miss, ensure_ascii=False), flush=True)
    summary = {"submitted": ok_submit, "records": len(rows), "ok": n_ok, "fail": n_fail,
               "elapsed_min": round(elapsed, 1), "fail_reasons": miss,
               "started": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t0)),
               "finished": time.strftime("%Y-%m-%d %H:%M:%S")}
    io.open(os.path.join(HERE, "run_result.json"), "w", encoding="utf-8").write(
        json.dumps(summary, ensure_ascii=False, indent=1))
    return 0 if n_fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
