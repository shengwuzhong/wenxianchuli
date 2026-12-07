# 事故：桌面被上千个黑框堆满（2026-12-03 12:00 前后）

## 现象
用户桌面被上百个同尺寸深色控制台窗口堆叠覆盖，机器卡到无法操作。

## 根因（不是 GUI，也不是批量子进程）
全库刷新收尾时，我用**一次性内联脚本**清扫 `out/` 与 `zones/zone_b/out/` 下的陈旧 `.run.lock`：

```python
out = subprocess.run(['tasklist', '/FI', 'PID eq %d' % pid], ...)   # 每个锁调一次
```

- 锁共 **1161** 个 → `tasklist.exe` 被调 **1161** 次；
- 父进程（agent 起的 `python.exe`）**没有控制台**，Windows 对每个 console 子进程都会
  **新建一个控制台窗口**（默认行为，除非显式 `CREATE_NO_WINDOW`）；
- 于是每清一个锁就多一个黑框，短时间堆满桌面。

三个"不是它"：
- 不是 GUI：`gui.py` 由 `pyw`→`pythonw` 起，PE 子系统是 GUI，不分配控制台；
- 不是 `stages.run_batch`：批量子进程早已通过 `multiprocessing.spawn.set_executable(pythonw)`
  换掉（T-20261203-WB-PADDLE-CONSOLE），实测 `console_procs=0`；
- 不是 `refresh.py` 本身：它只调 `stages.run_batch`。

## 修法（已落地）
1. **新增 `sweep_locks.py`**：判活改走 `workbench_state.pid_alive()`（`OpenProcess` +
   `GetExitCodeProcess`，纯 ctypes）—— **不起任何子进程，零窗口**。
   干跑/`--apply`/`--zone`/幂等；删除失败只记一行，不中断整批。
2. **`test_sweep_locks.py`**：3 例，其中一例是静态闸 —— 用 `tokenize` 剔掉注释/文档字符串后
   断言代码里**没有** `subprocess`/`tasklist`/`Popen`/`os.system`，并必须有 `pid_alive`。
   这样"再写回 tasklist"会直接红。
3. **`AGENTS.md` §8** 增加禁令：禁止用 `subprocess` 调 `tasklist`/`taskkill`/`wmic` 判活；
   必须起子进程时加 `CREATE_NO_WINDOW` 或用 `pythonw.exe`。

## 清理结果
- 首发：A 区 4 个陈旧锁（小批量，窗口没几只）。
- 主犯：清扫 1161 个锁 —— 就是堆屏那一次。
- 善后：`sweep_locks.py --apply --zone B` 清 781 个，复扫再次为 0；`python.exe`/`tasklist.exe`
  进程数归 0，残留 conhost 均为 WorkBuddy 插件自己的（pid/父进程已核）。

## 教训
- **批量循环里禁止起进程**（尤其是判活这种每项都要做的事）。O(1161) 的子进程 = O(1161) 个窗口。
- 一次性的内联脚本同样是生产代码：它跑在用户桌面上，不是跑在沙箱日志里。
- 判活现成实现早就有了（`workbench_state.pid_alive`），我没查就自己造了一个更差的。
