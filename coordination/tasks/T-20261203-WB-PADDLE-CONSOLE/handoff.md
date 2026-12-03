# T-20261203-WB-PADDLE-CONSOLE · handoff

批处理两件小修：**paddle 主备 key 自动切换**（pipeline_io.py）+ **批量子进程不弹控制台**（stages.py）。
分支 `agent/workbuddy/T-20261203-WB-PADDLE-CONSOLE`，基线 `530c0bb`（本卡 chore）。

## 0. 验收

| 项 | 要求 | 实测 |
|---|---|---|
| golden | 15/15 | **15/15**（`python golden.py run --ws main`，墙钟 10.6s，exit 0） |
| unittest | 全绿 | **562 OK / 33 skip**（新增 12 例：`PaddleKeyFallbackTest` 7 + `BatchConsoleTest` 5） |
| compileall | 0 | **0**（pipeline_io.py / stages.py / test_pipeline.py） |

---

## 1. paddle 主备 key 自动切换（pipeline_io.py）

### 做了什么

| 位置 | 内容 |
|---|---|
| `_paddle_keys(meta)` | 读 `paddle_api.token`(主, key#1) / `paddle_api.token_fallback`(备, key#2)，空值去重（两把相同时只留主） |
| `_paddle_http_auth(err)` | HTTPError 判定：**401/403/429** 一律算；400/402 需响应体命中鉴权/额度词 |
| `_PADDLE_AUTH_RE` | JSON `msg`/`errorMsg` 的鉴权/额度文案（`unauthorized|invalid token|expired|quota|rate limit|鉴权|额度|过期|失效…`） |
| `PaddleAuthError` | 与网络错误分开的一类异常。`_net_retry(..., fatal=)` 命中它**立刻抛出**，不再走 5 次退避 |
| `fetch_paddle_api` | 外层按 `_paddle_order()` 逐把 key 跑「提交→轮询→下载→落页」；鉴权失败换下一把，**最多换一次** |
| 轮询期 | `except PaddleAuthError: raise` —— 轮询中 key 失效不许被"网络抖动继续轮询"吞掉，改为换 key 重新提交 |
| `_paddle_key_remember/_pref` | 成功的 key 记到 `.workbench/paddle_key.json`（`{sig: sha256 前16, n: 1|2, ts}`），下一篇**先**用它能用的那把 |
| `ENV_KEYS` | 新增 `("paddle_api","token_fallback") -> PADDLE_API_TOKEN_FALLBACK`（备 key 也能按账号从环境注入） |

### 为什么状态要落盘（而不是进程内变量）

批处理是 **一篇一子进程**（`stages.run_child` → `run_batch` → spawn），进程内记忆活不过一篇。
不落盘就有「每篇都先撞一次失效 key」——正是卡上要避免的。文件只有 sha256 指纹 + 序号 + 时间戳，
**没有 token 明文**；`os.replace` 原子替换，多篇并发后写者覆盖即可；12h TTL 到期后宁可再撞一次主 key，
免得长期赖在备用上。`.workbench/` 已在 `.gitignore`（第 7 行），不入库。

### 文案与日志口径（不落 token）

```
日志:   paddle job J-1 已提交(key#1), 轮询中...
        paddle key#1 鉴权/额度失败(HTTP 401 invalid token), 换 key#2 重试
        paddle key#2 可用, 本机后续篇优先用它
抛错:   RuntimeError("paddle 主/备 key 都失败(key#1 HTTP 401 invalid token; key#2 HTTP 403 ...)")
```

所有日志与异常都过 `_paddle_scrub()`：真出现 token 明文会替换成 `***`。
测试 `test_both_keys_fail_message_and_no_plaintext` 断言日志、异常、状态文件三处都没有两个 key 的字面值。

### 单 key 的退化行为

只配了一把 key 时：不切换，401 只试一次就抛 `paddle key 失败(key#1 HTTP 401 …)`（**比改动前快 60s**：
旧路径 `_net_retry` 会为一把死 key 睡满 4+8+16+32s）。

### ⚠ 环境事实（必须知道）

`channels.local.json` **在本卡进行中被外部改动过**：09:06 我读到 `paddle_api.token + token_fallback` 两把，
**09:14:18** 文件被改写，`token_fallback` 已不在文件里（现在只有 `token/queue_timeout/run_timeout/model`）。
该文件是三个 worktree 的硬链接（nlink=3），按卡上要求**我没有动它**。
→ 现在跑批量会走「单 key」分支，切换逻辑处于待用状态；要把切备用真正用起来，需要把 `token_fallback` 配回去。
代码与测试对 1 把 / 2 把 key 都覆盖。

---

## 2. 批处理不弹控制台（stages.py）

### 选型：pythonw，而不是 CREATE_NO_WINDOW

| | pythonw（采用） | CREATE_NO_WINDOW |
|---|---|---|
| 实现方式 | `multiprocessing.spawn.set_executable(pythonw.exe)` | 必须注入 `CreateProcess` 的 `creationflags` |
| 可行性 | 官方钩子；`popen_spawn_win32.Popen.__init__` 每次 spawn 现读 `spawn.get_executable()`（stdlib 源码可查） | `popen_spawn_win32` 里 `_winapi.CreateProcess(python_exe, cmd, None, None, False, 0, ...)` 把标志**写死 0**，不对外暴露 |
| 代价 | 要猴补 `_winapi.CreateProcess`（改 stdlib 内部，Python 升级即脆），且要对 `CreatePipe/CloseHandle` 做转发 shim |
| 效果 | 子进程是 GUI 子系统 → 永不分配/继承控制台 | 同样是"不分配"，但换的是标志不是解释器 |

结论：**换解释器**比**改 stdlib 内部**稳，代码量也小一个数量级（stages.py 净增 55 行，全是注释+两个小函数）。

### 代价（已评估，可接受）

pythonw 子进程 `sys.stdout/stderr is None`。本项目子进程 `_child_entry` **第一件事**就是把
stdout/stderr 换成一个写进 `mp.Queue` 的 TextIO（日志一路不丢）。唯一损失是 bootstrap 阶段
（模块 import 就崩）的 traceback 会静默 —— 那种情况本来就只能看 exitcode，与"父进程本来没控制台"时一致。
排查时可用 `KCI_BATCH_CONSOLE=1` 强制退回 python.exe。

### 证据

`coordination/tasks/T-20261203-WB-PADDLE-CONSOLE/probe_console.py`（真起子进程，可复跑）：

```
python      : C:\Users\zj\AppData\Local\Programs\Python\Python311\python.exe
pythonw 候选: C:\Users\zj\AppData\Local\Programs\Python\Python311\pythonw.exe
default  -> stdout_is_none=False console_procs=6 CONOUT$=可打开  exe=python.exe  exitcode=0  0.2s
pythonw  -> stdout_is_none=True  console_procs=0 CONOUT$=打不开  exe=pythonw.exe exitcode=0  0.2s
```

`GetConsoleProcessList` 是判别项：0 = **没有任何控制台**（Windows 就不可能给它开窗口），
对照组 python.exe 挂在父进程的控制台上（6 个进程）。
`GetConsoleWindow` 在 ConPTY 下恒为 0，**不能**当判据（踩过）。同样的断言写进了
`test_spawn_child_gets_no_console`，在 CI/本机都能跑（无 pythonw 时 skip）。

### 人工验证（GUI 侧，可选）

1. `start.bat` 起工作台（pythonw，本来就无控制台）；
2. 选 3 篇点批量重跑 → 任务栏/桌面**不应**再逐个闪黑框；
3. 想复现旧现象：设 `KCI_BATCH_CONSOLE=1` 再用"无控制台的 python.exe"起批量（如计划任务 DETACHED），
   每篇会闪一个窗口。

---

## 3. 回归过程中撞到的环境问题（不是本次改动引起）

1. 机器上 **GUI 正在跑批**：`pythonw.exe gui.py` PID 26668，09:14:35 启动，09:24–09:30 仍在持续 spawn 子进程。
2. golden 首跑（09:23 左右）被 `[safe-delete][SAFE_DELETE_BULK_GUARD_ERROR] state lock timeout` 打断
   （15 篇里 14 篇子进程 exit 1）。这是 WorkBuddy 沙箱的 safe-delete 批量守卫：锁目录
   `stateRoot/<sessionHash>/.lock`，`LOCK_TIMEOUT_MS=2000`，陈旧锁要 5 分钟才回收；首跑被 SIGTERM 后
   留下的锁把第二跑全卡死。**与 pipeline_io/stages 的改动无关**。
3. 第三跑：14/15，唯一失败的 `9_1` 是 `exit 3221225786`（0xC000013A = 被 Ctrl-C 打断）——守卫的 node helper
   被外部中断，同样与业务代码无关。
4. 第四跑：**15/15 全过**（`/tmp/golden_run3.log`）。

---

## 4. 回滚

```
git revert <本卡 commit>          # 只动 pipeline_io.py / stages.py / test_pipeline.py
```

本卡**没有写 out/**（golden 自己重算了那 15 篇的元数据段，值不变，`_metadata_pre_golden.json` 是它自带的上一次快照）。
`channels.local.json`、`qc.py`（工作区里他人未提交改动）**未动、未提交**。

## 5. 留给下一轮的

- `channels.local.json` 的 `token_fallback` 需要重新配上，否则主备切换没有备可切（见 §1 环境事实）。
- `stages._child_entry` 里的 `job["paddle_token"]`（分区账号）目前没有配套的"分设备 key"字段；
  `PADDLE_API_TOKEN_FALLBACK` 已留好环境变量入口，将来 `accounts.json` 加字段即可接上。
- `try_auto()`（`pipeline_io.subprocess.run(cmd, shell=True)`）在无控制台父进程下同样会弹窗；
  当前 `channels.json` 的 `auto.cmd` 全为空，暂不影响。要彻底根治可在那处补 `creationflags=CREATE_NO_WINDOW`。
