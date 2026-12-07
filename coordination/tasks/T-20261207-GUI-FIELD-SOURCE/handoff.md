# T-20261207-GUI-FIELD-SOURCE · 卷/期来源标签 + 冲突角标

- 改动文件：**`viewer.py`**（唯一改动；`webapp.py` / `app.js` / `static/` 未动 —— 卷期字段本来就渲染在 1:3 对照查看器里，不在工作台面板）
- 交付：6 张截图（`shots/*.png`）+ 本文件 + `coordination/reviews/T-20261207-GUI-FIELD-SOURCE.json`

## 1. 做了什么

在查看器「metadata 总览 → 来源」段的 `卷` / `期` 值后面加两类徽标：

**① 来源徽标**（`_src_badge()`，中文 + 配色 + tooltip）：

| 代码值 | 显示 | 颜色 | 含义 |
|---|---|---|---|
| `header_bare` | 页眉(OCR) | 绿 | 从页面页眉读到的，是 OCR 结果 |
| `filename` | 文件名·非OCR | 黄 | 从文件名/doc id 反推，**不是从页面上读到**（tooltip 里写了整句） |
| `tongkwan_issue` | 通巻号 | 靛蓝 | 卷号其实是通巻号 |
| `ledger` | 同刊账本 | 紫 | 从同刊历史账本补齐 |
| `regex` | 正则 | 灰 | 正文正则命中 |
| `none` / 空 | 未取到 | 灰虚线 | 无来源 |

**② 冲突角标**（红色 `⚠`，tooltip 写清谁和谁冲突）：

- `volume`：`audit.issue.volume_conflict` 存在时 → `⚠ 冲突`，tooltip 给「另组 X 给出 Y（N 页支持），已选 Z（来自 W）」
- `issue`：`audit.issue.issue_dropped_same_as_volume` 存在时 → `⚠ 期=卷`，tooltip 说明该值判为通巻号已从「期」剔除
- `issue`：`audit.issue.issue_from_tongkwan` 存在时 → 追加 `通巻` 蓝标

## 2. 6 篇样例截图（逐篇验证）

| # | 文档 | 期望 | 截图实际显示 | 结论 |
|---|---|---|---|---|
| 1 | `2025_1` | 通巻号：卷空/期有 | 期 `63` + `⚠ 期=卷` + `通巻` | ✅ |
| 2 | `01218_dncjournal_31_0_31_56` | tongkwan_issue 卷空/期=31 | 期 `31` + `正则` + `通巻`；卷不渲染（值为空） | ✅ |
| 3 | `00021_brte_24_1_24_7` | header_bare：卷 24 来自页眉 | 卷 `24` + `页眉(OCR)` | ✅ |
| 4 | `00011_jacc_51_0_51_0_133` | filename：卷 51 来自文件名 | 卷 `51` + `文件名·非OCR`（黄） | ✅ |
| 5 | `00005_jjsrt_46_4_46_400` | 正常：卷 46/期 4 | 卷 `46` + `期 4`，均为 `正则` | ✅ |
| 6 | `01609_manms_13_2_13_71` | 混合：卷(页眉)/期(文件名) | 卷 `13` + `页眉(OCR)`；期 `2` + `文件名·非OCR` | ✅ |

> **样例 6 替换说明**：输入 CSV 的 `00040_cement_75_1_75_388` 标了 `exists=0`（`out/00040_cement…/metadata.json` 不存在），无法截图。我在全库里找了同型的真实样本 `01609_manms_13_2_13_71`（卷=13 来自 `header_bare`、期=2 来自 `filename`）替代，口径完全一致。

## 3. 没能演示的一项

`volume_conflict` 这个键**全库 0 样本**（扫了 2034 篇的 `metadata_audit.json`，无一命中）——与 `metapy/issue.py:935` 的注释一致：日文库不存在「권 与 N巻 同时出现」的形态，这个键只在真冲突时才写。所以 `⚠ 冲突` 的渲染分支只有代码保证，**没有真实截图**；`⚠ 期=卷` 分支有真实样本（2025_1）。

## 4. 验证

- 重建方式：`metapy.llmrep.rebuild_viewer(doc, "out")`（即 GUI「重建查看器」走的同一条路径），6 篇全部重建成功、无异常
- 截图方式：Edge headless（`--headless=new --window-size=1600,1150`），文件在 `shots/`
- 回归：`python -m unittest discover`（全量，结果见提交说明）
- 未改任何抽取逻辑，只加渲染层与 6 条 CSS

## 5. 给 Integrator 的注意点

1. 徽标只在**卷/期**挂；其它字段（年/页/刊）的来源仍由 `confidence.level`（high/mid/low）表达，没有重复加标
2. `filename` 来源的语义是「不是 OCR」——如果有下游把卷号来源当 OCR 证据做统计，需要按这个标签排除
3. `volume_conflict` 若要真演示，得等出现「권 + N巻」双形态的样本（韩文刊或 J-STAGE 通巻双标）
