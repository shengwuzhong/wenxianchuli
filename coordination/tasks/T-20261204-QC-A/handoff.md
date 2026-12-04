# T-20261204-QC-A — A 版非正规判定收敛

## 范围

- 只做 A 版最小修补，不拆 B 版三层结构。
- 覆盖 A/B 两库 live + 两库 archive 重评；不改 `out/` 产物，不重跑抽取阶段。
- 所有 `absent_in_source` 的展示文案统一为「原文未见」。

## 改了什么

- `qc.py`
  - 统一 `_REF_LABEL` / `_KW_LABEL` / `_ABS_LABEL`，补日文/空格写法（`参考文献`、`文 献`、`Key Words`、`要旨`、`概要`、`抄録`、`キーワード`）。
  - 摘要标签改行首锚定，避免正文「概要」误判；只有英文 `Abstract` 时不判日文摘要未抽到。
  - `doc_class` 类型闸门：`article` 类型永不 `nonregular`；`nonregular` 只描述非论文版面（講演概要/目次/表紙/書評/巻頭言等）。
  - `nonregular` 只否决 `missing`，不再因 `present` 误杀；`article` 由类型闸门挡。
  - `presence`：全文机构反证；`journal_proceedings` 的期刊/卷/期按原文未见；单页+主要实体的书目字段按原文未见/未检测；单页无主要实体标 `warn`。
  - 完整性闸门：页数/渠道/阶段不完整 → `warn`，不硬判 `bad`/`nonregular`。
  - 缓存键加 `metadata.json` mtime 与绝对路径；`clear_cache` 同时清 `_BODY/_SCAN/_NONREG`。
  - `qc_of_dir()` 支持归档布局 `archive/<doc>/out`。
- `gui.py`
  - `auto_note` 接入备注列与备注对话框（人工备注优先，自动说明只读）。
  - 新增「类型特殊」筛选（按 `doc_class`）。
  - 已归档列表显示 `qc_level_v2` / `auto_note`，旧 `note` 作历史。
- `viewer.py`
  - 四态文案改「原文未见」；实体清单后加「原文未见/未检测」摘要。
- `archive.py`
  - 归档快照新增 `doc_class` / `auto_note` / `presence`。
- `why.py`
  - 打印 `doc_class`、`integrity`、`auto_note`。
- `tools/qc_replay.py`：A/B live 全库只读重放（输出到 TEMP，避免写 coordination）。
- `tools/archive_qc_review.py`：A/B archive 重评；默认 dry-run，`--apply` 才写，带备份/MANIFEST/RESTORE。
- 测试：新增 `test_qc_nonregular_a.py`；更新 `test_viewer_entity.py` 文案与 `test_pipeline.py` 备注/筛选断言。

## 只读重放结果（A/B live，3,852 篇）

| 口径 | bad | pass | nonregular | warn | no_meta |
|---|---:|---:|---:|---:|---:|
| 旧 | 2,673 | 595 | 578 | 0 | 6 |
| 新 | 2,760 | 1,065 | 13 | 8 | 6 |

- `article` 类型 `nonregular` = 0。
- 旧 578 篇 nonregular：208 转 pass、360 转 bad、7 仍类型特殊、3 转 warn。
- 新 13 篇 nonregular 全是 editorial/multi_abstract/toc/program/magazine，按类型标签显示，不再当缺陷。
- 新 bad 比旧净增 87；主要来自旧 nonregular 中转出的 360 篇（需人工抽检是否真缺项）。

## 归档重评（已 apply）

- A archive 444 篇：nonregular→bad 249、→pass 81、→warn 44、→nonregular 9；bad→bad 60、bad→warn 1。
- B archive 345 篇：nonregular→bad 207、→pass 62、→warn 25、→nonregular 3；bad→bad 48。
- 回写字段：`auto_note`、`doc_class`、`presence`、`qc_level_v2`、`qc_issues_v2`、`reviewed_at`、`review_task`；旧 `qc_level/qc_issues/note/reason` 不变（已逐项断言，0 差异）。
- 备份：`coordination/backups/T-20261204-QC-A/archive_index/{A,B}/before.json` + `MANIFEST.json` + `RESTORE.md`。
- 回写后 v2：A 444 篇（bad 309 / pass 81 / warn 45 / nonregular 9）；B 345 篇（bad 255 / pass 62 / warn 25 / nonregular 3）。旧字段逐项断言无差异。
- 人工复核队列：`coordination/eval/qc_a_review_queue_20261204.csv`（816 行：live 360 + archive 456）；汇总 `coordination/eval/qc_a_summary_20261204.json`。

## 验证

- `python -B -m unittest -v test_qc_nonregular_a.py`：7/7 OK。
- `test_viewer_entity.py`：25/25 OK。
- `test_pipeline.py`：205 tests，1 error 为 sandbox 下 multiprocessing Pipe 权限（`test_spawn_child_gets_no_console`），与本次改动无关；其余 OK。
- 全库重放输出在 `%TEMP%/qc_replay_A2.json`、`%TEMP%/qc_replay_B2.json`。

## 遗留

- 360 篇 live「旧 nonregular→新 bad」+ 456 篇 archive「旧 nonregular→新 bad」需要人工复核；`tools/qc_replay.py` 的 rows 里有 presence/auto_note 可直接筛。
- 未提交 Git：本机未找到 Git 可执行文件（`coordination/git.cmd` 指向路径不存在），待恢复 Git 后按协作协议提交。
