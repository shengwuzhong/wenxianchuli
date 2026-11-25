# T-20261123-VIEWER-TRUNC 交接

## 背景
用户截图发现葡语 `pt_2019-0004` 题录条标题停在 `…à luz da T`。
核查：metadata.json 中标题完整(146 字)，是查看器显示层 `[:120]` 硬截断，非抽取问题。

## 改动（仅 viewer.py，人类用户直接要求修复；文件 owner=trae，请 review）
新增 `_meta_longtext(text, limit, esc)`：limit 内全显，超出给 `<details>` 可展开全文，
摘要标注"全文 N 字，点击展开"，不再无声丢字。

| 位置 | 旧 | 新 |
|---|---|---|
| 页带 title | `[:90]` | 全显 |
| 页带 title_en | `[:90]` | 全显 |
| 总览 title / title_en | `[:120]` | 全显 |
| 页带 affiliations | `[:110]` | `_meta_longtext(...,110)` |
| 总览 affiliations | `[:160]` | `_meta_longtext(...,160)` |
| 作者表 affiliation 单元格 | `[:40]` / `[:48]` | 全显 |

未动：题注 cap[:120]、参考文献列(CSS 单行省略+tooltip)、关键词等，与本次问题无关。

## 影响面扫描与重建
- 超限篇目：俄葡法/out 11 篇、fr10/out 2 篇、secondary 15 篇。
- 用 `俄葡法/fr10/tools/rebuild_all_viewers.py` 重建三根全部 65 个 `viewer_compare.html`+`index.html`，全部 OK。
- 校验：所有超限 title/title_en/affiliations 字符串均完整出现在重建后 HTML 中，`MISSING: []`。
  报告：`俄葡法/fr10/rebuild_viewers_report.json`。

## 验证
- `python -m compileall -q viewer.py` 通过
- `python -W error::ResourceWarning -m unittest test_pipeline` → Ran 100 tests, OK (skipped=30)
- `coordination/guard.py check viewer.py` 通过

## 遗留（未处理，另行决策）
1. `pt_2019-0004` 的 `title_en` 被 `title_en_fallback` 填成葡语原标题，首页实有英文题名，属 metapy 取值问题(WorkBuddy)。
2. 该篇 Paddle 把 `ENADE` 误识为 `ENAADE`，单渠道识读错误。
3. 主 `out/` 日文 800+ 篇未重建；新逻辑在其下次重跑 stages viewer 时生效。
