# T-20261126-NERP2-TESTS — NER-P2 回归测试

## 本次模型

- 真实模型：**未调用**（全部 mock 注入，未读取 `KCI_LLM_KEY` / `KCI_ZJLAB_KEY`，未联网）。
- 被测逻辑对应的生产模型（仅供审计对照）：`zjlab-maas` / **DeepSeek-V4.1-Flash**，
  A/B 报告见 `coordination/eval/ner_p2_ab_report.md`。

## 改了什么

只新增 `test_ner_p2.py`（21 个用例），**未改** `ner_lite.py`（owner 是 Integrator）。

| 组 | 覆盖点 |
|---|---|
| `ParseNominationsTest` | 合法项通过；`[]` 视为成功（原文无实体，不触发重试）；多余键、`kind` 越枚举、`name` 空/纯空白、缺必填键、一批混一条坏项 → 整批 `ok=False` |
| `RetryTest` | 网络异常后第二次成功（`items` 非空，`retries=1`，恰好 2 次调用）；解析失败后第二次成功；Schema 违规按解析失败处理；首次成功 `retries=0`；两次都失败 → `error` 非空且 `retries=1`；两次失败后不再重试（调用数恒为 2） |
| `CoverageAuditTest` | 两块各 5000 字（> `BATCH_CHARS=8000`）切成 2 批：全成功 → `blocks_succeeded=2/batches_failed=0/input_coverage=1.0`；单批网络失败 → `1/1/0.5` 且 `errors_network=1`、`batch_retries=1`；单批解析失败 → 同上且留一条 `drop_reason=parse_fail` 提名、`dropped_parse_fail=1`；全失败 → `input_coverage=0.0`、`batch_retries=2`；另查 `input_chars`/`model`/`glossary_version` |
| `AdmittedRecordTest` | 重试拿到的提名要真的走到定位：`retries=1` 且 `admitted=1`、`records[0].name_model=="SPSS 26"`（防"只在计数上生效"的假重试） |

实现要点：
- 假模型两种：`_SeqModel`（按调用序返回/抛异常，可断言调用次数）、`_PromptModel`（按 prompt 内容让指定批次失败），都用 `model(prompt, cfg)` 调用形态。
- 直接调 `_run_doc`（不走 `run_doc`），避免 `crossproc.Slots` 名额文件与等待；`out_root`/磁盘产物都不碰。

## 测试输出

```
python -m unittest test_ner_p2.py
Ran 21 tests in 0.223s
OK

python -m unittest discover -s . -p "test_*.py"
Ran 229 tests in 8.144s
OK (skipped=30)
```

（合并 main 后 15 模块基线 208 passed / 30 skipped，本次 +21 → 229 passed，0 失败。）

## 遗留

- 未覆盖 `write_outputs` / `render_html` 的失败批次展示；如需要可在下轮补，属呈现层不属重试逻辑。
- `_call_batch` 的 `retries` 语义是"额外调用次数"，两次失败也返回 1（不是 2）；测试已按实现固化，
  若将来改成"失败也计 2"，需同步改 `RetryTest.test_both_attempts_fail_*`。
- 全量跑时 `test_pipeline` 会打一行 `ner_lite| batch 0 网络错误: HTTP Error 401`，那是它自己的
  日志桩字符串（`test_pipeline.py:1244`），不是真实请求。

## 2026-11-30 ｜ 产物丢失与重建（WorkBuddy）

**发现**：任务已置 `review`，但 `test_ner_p2.py` 在仓库与主库中均不存在（`git log -- test_ner_p2.py`
无记录，全盘搜索无副本）。该文件当时是未提交的工作区文件，主工作区被切分支后丢失。

**重建**：按本文件上述四组口径重写，用例数 23（原 21，多出 anchor_miss 与
"坏 kind 落 parse_fail" 两条提名的落地断言）。mock 形态仍是 `_SeqModel` / `_PromptModel`，
直接调 `_run_doc`，不碰磁盘与网络。

**验证**（Python 3.11，worktree `.worktrees/workbuddy`）：

```
python -m unittest test_ner_p2 -v
Ran 23 tests in 0.106s
OK

python -m unittest test_pipeline test_meta_language test_ner_p2 test_affil_map \
    test_field_audit test_stages_optional test_viewer_entity
Ran 191 tests in 4.312s
OK (skipped=30)
```

**注意**：这是**重建版**，与 2026-11-26 那份不是逐字节同一文件；断言口径以本 handoff 的表格为准。
如需与原始版本比对，只能以本文件描述为准（原件不可恢复）。
