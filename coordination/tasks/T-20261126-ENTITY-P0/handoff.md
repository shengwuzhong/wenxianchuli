# T-20261126-ENTITY-P0 交接

- 分支/提交：`agent/workbuddy/T-20261126-ENTITY-P0` / `d2fc259`。
- 唯一产物：`ner_lite.json` 统一使用 `name_model`；规则与 LLM 合并，并同步 metadata 的 funding/software/datasets。
- 标准阶段链：新增 `entity`，位于 cspan 后、normalize 前；无 LLM key 时保留规则结果，LLM 状态为未查。
- 状态：空输入、缺/错 unified 指纹、陈旧产物均不得判“确认无”；网络/解析/定位丢弃按失败或待确认处理；旧值不在失败状态展示。
- 来源审计：记录 unified SHA-256、页数、代码 commit、prompt SHA-256、模型与 UTC 时间。

## 验证

- `test_pipeline.py`：109 项通过，30 项跳过。
- `test_workbench_state.py` + `test_field_audit.py`：17 项通过。
- `ner_lite.py selfcheck`：通过。
- 修改文件语法检查、`git diff --check`：通过。

## 待 Integrator 接线

`pipeline.py` 属 DeepSeek owner，未直接修改。自动一键链补丁：
`coordination/patches/T-20261126-ENTITY-P0-pipeline.patch`，已用 `git apply --check` 验证可应用。
应用后需由 Integrator 做一次自动链 smoke test；本任务未重写共享 `out/`，未运行真实 LLM，未展开非 P0 规则调优。
