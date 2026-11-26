# T-20261126-VIEWER-ENTITY 交接

## 背景

人类在 GUI 里看到 00256 一篇"必抽项全通过 ✔"，打开 compare 后发现内容多处错，
且**16 类实体在 metadata 总览里没有体现**。排查结论：上游 `viewer.py` 早就有
「16 类实体清单 + 每页 ner_lite 实体面板 + 正文计数」，2026-11-26 的首次移植
（`e222727`）只搬了字段级证据定位（`_meta_evidence_finder` / `data-bx`），
这三项**漏搬**，所以我们的页面只有 12 类。

本任务只做"看得见"这一层。判定真假（三态 presence）与日文优先留到后续任务。

## 改了什么（`viewer.py`，+约 120 行）

| 新增 | 作用 |
| --- | --- |
| `_meta_checklist(meta, ents, body_chars)` | 17 格（16 类 + 脚注）分 6 组 ✓/✗ |
| `_meta_overview(..., ents=None, body_chars=0)` | 清单作首行并入总览，不另起横带 |
| `_entity_cell(by_uid)` | 每页实体面板：kind 徽标 + 名称 + 原文切片 + 批注 |
| `_entity_counts(ents)` | 清单三格计数 |
| `ner_lite_path(doc_dir, out_root=None)` | ner_lite 唯一路径解析（嵌套优先、扁平兜底） |
| `_load_ner_lite(out_fp)` | 索引 `{页1基: {uid: [条目]}}` |
| `import qc` | 复用 `affiliation_present` / `body_text_chars`，不造第二套判据 |

口径与 `qc.py` **完全一致**，没有另立标准：
- 机构 = `qc.affiliation_present(meta, org 实体数)`（三源：affiliations ∪ authors[].affiliation ∪ org 实体）
- 正文 = `qc.body_text_chars(...) >= 500`
- 其余 = 非空（`_has`），与 `qc._empty` 同语义

### 顺手修的通路 bug

`ner_lite` 产物在库里有**两套布局**并存：

1. `<root>/fds_extract/ner_lite/<doc>/ner_lite.json`（`ner_lite.write_outputs` 默认）
2. `<root>/<doc>/ner_lite.json`（早期/单篇直跑）

`qc.qc_of`（机构第三源）、`gui._ner_done`（"已跑/未跑"列）、`entview.cells_for`
（实体矩阵列）**三处都只读①**。B 区 133 篇落在②，于是：

- GUI 显示 NER "未跑"（其实是跑了）
- 实体矩阵空白
- 00256 页面 `✗ 研究软件`，而它明明有 `MALT for Windows`、`Mac Science YPRESS`

本次只在 `viewer.py` 里收了一个 `ner_lite_path()`，**`qc.py` / `gui.py` / `entview.py`
那三处仍是坏的**，需要同源改造（见遗留）。

## 验证

| 项 | 结果 |
| --- | --- |
| `python -m unittest test_pipeline.py` | 109 tests OK（skip 30） |
| `python -m unittest test_viewer_entity.py` | 10/10 OK（新增） |
| 00256 重建（B 区，扁平布局） | 清单 15✓/2✗；`研究软件` ✗→✓；第 4、8 页出现实体面板 |
| 00007_jpsgaiyo（A 区，嵌套布局） | 清单 8✓/9✗；`基金` ✓（CREST/ERATO-JST）；实体面板出现 |

新增测试 `test_viewer_entity.py` 锁三条契约：清单 17 格与分组、实体/正文驱动的勾叉、
`ner_lite_path` 双布局优先级。

## 遗留 / 下一步

1. **三处路径未统一**：`qc.py:256`、`gui.py:189`、`entview.py:83` 仍硬编码嵌套路径。
   建议统一调用 `viewer.ner_lite_path`（或抽到 `qc` 侧，避免 viewer→qc 反向依赖）。
2. **只回答"有没有"，不回答"对不对"**：00256 的 `✓ 摘要` 实际是英文 + 两行机构地址，
   `✓ 关键词` 是 4 个 auto 推定词。需要第二任务：presence 三态
   （`present` / `absent_in_source` / `missing`）+ 准确率分母剔除"原文献无"。
3. **日文主项 / 英文补充**：`metapy/doc_quality.py:646-659` 仍把英文摘要写进 `abstract`
   主字段（全库 325 篇），违反"英文不能当主项"。
4. **归属提醒**：`viewer.py`、`qc.py` 在 AGENTS §2 属 Integrator（DeepSeek）可写范围。
   本次是**人类当次指示**下由 WorkBuddy 直接改的，请 Integrator review 后决定是否并入 main。
5. 已重建的生成物：`zones/zone_b/out/00256_.../viewer_compare.html`、
   `out/00007_jpsgaiyo_.../viewer_compare.html`；另有对照用的
   `zones/zone_b/out/00256_.../viewer_compare_upstream.html`（可删）。
   其余 1600+ 篇仍是旧页面，需走「只重建呈现（查看器+总览）」批量重建。
