# T-20261130-JATOKENIZE-REWRITE 交接单

- Owner：deepseek（Integrator）
- 分支：`agent/deepseek/T-20261130-JATOKENIZE-REWRITE`
- Base：`main` @ `130d847`
- 提交：`3c7f05d`
- 来源：同事包 `multidoc-ocr-compare-share.zip` 的 `metapy/ja_tokenize.py`（唯一采纳项）

## 改了什么

| 文件 | 动作 | 说明 |
| --- | --- | --- |
| `metapy/ja_tokenize.py` | 替换（+446/−116） | 契约化重写：`configure()`/`diagnostics()`/`_aligned()`/`_chunk_spans()`/`_token()` |
| `test_ja_tokenize.py` | 新增 | 16 项契约测试（含 Janome、长文本、降级） |

**未采纳**（保持主库现状）：`ja_keywords.py`、`ja_search.py`、`cite_resolve.py`、`entity.py`、`front.py`、`issue.py` 等 69 个共享文件。原因：同事包基线约在 11-19～11-23，不含主库 11-26～11-30 的修复，覆盖会回退。

## 修掉的缺陷（实测证据）

| 缺陷 | 改前 | 改后 |
| --- | --- | --- |
| 12,000 个补充平面字符 `content_words()` | `RecursionError`（`_chunks` 按 12000 字符切、判据 40000 字节） | `[]`，85 ms |
| 单段 30,000 汉字（90,000 字节）`tokenize()` | `SudachiError: Input is too long (max 49149)` | 正常返回，4 处 `boundary_forced` |
| Janome 的 `start/end` | 全部 `None` | 整数区间，`_aligned()` 强校验 |
| `"  前後空白  あり  "` 还原 | `"".join(surface)` ≠ 原文 | 等于原文 |
| 纯正则降级 `content_words()` | 整句当名词（污染关键词/引文） | `[]` + `RuntimeWarning` 标 DEGRADED |

## 验证

| 项 | 结果 |
| --- | --- |
| `python -m unittest test_ja_tokenize` | 16 项：OK（skip 3，本机无 Janome） |
| `python -m unittest test_pipeline`（改前基线） | 109 项 OK（skip 30） |
| `python -m unittest test_pipeline`（改后） | 109 项 OK（skip 30）→ **无新增失败** |
| `ner_lite.selfcheck()` | `selfcheck = 0`，`errors_network: 0` |
| `py_compile` | 两文件均通过 |
| 与压缩包逐字节一致性 | SHA-256 MATCH |
| Janome 路径（隔离目录装 0.5.2 后） | 16 项全过；契约测试通过 |

兼容性另做 2×2 矩阵（新/旧分词器 × Sudachi/Janome），配主库现有 `ja_keywords`/`cite_resolve`/`ja_search` 自检，**四组全绿**，故未改调用方。

## 遗留与风险

1. **语义口径变化**：纯正则环境（无 Sudachi 也无 Janome）下 `content_words()` 返回 `[]`，关键词字段变空。需产品侧确认展示口径（「已降级、无关键词」而非静默空）。
2. `tokenize()` 在所有后端失败时抛 `TokenizerUnavailable`（主库原先永远回退正则）。默认 `auto` 下不触发；三个调用方未捕获。如需更稳可后续加 `try/except`。
3. 本机 `.venv` 未安装 Janome，`test_ja_tokenize` 的 2 项 Janome 测试在 CI 环境会 skip；真实覆盖需装 `requirements-ja-fallback.txt`。
4. 未做：端到端 OCR 管线与真实 PDF 字段准确率（会写 `out/`，另开 task）。

## 下一步

- 合入 `main` 并打 tag。
- 评估是否吸收 `eval/run_manifest.py`（需解耦 `coordination._util` 依赖）。
- 如需 16 类实体提升，另立 task，方向是 `tools/eval_entity_accuracy.py` 分字段基线 + 规则补充，与本次无关。
