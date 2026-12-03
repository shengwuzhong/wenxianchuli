# T-20261203-NOWINDOW — 消除所有控制台黑框弹窗

## 1. 根因

父进程**没有控制台**时（GUI 用 `pythonw` 起、agent 起的 `python.exe` 也在无控制台环境），
Windows 会给**每一个 console 子进程**（`git.exe` / `taskkill` / `cmd.exe` / `python.exe`）
新开一个控制台窗口。**重定向到 PIPE 也挡不住** —— 只有显式 `CREATE_NO_WINDOW`
（或 `DETACHED_PROCESS`）才行。

2026-12-03 两次实证：
1. 清锁脚本逐个 `subprocess.run(["tasklist", ...])` 1161 次 → 上千个黑框（见
   `../T-20261203-JP-REFRESH/INCIDENT-console-flood.md`）；
2. 批处理进程每删一个文件，沙箱守卫起一个 `node.exe` 核对 → 同样逐个子窗口。

## 2. 改动

| 文件 | 改动 |
|---|---|
| `crossproc.py` | 新增 `no_window_kwargs()`：Windows 返回 `{"creationflags": CREATE_NO_WINDOW}`，其它平台 `{}`。全仓唯一出口，带事故说明 |
| `metapy/entity.py` | `_source_commit()` 带上 `**no_window_kwargs()`，并**进程内缓存**（`_SOURCE_COMMIT` 列表；失败也缓存 `"unknown"`）。原来每篇都起一次 `git.exe` |
| `mineru_drive.py` | `_launch()` 的 taskkill 从 `shell=True` 字符串改成 argv + `no_window_kwargs()`（顺带少一个 `cmd.exe`）；MinerU.exe 是 GUI 程序，同样带参数但行为不变 |
| `tools/batch_submit.py` | `kill_tree()` 的 taskkill 带参数；`Popen(pipeline.py)` 把 `CREATE_NEW_PROCESS_GROUP` 与 `CREATE_NO_WINDOW` 按位或（两个标志不冲突）；补 `sys.path` 注入以导入 `crossproc` |
| `pipeline_io.py` | `try_auto()` 的 `shell=True` 外部渠道命令带 `no_window_kwargs()`（shell=True 先起 `cmd.exe`，正是它弹窗） |
| `stages.py` | CLI `serve/web` 带参数；`ui/gui` 改用 `batch_child_python()` 拿到的 `pythonw`（拿不到再退回 `CREATE_NO_WINDOW`） |
| `test_nowindow.py`（新） | 静态扫描 + 缓存用例，见 §3 |
| `AGENTS.md` §8 | 追加一条禁令（原有规则未改）：禁止 `subprocess` 调 `tasklist/taskkill/wmic` 判活，必须起子进程时带 `CREATE_NO_WINDOW` 或用 `pythonw` |

`stages.py` 里还带着上一张卡（T-20261203-JP-REFRESH）的一个修正：子进程**先 `_emit("done")`
再清 `.run.lock`**，否则清锁被沙箱守卫拒绝时整篇被误判失败。两处在同一文件，一并提交。

## 3. 静态闸（test_nowindow.py，7 例）

扫描范围：仓库根 + `metapy/` + `tools/`（跳过 `coordination/`、`俄葡法/`、`out/` 等）。
对每个 `subprocess.run/Popen/call/check_call/check_output/getoutput/getstatusoutput` 调用，
用 `ast.get_source_segment` 取调用源码，必须出现下列之一，否则失败：

```
no_window_kwargs / creationflags / CREATE_NO_WINDOW / DETACHED_PROCESS
```

另有：
- `test_target_files_are_actually_scanned`：防止扫描器空跑（空集合永远绿）；
- `test_no_tasklist_used_for_liveness`：出现 `PID eq`（tasklist 判活）直接失败；
- `SourceCommitCacheTest` 3 例：`_source_commit` 同进程只起 1 次 git、带上 `creationflags`、失败也缓存。

**豁免（本卡允许改动范围之外，已留档待办）**：
- `gui.py`：Integrator 维护，已用 `DETACHED_PROCESS`，不弹窗；
- `tools/eval_corpus25_raw_regen.py`：评估脚本，允许清单里只给了 `tools/batch_submit.py`。

## 4. 实测（`probe_nowindow.py`，用 `pythonw.exe` 跑 = 父进程无控制台）

```
parent: exe=pythonw.exe has_console=0      ← 正是会弹窗的场景
[① entity._source_commit ×2 (git.exe)]            新增控制台窗口=0
[② pipeline_io.try_auto (shell=True → cmd.exe)]   新增控制台窗口=0
[③ batch_submit.kill_tree (taskkill /F /T)]       新增控制台窗口=0
[④ 对照组 CREATE_NEW_CONSOLE]                     新增控制台窗口=0   ← 见下
[⑤ 子进程自述 GetConsoleProcessList]              0
结论: 通过
```

**诚实说明**：④ 对照组（故意用 `CREATE_NEW_CONSOLE`）在本环境里也检不到窗口 —— agent 起的
`pythonw` 子进程自述 `GetConsoleProcessList=0`、`CONOUT$` 打不开，说明这个执行环境本身
不给子进程分配控制台，**无法用它反向验证检测器**。所以"零窗口"只是必要条件，真正的证据是
子进程自述（⑤）与静态闸。桌面级最终确认建议：启动 GUI 跑一小批，肉眼确认无黑框。

## 5. 验收

| 项 | 结果 |
|---|---|
| `unittest test_pipeline test_sweep_locks test_nowindow` | **215 OK（skip 30）** |
| 全量 `unittest discover` | 573 例 **1 失败**：`test_jp_metrics.CorpusRegressionTest.test_journal_vol_residue_reported_globally`（`journal_vol_residue.docs=0` 不再 `> volume_is_issue.docs=6`）—— 这是 T-20261203-JP-REFRESH 重跑后 issue 字段被修好、N巻残留归零导致的**数据断言过时**，与本卡代码无关，且该测试文件不在本卡允许改动范围 |
| `compileall` | 0 |
| golden | 15/15（墙钟 106s） |
| 探针 | 三步真实调用零窗口（见 §4） |

## 6. 回滚

`git revert <本卡 commit sha>`。没有数据侧改动，回滚不需要动 `out/`。
