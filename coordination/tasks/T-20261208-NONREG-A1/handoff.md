# T-20261208-NONREG-A1 交接单

- 执行人：deepseek（Integrator）
- 时间：2026-12-08 14:30–15:20
- 依据：本轮调研结论（现行 `qc.py:258-292` 非正规判定只认韩文+英文；日文修正版在未合并分支
  `origin/agent/deepseek/T-20261204-QC-B` 的 `c8fb875`）

## 一、改了什么（A1：只修判据，保留 nonregular 级别）

`qc.py`：

| 位置 | 改动 |
| --- | --- |
| `_non_regular_article(dd, m)` → `(dd, m, pres=None)` | 缓存失效键加入 `metadata.json` mtime（判定现在依赖 pres） |
| `_non_regular_article_impl` | 新增 **pres 分支**：`references/citation_spans/abstract/keywords` 任一 `MISSING` → False（交 bad）；否则要求「有作者 + 正文达标 + 版面里没有任何分段标签」 |
| 新增 `_NONREG_REF/_KW/_ABS/_SECTION` | 分段词表补日文：`要旨/概要/抄録/キーワード/参考文献/文 献/Key Words/參考文獻/참고문헌`；`References` 改为行首锚定（正文里的 "see references" 不再算文献区） |
| 两参兜底路径 | 保留（旧单测/诊断），分段词表换成 `_NONREG_SECTION` |
| `qc.py` 调用点 | `_non_regular_article(dd, m, pres)` |

`test_pipeline.py`：新增 `NonRegularArticleATest` 6 例（pres MISSING 两例、日文标签兜底、PRESENT 不再否决、pres 路径看标签、`_qc_of` 传参防回归）。

## 二、验证

| 项 | 结果 |
| --- | --- |
| `python -m unittest test_pipeline` | **211 例 OK**（31 skip） |
| 迁移矩阵（改前 vs A1，2181 篇） | `nonregular→bad` **184**、`nonregular→nonregular` 109、`bad→nonregular` 1（正文里的 "see references" 不再误当文献区，属精度提升） |
| 全库实测（改后，2184 篇） | **bad 1442 / ok 594 / nonregular 148**（改前 nonregular 约 293） |
| 184 篇重点样本 | 用真实 `qc.qc_of` 复核：**0 篇仍是 nonregular** |
| 样本 `00196_jtwmu` / `01609_manms` | `nonregular` → `bad`（摘要未抽到，属真缺陷） |
| 样本 `00165_jjsre` | 仍 `nonregular`：其「要旨/文献」是正文用词（「外国文献紹介」「この論文の要旨は…」），不是小节标题，判定正确 |

## 三、风险

- `bad` 从约 1293 增至 1442（+149），看板「未通过」变多：这是把原先被 `nonregular` 洗白的真实缺项还原为缺陷。
- nonregular 148 篇里仍可能混有「正规论文但只有非内容字段缺失」的情况（无 `doc_class` 时无法区分版面类型）——属 A2 范围。
- GUI 筛选/标签/`why.py`/`meta_diff.py` 均按 level 名消费，A1 未改级别名，**无需同步改动**。
- qc 是实时计算，**不需要回刷 out/**；重启 GUI/重跑质检即生效。

## 四、遗留（A2）

完整 B-1（`c8fb875`）：去掉 `nonregular` 级别、引入 `doc_class`/`type_special`/`integrity`/`auto_note`，
并同步 `gui.py:979/1099`、`why.py:126`、`meta_diff.py:140`、`test_pipeline.py:603-608`。约 300+ 行，独立任务。

## 五、产物

- `coordination/eval/nonregular_migration.py`：改动前的迁移矩阵脚本（只读）
- `coordination/eval/nonregular_migration.json`：迁移明细（184 条变动）
- `coordination/eval/nonregular_after_a1.json`：改后全库分布 + 148 篇 nonregular 清单
