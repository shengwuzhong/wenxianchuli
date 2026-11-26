# T-20261126-NDL-VERIFY — NDL 卸载复核（变基需求已消失）

## 本次模型

- 真实模型：**未调用**（本任务不涉及 LLM；未读取任何 API key）。
- 参考：被测代码链路对应的生产模型仍是 `zjlab-maas` / **DeepSeek-V4.1-Flash**（见
  `coordination/eval/ner_p2_ab_report.md`），本任务与模型行为无关。

## 变基策略：为什么没有 rebase

指令给的起点是 `agent/workbuddy/T-20261125-NDL-UNINSTALL`（`31f80b7`），做法是
"merge main 或 rebase 到 `29ad9de`"。实测：

```
git merge-base agent/workbuddy/T-20261125-NDL-UNINSTALL main  ->  31f80b7
git merge-base --is-ancestor 31f80b7 main                    ->  YES
```

即 **`31f80b7` 已经是 main 的祖先**（main 日志里 `31f80b7 chore(ndl): 卸载 NDLOCR-Lite…`
在列）。这条分支相对 merge-base 的 diff 为空，rebase/merge 是 no-op，不存在冲突文件。

因此本任务不做形式上的 rebase，改为做两件有实际价值的事：

1. **残留复核**：确认后续合入的实体链 10 任务、META-LANG、NER-P2 没有把 NDL 渠道带回来；
2. **回归闸门**：把"卸载后的形状"写成测试，防止第 4 渠道静默复活。

分支 `agent/workbuddy/T-20261126-NDL-VERIFY` 从 `main`（`29ad9de`）切出，只新增
测试与任务记录，**未改任何生产文件**。

## 残留复核（逐文件）

扫描 token：`KCI_NDL` / `ndl_shadow` / `__ndl` / `ndlocr` / `"ndl"` / `'ndl'`。

| 文件 | 结果 | 说明 |
|---|---|---|
| `pipeline.py` | clean | `CH_ORDER = ("mineru","dots","paddle")`；原 `chans.setdefault("ndl")`、`raw/ndl` 探测、jobs 的 ndl 适配项均无 |
| `merge_out.py` | clean | `CH` 仍是三家；`render_channels()` / `adapt_channel` 无 ndl 分支 |
| `pipeline_io.py` | clean | `scan_inbox` 无 `__ndl`；文件里唯一的 "ndl" 是 `HTTPSHandler` 的子串，误命中 |
| `viewer.py` | clean | `_CMP_DOT` / `_CMP_CN` / `chs = ("mineru","dots","paddle","pdf_text")`，第 4 列是原文件不是渠道 |
| `stages.py` | clean | 无 ndl 阶段/预设 |
| `gui.py` / `webapp.py` / `app.js` | clean | 三渠道列，无第 4 列 |
| `ner_lite.py` | clean | 仅提示词里的 "NDL Search"（书目库，用于排除误抽），非渠道 |
| `start.bat` / `start.sh` / `requirements.txt` | clean | 无 NDLOCR 启动项/依赖 |
| `channels.json` | clean | 顶层键 `mineru/mineru_api/dots/paddle/auto/paddle_api/dots_api/llm/...`，无 `ndl`（按要求未改动此文件） |

`metapy/entity.py` 里的 "NDL Search" 是数据集负例词表（防把书目库当科学数据集），
与渠道无关，保留是对的。

## `tools/ndl_shadow.py` 的去留

- 现状：**不在仓库**（`git cat-file -e main:tools/ndl_shadow.py` → GONE）。
- 它在 `31f80b7` 中随 NDL 一起删除，内容已归档到该提交的 coordination 备份目录
  （diff 里 `.../tools__ndl_shadow.py` 为归档副本），恢复说明见
  `coordination/tasks/T-20261125-NDL-UNINSTALL` 的 RESTORE 记录。
- 结论：**保持删除**。它是 NDL 本地产物的影子比对工具，渠道没了即无用；闸门测试
  断言它不得回到 `tools/`。

## 新增闸门：`test_ndl_uninstall.py`（7 例）

| 用例 | 断言 |
|---|---|
| `test_no_ndl_channel_tokens_in_active_code` | 13 个活跃文件都不含 6 个实现级 token |
| `test_ndl_shadow_tool_is_gone` | `tools/ndl_shadow.py` 不存在 |
| `test_merge_out_channels` / `test_gui_channels` / `test_pipeline_channel_order` | `CH` / `CH_ORDER` 都是 `("mineru","dots","paddle")` |
| `test_viewer_columns_have_no_ndl` | viewer 列元组是三家 + `pdf_text` |
| `test_channels_json_has_no_ndl_section` | `channels.json` 无 `ndl` 键（缺失则 skip） |

不把 "NDL Search" 写进敏感词：那是提示词里的书目库负例，误伤会让闸门变噪声。

## 测试输出

```
python -m unittest test_ndl_uninstall.py
Ran 7 tests in 0.012s
OK

python -m unittest discover -s . -p "test_*.py"
Ran 215 tests in 8.075s
OK (skipped=30)
```

（main 基线 208 passed / 30 skipped，本分支 +7 → 215，0 失败；"不少于 208" 满足。）

## 未改动 / 遗留

- 未改 `out/`、`uploads/`、`channels.local.json`、`channels.json`、`pipeline.py`、
  `ner_lite.py`、`AGENTS.md`、coordination 脚本。
- 已生成的旧产物里若仍有 `raw/<doc>__ndl/` 或 `merged.json` 的 `channels.ndl` 键，
  属 `out/`/`raw/` 遗留数据，不在本次范围；viewer 只渲染三家，不会显示第 4 列。
- 本分支与 `T-20261126-NERP2-TESTS`（A）只碰不同的测试文件，无冲突。
