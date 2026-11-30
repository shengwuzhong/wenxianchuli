# T-20261130-JATOKENIZE-BREAKER 交接单

- Owner：deepseek
- 分支：`agent/deepseek/T-20261130-JATOKENIZE-BREAKER`
- Base：`main` @ `96144b5`
- 提交：`6d1a72e`
- 性质：处理上一轮列出的残留风险 ③（真缺陷）与 ②（口径提示）

## 改了什么

| 文件 | 改动 |
| --- | --- |
| `metapy/ja_tokenize.py` | 降级改熔断：`_BREAKER_LIMIT=3`、`_CONSECUTIVE_FAILURES`；抽出 `_tokenize_once()`；单次失败**仅本次调用**降级并在 finally 恢复首选后端，连续 3 次才永久降级，成功即清零 |
| `test_ja_tokenize.py` | 新增 `BreakerTest` 3 项：单次失败不降级 / 连续失败才降级 / 成功清零 |
| `viewer.py` | 无形态素后端时，关键词补充行显式标注「未安装日文分词库，推定词已关闭」 |

## 为什么

`tokenize()` 原先在自动模式下只要遇到一次异常，就 `_initialize(["janome","regex"])`
**改写全局状态**，此后该进程处理的所有文档都用降级后端。上一轮 1131 篇回归中，正是
零宽 token 触发一次异常，导致整批文档关键词被静默丢弃（3.4% 命中）。

熔断器把「一次受挫 → 永久失能」改成「一次受挫 → 仅当次受影响」，同时保留原有的
「一次调用的结果绝不混用后端」语义。

## 验证

| 项 | 结果 |
| --- | --- |
| `test_ja_tokenize` + `test_viewer_entity` + `test_pipeline` | **155 项 OK**（skip 33） |
| `BreakerTest` 3 项 | OK |
| 1132 篇真实产物重扫 | **0 契约失败** |
| `py_compile` 三文件 | exit 0 |

## 未做 / 遗留

- 风险①（长正文切块导致的 `keywords_auto` 尾部换词，4.4%）：页面已有「推定词·非原文」
  标注，且该字段不进 16 类评分，**按计划接受**，未改代码。
- `viewer.py` 的新分支只在 `keywords_auto` 为空且后端降级时出现；本机装了 Sudachi，
  故该分支在本地未被真实触发，仅做语法与回归验证。
