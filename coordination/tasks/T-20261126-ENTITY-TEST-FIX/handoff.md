# T-20261126-ENTITY-TEST-FIX 交接

- 分支/提交：`agent/workbuddy/T-20261126-ENTITY-TEST-FIX` / `bc29d49`（基于 `b468d40`）。
- 仅修改 `test_stages_optional.py`、`test_ner_paths.py`，未改生产代码、`pipeline.py`、`out/` 或 `uploads/`。

## 改动与原因

1. 缺 LLM key 的新语义是“未尝试”：`ner_status=not_checked`；`extraction_failed` 仅用于已尝试但网络/解析等失败。更新断言并在测试注释中明确区别。
2. NER 落盘已重构到 `entity_doc`：将旧 `ner_lite.write_outputs(dst=...)` mock 改为 `metapy.entity.entity_doc` mock，断言其收到 `ner_root == ctx["ner_root"]`，保留工作区路径契约。

## 定向输出

- `test_stages_optional`：`Ran 2 tests ... OK`
- `test_ner_paths`：`Ran 5 tests ... OK`

## 指定全量复验

执行模块：`test_pipeline test_webapp_rescue test_workbench_runner test_workbench_state test_stages_optional test_front_roles test_field_audit test_workbench_accounts test_ner_paths test_ingest test_doc_types test_viewer_entity test_front_fallback test_issue_header_year`。

最终输出：

```text
Ran 196 tests in 28.808s

OK (skipped=30)
```

退出码 0，失败 0、错误 0；skip 30 保留。测试日志另有既有 GUI 销毁后的 Tcl after 回调提示及 mock HTTP 401，均未造成测试失败。

## 遗留

无本任务测试遗留。Integrator 的 `e14b236` 自动链补丁不在本分支中，本提交未合并 main，也未修改该补丁。
