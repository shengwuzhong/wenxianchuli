# T-20261201-NER-INREF 交接单

- Owner：deepseek
- 分支：`agent/deepseek/T-20261201-NER-INREF`
- Base：`main` @ `b06912a`
- 性质：能力补齐（LLM 路径看不见致谢）

## 问题

实测 41 篇含英文致谢的文档中，**33 篇（80.5%）的致谢位于 `in_ref` 页**；`ner_lite.load_blocks()`
对 `in_ref` 页整页 `continue`，LLM 因此根本看不到这些致谢。规则路径 `entity.py` 早有
`load_body_blocks(include_ref=True)` 处理同一问题。

## 改了什么

| 位置 | 改动 |
| --- | --- |
| `load_blocks()` | 新增 `include_ref=False`；为真时不跳过 `in_ref` 页，块上带 `in_ref` 标记 |
| `run_doc()` / `_run_doc()` | 透传 `include_ref` |
| `main()` CLI | 读 `KCI_NER_INREF=1` 作为开关 |
| audit | 新增 `include_ref` 字段，便于区分「没看到」与「看到了没抽」 |
| `coordination/eval/negative50/run_llm_ner.py` | 透传同一开关 |

**默认 `False`**，生产行为与 token 成本不变。

## 验证

| 项 | 结果 |
| --- | --- |
| `test_ner_inref`（新增 3 项） | OK：默认排除 ref 页 / 开关收录 / 签名透传 |
| `ner_lite.py selfcheck` | OK（records 5，同基线） |
| `test_ner_paths` + `test_funding_en` | OK（`test_ner_semantics` 不在本库，跳过） |

## 实测（LLM 真实误报率）

| 样本 | 篇数 | 产出记录 | 误报 |
| --- | --- | --- | --- |
| 50 篇负例 | 50 | 3（均为真实资助） | **0** |
| 42 篇对抗样本 | 42 | 10 | **1** |

- 文档级误报：**1/92 = 1.1%**；记录级精确率：**9/10 = 90%**
- 唯一误报：`00515_sposun` 的「スポーツ政策学生会議（SPJ）2022」来自**页眉**（会议名+奖项）
- 典型真阳性：`00054` 的 `Grant-in-Aid for Scientific Research (C)`、`01532` 的
  `Nakayoshi`/`Kuchibue`（原文「収集した…データベースを利用した」）

## 遗留

- 未接入生产：`pipeline` 目前不传 `include_ref`。建议按需开启（funding 缺失时才跑 LLM）。
- 页眉类文本被当作正文喂给模型，是这次唯一误报的来源；后续可在 prompt 或块过滤上加「页眉不算资助」的提示。
- 42 篇对抗样本只有 10 条记录，记录级精确率样本太小，不足以定论。
