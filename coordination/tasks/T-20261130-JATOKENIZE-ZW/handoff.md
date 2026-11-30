# T-20261130-JATOKENIZE-ZW 交接单

- Owner：deepseek
- 分支：`agent/deepseek/T-20261130-JATOKENIZE-ZW`
- Base：`main` @ `3e22e47`（含前序合并 `575dd4d`）
- 提交：`d320a8b`
- 性质：前序合并 `T-20261130-JATOKENIZE-REWRITE` 的**缺陷修复**

## 问题

在 `out/` 的 1131 篇真实产物上回归时发现：SudachiPy 对部分日文文本会产生
**零宽 token**（`begin() == end()`、`surface()` 为空），实测 **38 篇（3.4%）** 命中，
最小案例仅 138 字符（`00184_jalps_49_1_49_59`，偏移 134 处 `㈼` 附近）。

新版 `_aligned()` 把零宽 token 判为 "offset contract violated" 并抛错；`auto` 模式下
`tokenize()` 捕获后**把整个进程降级为 janome→regex**，而 regex 的 `content_words()` 按
设计返回 `[]` —— 结果是该文档及其后所有文档的**关键词整段丢失**。这是合入前不存在的
回归（旧版从不校验 offset，因此不会触发）。

## 修法

| 位置 | 改动 |
| --- | --- |
| `_tokenize_sudachi()` | 跳过 `m.end() <= m.begin()` 的零宽 token（不携带原文，安全丢弃） |
| `_aligned()` | 容忍零宽行（`end == start` 不推进游标），作为防御性兜底 |
| `test_ja_tokenize.py` | 新增 `ZeroWidthTokenTest` 两项回归测试 |

## 验证

| 项 | 结果 |
| --- | --- |
| 1131 篇 × 341,831 个字符串重扫 | **0 失败**（修前 38 篇失败） |
| `test_ja_tokenize` | 18 项 OK（skip 3） |
| `test_pipeline` | 109 项 OK（skip 30） |
| 新增 `ZeroWidthTokenTest` | 2 项 OK |

## 遗留

- `auto` 模式下「一次失败即整进程永久降级」的设计仍在（本次只是消除了已知触发源）。
  建议后续改成按次降级或恢复，需要产品口径确认，未纳入本任务。
- 真实产物对比结论见 `coordination/eval/colleague-share-20261130/`（关键词 92.8% 完全一致）。
