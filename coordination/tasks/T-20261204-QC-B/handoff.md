# T-20261204-QC-B — B-1 类型/级别拆分

## 目标

- `qc_level` 只表达通过/待定/缺项，不再有 `nonregular`；
- 文献类型由 `doc_class` + `type_special` 单独表达；
- 工作台新增「类型」列，筛选「类型特殊」；
- 归档 v2 重跑，旧 `nonregular` 兼容为「通过 + 类型」或按字段真实缺项判 bad。

## 改动

- `qc.py`
  - `_pack()` 增加 `type_special`；`level` 不再返回 `nonregular`；
  - `DOC_CLASS_ZH` 对外导出；
  - `_non_regular_article` 降为诊断函数，不参与 level；
  - `nonregular` 分支删除；类型特殊缺项直接 bad，字段齐全直接 pass。
- `gui.py`
  - 文档视图新增「类型」列（第 4 列），普通论文留空；
  - 筛选改为「类型特殊 / 免卷」，移除「非正规 / 特殊」；
  - 去掉蓝色 `qc_nonregular` 行色；
  - 备注列索引 9（第 11 个 tree 列），双击编辑列号 #11；
  - 已归档列表新增「类型」列，`nonregular` 旧 v2 兼容为「通过」。
- `archive.py`
  - 快照增加 `type_special`。
- `why.py`
  - `nonregular` 仅作旧档兼容；打印 doc_class/integrity。
- `tools/qc_replay.py`
  - 指标改为 `type_special`，保留 `nonregular` 仅作归零检查。
- `tools/archive_qc_review.py`
  - 回写 `type_special`，保留 `qc_level_a`（A 版旧 v2）。
- 测试
  - `test_qc_nonregular_a.py` 改为 B 口径：类型特殊不是级别；
  - `test_pipeline.py` 类型列/筛选/备注索引更新。

## 验证结果

- `test_pipeline.py`：205 tests OK（skipped=30）。
- `test_viewer_entity.py`：25/25 OK。
- `test_qc_nonregular_a.py`：7/7 OK。
- live 全库重放（A 2037 + B 1809 = 3846 篇）：
  - bad 2767 / pass 1065 / warn 8 / no_meta 6；
  - `type_special` 192；
  - `nonregular` **0**；
  - `article_type_special` 0。
- archive apply（A 444 + B 351 = 795 篇）：
  - A v2：bad 318 / pass 81 / warn 45；type_special 55；
  - B v2：bad 264 / pass 62 / warn 25；type_special 28；
  - `nonregular` v2 **0**。
- 汇总：`coordination/eval/qc_b_summary_20261204.json`。
- 类型特殊清单：`coordination/eval/qc_b_type_special_20261204.csv`。
- 备份：`coordination/backups/T-20261204-QC-B/archive_index/{A,B}/`（before/MANIFEST/RESTORE；旧字段逐项断言 0 差异）。

## 迁移状态（2026-12-04）

- Git 已恢复：官方 MinGit 2.56.1（winget，无管理员），入口 `coordination\git.cmd`。
- QC-B patch 已导出：`coordination/patches/T-20261204-QC-B.patch`。
- 已在 `.worktrees/deepseek` 基于本地 `main` 建 `agent/deepseek/T-20261204-QC-B`，patch `git apply --check` 通过并已应用。
- 该 worktree 验证：
  - `test_pipeline.py` 204 tests OK（skipped=30；比主工作区少 1 个，差异来自分支基线）；
  - `test_qc_nonregular_a.py` 7/7 OK；
  - `test_viewer_entity.py` 25/25 OK；
  - `ner_lite.selfcheck()` OK。
- **尚未 commit**：按第 1–2 步停在“已迁入、已验证”，等确认后再提交。

## 遗留

- 与 A 版相比 bad 从 2760 → 2767（A 区 7 篇旧 nonregular 转 bad）；B 区 6 篇旧 nonregular 已归档，进入 archive。
- 人工复核队列仍以 A 版的 816 行为基础；B 版新增的类型特殊清单见上。
- 主工作区仍在 WorkBuddy 分支 `agent/workbuddy/T-20261203-WB-PADDLE-CONSOLE`，其上 QC-B 改动未清除；正式提交以 `.worktrees/deepseek` 的 `agent/deepseek/T-20261204-QC-B` 为准。
