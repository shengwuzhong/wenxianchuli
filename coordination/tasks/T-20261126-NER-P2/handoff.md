# T-20261126-NER-P2 交接

- 交付：`coordination/patches/T-20261126-NER-P2.patch`，基线 `bc29d49`。
- `ner_lite.py` 属 Integrator，未直接修改；补丁已通过 `git apply --check`。

## P2 内容

- 提示改为日文，加入类别定义、日文正/反例，排除参考文献提及、ICD/DSM 与文献检索平台。
- 新增便携 `NOMINATION_SCHEMA` / `valid_nomination`：限定 kind/name、拒绝额外键和模板占位值，不依赖供应商专用 response_format。
- 每批网络或 Schema 失败最多重试一次，无无限循环。
- 审计新增 `blocks_succeeded`、`batches_succeeded/failed`、`batch_retries`、`input_chars`、`input_coverage`。

## 隔离验证输出

```text
selfcheck OK: blocks=7, batches=1, input_coverage=1.0, records=5
P2 contract OK: batches_succeeded=1, batch_retries=1, input_coverage=1.0
py_compile: OK
git apply --check: OK
```

契约测试覆盖：日文提示、非法模板值拒绝、网络错误后成功重试、解析错误后成功重试、覆盖率统计。未运行真实 LLM，未修改 out/uploads，未做全库 OCR。

## 遗留

Integrator 应用补丁后需运行指定全量测试，并用少量日文样本做真实模型 A/B；只有 GT 在 unified 中存在度低的页面才考虑定向 OCR A/B。
