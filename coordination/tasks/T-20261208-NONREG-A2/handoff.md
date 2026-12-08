# T-20261208-NONREG-A2 交接单

- 执行人：deepseek（Integrator）
- 时间：2026-12-08 14:45–15:05
- 前置：A1（`96d95ad`，pres 四态 + 日文分段词表）
- 参考：未合并分支 `origin/agent/deepseek/T-20261204-QC-B` 的 `c8fb875`（B-1）

## 一、改了什么

### 1. `qc.py`（`d3a86fd`）

| 位置 | 改动 |
| --- | --- |
| 新增 `doc_class_of(doc, dd, meta, scan=None)` | 类型优先取 `metadata.document_type`（article/multi_abstract/toc/cover/program/magazine/announcement），仅 `article` 时再做 `_book_review` / `_EDITORIAL`（巻頭言/編集後記/序文）兜底 |
| 新增 `_DOC_CLASS_ZH` | 类型中文名，用于标签后缀 |
| `_qc_of` | 计算 `doc_class` / `type_special = doc_class != "article"`；新增内部 `pack()`，所有返回都带这两个字段；**删除 `nonregular` 分支**（论文缺项直接 `bad`）；label 自动追加 `· 类型` |

### 2. `gui.py`（`df009bb`）

| 位置 | 改动 |
| --- | --- |
| 筛选下拉 | `非正规` → **`特殊类型`**（按 `qr.type_special` 过滤） |
| `_row_tag` | `level == "nonregular"` → `qr.get("type_special")`（蓝标，`qc_nonregular` tag 复用） |
| 说明 | 级别 `bad` 仍优先红标；类型蓝标只在非 bad 时显示 |

### 3. `why.py`（`df009bb`）

- 判词表去掉 `nonregular`（不再产生），补 `warn`；
- 新增「文献类型: xxx（类型独立于红绿）」一行。

### 4. `test_pipeline.py`（`df009bb`）

- GUI 筛选用例改为 `type_special=True` + 筛选「特殊类型」；
- 新增 3 例：`doc_class_of` 取 `document_type`、`_qc_of` 返回 `type_special` 且级别不变、论文缺项仍 `bad`。

## 二、验证

| 项 | 结果 |
| --- | --- |
| `python -m unittest test_pipeline` | **213 例 OK**（31 skip） |
| `nonregular` 级别 | 代码中不再产生（`_qc_of` 无该分支） |
| 全库分布 | 见 `coordination/eval/nonregular_after_a2.json`（`levels` 应无 nonregular；`doc_class` 按 document_type 分桶） |
| 类型来源 | metadata 已有 `document_type`：article 2082 / multi_abstract 74 / toc 11 / program 9 / cover 7 / magazine 3 / announcement 2（2188 篇） |

## 三、风险

- 级别集合变为 `{"", warn, bad, novol}`；外部脚本若硬编码 `nonregular` 会读不到（`meta_diff.py:140` 仍兼容旧值，不会报错，但该分支已成死代码）。
- GUI 旧筛选值「非正规」被「特殊类型」取代；如有外部脚本设置 `filter_var="非正规"` 需同步改。
- `_non_regular_article()` 仍保留（单测/诊断用），但**不再参与级别判定**，属弃用函数。
- `bad` 覆盖了原先 `nonregular` 的缺项文档（与 A1 的 148 篇口径衔接：这 148 篇中字段齐全者现在为「通过 + 特殊类型」）。

## 四、事故记录（重要）

14:45 左右，工作区被**其它会话**执行了还原：`HEAD` 从 `96d95ad` 推进到 `ca02a3b`，我正在改的
`qc.py/gui.py/why.py/test_pipeline.py` 未提交内容被 `git restore` 清空（`git diff HEAD` 变空，
qc.py mtime 恰为 14:45:42）。已确认 A1（`96d95ad`）是 HEAD 祖先、未丢失；A2 重做后拆成
`d3a86fd`（qc 核心）+ `df009bb`（gui/why/测试）两次提交，避免再次被整批还原。

**建议**：共享主工作区时，长任务要「小步提交」，不要攒大改动；A2 之后的改动请尽快 commit。

## 五、遗留

- `c8fb875` 里的 `integrity_of`（页数/渠道/阶段闸门）与 `auto_note` 未移植——属 B-1 的增强项，可另开任务；
- `meta_diff.py:140` 的 `nonregular` 判断可清理；
- GUI 看板需要重启才加载新代码。
