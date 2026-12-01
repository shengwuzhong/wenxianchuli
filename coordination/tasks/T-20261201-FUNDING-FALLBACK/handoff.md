# T-20261201-FUNDING-FALLBACK 交接单

- Owner：deepseek
- 分支：`agent/deepseek/T-20261201-FUNDING-FALLBACK`
- Base：`main` @ `4b7215f`
- 性质：链路补齐（规则抽不到资助时的单篇 LLM 兜底）

## 为什么

1. 致谢常与参考文献同页（`in_ref`），LLM 默认读不到 —— 已由 `T-20261201-NER-INREF`
   给 `ner_lite.load_blocks` 加 `include_ref` 解决，但那是手动开关。
2. 规则补齐英文致谢后仍有 3 篇抽不到（引号内项目名、`budget for …`），
   实测 LLM 在能看见致谢时记录级精确率 90%。

## 改了什么

| 位置 | 改动 |
| --- | --- |
| `metapy/entity.py` | 新增 `_llm_funding_fallback()`；`entity_doc` 中 `if not funding and llm_product is None` 时调用 |
| `test_entity_fallback.py` | 新增 5 项：env 关闭 / 无密钥 / 只取 funding / 空结果 / 异常吞掉 |

三个门槛（全满足才跑）：`KCI_NER_LLM_FALLBACK != "0"`、配了密钥、能造出模型。
只吸收 `kind == "funding"` 的记录，audit 标 `fallback: funding_missing`。
**任何失败都吞掉**，兜底失败时行为与改前完全一致。

## 验证

| 项 | 结果 |
| --- | --- |
| `test_entity_fallback` | 5 项 OK |
| `test_funding_en` + `test_ner_inref` + `test_pipeline` | 132 项 OK（skip 30） |
| `py_compile` | exit 0 |

## 风险

- 开启后单篇多一次 LLM 调用（约 2–6 s，token 约翻倍）；只在 funding 为空时触发，
  全库实体抽取出问题时会放大调用量。
- LLM 记录仍可能带 1.1% 级别的误报（页眉会议名一类），已在 `T-20261201-NER-INREF` 记录。
- `pipeline` 未显式改：兜底挂在 `entity_doc` 内，凡走 entity 阶段都会生效；
  离线/无密钥环境行为不变。

## 下一步

- 用 300 篇对抗样本复测兜底前后的召回（进行中，见 `coordination/eval/adv300/`）。
- 页眉类误报可在 prompt 或块过滤上处理。
