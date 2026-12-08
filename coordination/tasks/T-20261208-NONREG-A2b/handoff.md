# T-20261208-NONREG-A2b 交接单（完整性闸门 + 自动说明）

- 执行人：deepseek（Integrator）
- 时间：2026-12-08 15:05–15:30
- 前置：A2 核心（`d3a86fd` + `df009bb`），A1（`96d95ad`）
- 来源：未合并分支 `c8fb875:qc.py:240-278`（integrity_of）、`:490-544`（auto_note）

## 一、改了什么（`c00b2ff`）

### qc.py

| 新增 | 作用 |
| --- | --- |
| `_page_counts(dd)` | unified / 渲染 / summary 三路页数 |
| `_channels_present(dd)` | 已落地的 OCR 渠道目录（`raw/<ch>` 或 `raw/<ch>_api`） |
| `integrity_of(doc, dd, meta, run_state)` | 完整性闸门：无 metadata、页数不一致、summary 不一致、无渠道且无 unified、阶段失败（`run_state.stages` 里 refs/frefs/cspan/front/abs/issue = fail）、缺渠道 |
| `main_entity_present(pres)` | 机构/基金/软件/数据集任一 `PRESENT` |
| `_auto_note_of(meta, pres, doc_class, integrity)` | 自动说明：类型、未完成原因、原文未见（实体/文献/卷期/仅英文摘要…）、单页说明 |

`_qc_of` 变更：

1. 签名 `(doc, out_dir, ner_root, run_state=None)`；公开 `qc_of` 同步加 `run_state`。
2. 完整性不达标 → `warn`（`? 未完成（原因）`），**不硬判 bad**。
3. 无缺项时新增单页闸门：`single_page` 且 `entity_ok is True` 且四类实体全无 → `warn`（`? 单页未见主要实体`）。
4. 返回值新增 `integrity`、`auto_note`（标签仍带类型后缀）。

### gui.py

`_qc_load` 调 `qc_of(..., run_state=(self.hist.get(doc) or [None])[-1])`，把最近一次运行记录交给阶段失败判定。

### why.py

增加「自动说明」一行。

### test_pipeline.py

新增 4 例：页数不一致、单页完整性 ok、未完成 → warn、auto_note 含类型；全量 **217 例 OK**。

## 二、全库实测（2205 篇）

```
levels:  bad 1607 / ok 598        ← 无 warn（当前语料没有完整性不达标的文档）
doc_class: article 2079 / multi_abstract 74 / editorial 20 / toc 11
           program 9 / cover 7 / magazine 3 / announcement 2
with_auto_note: 2186
```

结论：完整性闸门对现库**零副作用**（没有页数不一致/缺渠道的文档），属**预防性**保护；等出现半截产物或阶段失败时会落 `warn` 并在 `auto_note` 里说明。

## 三、风险 / 注意

- `warn` 档现在包含「未完成」和「单页未见主要实体」两类原因；GUI「待定」筛选会同时显示。
- `run_state` 依赖 `gui_runs.jsonl` 最后一条记录；CLI/归档预览不传时只看产物。
- 自动说明只进返回值和 `why.py`，**不写 metadata.json**。
- 需重启 GUI 生效。

## 四、提交

- `c00b2ff` feat(qc): 完整性闸门 + 自动说明 A2b
- 分布：`coordination/eval/nonregular_after_a2b.json`

## 五、遗留

- `integrity_of` 的 `missing_channels` 只在 `run_state` 里判断；`pipeline.channel_status` 的缺渠道信息未接入（可作为下一步）。
- `meta_diff.py:140` 的 `nonregular` 兼容分支可清理（已无生产者）。

## 六、A2c 补充（2026-12-08 15:10，提交 `2fc074b`）

1. **缺渠道接入闸门**：`integrity_of` 对「已有渠道目录」的文档调用 `pipeline.channel_status(dd)`，
   `missing` 非空 → reasons 加 `缺渠道:x`。只对 `_channels_present(dd)` 非空的文档判断，
   避免 `raw/` 被清理的老产物误报。
2. **实测**：全库 `channel_status` 的 `missing` 目前**为空**（`dots` 在配置里是 disabled），
   所以没有文档新增 warn——闸门为预防性。此前一次抽样见到 `09068` 缺 paddle，是配置变更前的状态。
3. **meta_diff 清理**：`QC 恶化表`判据由 `("", "ok", "nonregular")` 改为 `("", "ok")`，文档串同步。
4. **测试**：新增「缺渠道」用例（mock `pipeline.channel_status`），全量 **218 例 OK**。

## 七、A2d 清理（2026-12-08 15:20，提交 `2aebc02`）

1. **删除 nonregular 死代码**：`qc.py` 移除 `_non_regular_article` / `_non_regular_article_impl` /
   `_NONREG_CACHE` / `_NONREG_REF|KW|ABS|SECTION`（约 80 行）。A2 后已无生产者与消费者。
2. **迁移脚本自洽**：`coordination/eval/nonregular_migration.py` 改为本地实现历史规则
   （`legacy_nonregular`），仍可复现「旧规则 vs A1」的迁移矩阵；smoke 20 篇通过。
3. **GUI 筛选改名**：`特殊`（novol 免卷期刊）→ **`免卷`**，与 `特殊类型`（doc_class）区分；
   节流条件里的旧 `非正规` 一并修正。
4. **测试**：删除 6 个针对已删函数的用例（A1 的 pres 用例 5 个 + skipped 类里旧 nonregular 用例），
   全量 **212 例 OK（30 skip）**。
