# T-20261130-JNAME-FIX 交接（JNAME-STACK review 整改）

**状态**：review ｜ 分支 `agent/workbuddy/T-20261130-JNAME-FIX`（base `2388a08`）｜ HEAD `7d712e9`

| 提交 | 内容 |
| --- | --- |
| `c96c686` | golden ①：3 篇只重冻结 `journal/volume/issue`（+ 连带的 `quality.flags`） |
| `f8ca667` | golden ②：同步 schema 漂移（body/funding/software/datasets/abstract 出处），补回 `rebased_at/rebased_note` |
| `a51fea6` | issue.py：`第N巻/第N号` 只收刊头行票（P1-9）；英文会议录名不再误杀（P1-11） |
| `c9c253e` | jname_rerun：三处 flags 同步（P0-5）+ 副作用守卫与回滚（P1-10） |
| `7d712e9` | metapy/data provenance（P1-7） |

闸门（本分支实跑）：`unittest discover` **303 OK**(skipped 30)｜`test_issue_header_year` 47/47｜
`golden run --ws main` **✓15 ≠0 ✗0**｜`compileall` 0｜`ner_lite.selfcheck()` 0。

## 逐条对照

### P0-5 `quality.flags` 不一致 —— 已修，规模比 review 写的更大

- 根因确认在 `tools/jname_rerun.py:88-91`：只重算顶层 `quality_flags`，`quality.flags` 停留在
  normalize 的新值；sidecar / audit 也没同步。
- **实测口径修正**：整改前在主库（`out/` 1067 + `zones/zone_b/out/` 782）扫到 **52 篇**不一致，
  且 `52/52` 全在 `rerun_detail.csv` 的 70 篇 `ok` 清单内；review 写的 25 是更早时点的读数。
  典型：`00108_jie_97_7_97_171` 顶层有 `authors_from_raw`、`quality.flags` 没有。
- 修法：`_merge_journal_only` 把同一份 `flags` 写进 `metadata.quality_flags`、
  `metadata.quality.flags`、sidecar `quality_flags`、audit `quality.flags`（audit 仍先整份从备份
  恢复，只改这一个键，`issue` 段不动）。
- 重刷：70 篇 `--apply`，`ok 70 / side_effect 0 / error 0`
  （明细 `coordination/tasks/T-20261130-JNAME-FIX/rerun_detail_fixed.csv`）。
- 复扫：全库 **1855 篇，三处 flags 不一致 0**（metadata / sidecar / audit 全查）。

### P1-10 jname_rerun 副作用守卫 —— 已加

对齐 `jstage_backfill`：合并后逐字段复核，出现 `ALLOW` 之外的顶层变化、或
`quality_flags` / `quality.flags` / `sidecar.quality_flags` 三处结论不一致，**整篇从备份回滚**
并记 `status=side_effect` + `detail`；带 `--no-guard` 逃生阀（不建议）。
新增单测 `test_jstage_fallback.JnameRerunMergeTest`：构造 before/after 三件套，断言 flags 同步、
非刊名字段回滚、audit 其它段不动、`_flag_mismatch()` 为空。

### P1-9 `第N巻/第N号` 未限定行类型 —— 已加门（并如实说明当前影响面为 0）

- `_JP_VOL_KANJI` / `_JP_ISSUE_KANJI` / `_JP_ISSUE_RANGE` 的投票加 `kind != "text"` 门；
  `has_kanji_vol` 同步按门计算，避免 `_JP_GO` 守卫读到不一致的中间态。
- **为什么不是 `kind in ("header","footer")`**：`issue_doc` 把首页上方 12% 的 STRUCT 块标成
  `"top"`（不是 header），按白名单排会丢掉大量真刊头。用「排除 text」而不是「只许 header/footer」，
  3 元组老调用方（`kind=""`）也保持原行为。
- **诚实边界**：`issue_doc` 只把首页且像出版年的 `Text` 行以 `kind="text"` 送进 `extract()`，
  所以这条门对存量**当前 0 影响**（全库影响面对比 CSV 逐行相同）。它的价值是防将来放宽 text 入
  source、以及 selftest 直喂 `kind="text"` 的路径；测试已锁住。
- 测试 3 条：正文引用不抢票、纯正文不产出卷/期、`top` 刊头仍投票。

### P1-11 缺 3 条反例 —— 已补；其中英文侧那条查出真缺陷

- `test_number_issue_year_not_volume_pages`：`…, Volume 6, Number 2, 2017` 的 `2, 2017`
  不进卷/页，刊名止于 `Studies in Science and Technology`。
- `test_meeting_date_paren_pages_not_voted`：`〔'07－3.16,17,宇都宮市〕` 与
  `（07－3.16.17，宇都宮市）`（02208 原文两处）都不产出卷/页。
- `test_english_meeting_proceedings_not_rejected`：**查出闸门过宽** ——
  `\b(Autumn|Annual|General|Spring)\s+Meeting\b` 把 J-STAGE 大会予稿集的官方刊名一并判否：
  全库 **24 个不同取值、60+ 篇**（`Proceedings of the Annual Meeting of Japan Ergonomics
  Society`、`Abstracts of Annual Meeting of the Geochemical Society of Japan`、
  `Techinical Papers of Annual Meeting the Society of Heating,…` 等）。
  改为二段判据：有会议录/要旨集标记（Proceedings/Proc./Abstract(s)/Summaries/Preprints/
  Papers/Program/Transactions/Journal/Bulletin/Reports/要旨/講演/論文集/予稿）或
  `Meeting of|the` 续接 → 放行；只拒裸会议名（`SCEJ 39th Autumn Meeting`）。
- **影响面**：这 24 个值目前来自 `jstage_code` 兜底（`journal_from_code`），issue 侧候选为空，
  所以对存量 `journal` **当前 0 影响**（改动前后 `jname_impact` 明细逐行相同）。改的是闸门本身：
  非 J-STAGE 语料、或这些行将来能过 `_BOUNDARY` 时会真杀。

### P1-6 golden 拆分 —— 已拆两个提交

- ① `c96c686`：只换 `journal / journal_en / volume / issue`（及 00580/00619 由刊名带动的
  `quality.flags`：`journal_missing`→`journal_from_code`）。三篇其余字段与 `main` 逐字节相同，
  **保留** `rebased_at=2026-11-26` 与 `T-20261126-GOLDEN-REBASE` 的 `rebased_note`。
- ② `f8ca667`：schema 同步（`body/normalized_body/funding/software/datasets`、
  `abstract.confidence.source` `abstract_en`→`source_lang_en`，值 1363 字完全相同），
  `rebased_note` 追加本次说明、`rebased_at` 改 2026-11-30。
- 两个中间态各跑过一次 golden：**都在拆分点上 15/15**（不是只在终点绿）。
- `keywords` 仍为 `null`，`main` 上"keywords 不参与比对"的口径没被回退。

### P1-7 字典 provenance —— 已入库

- `metapy/data/README.md`：API 地址（`…/searchapi/do?service=3`）、抓取窗口
  2026-11-30 10:54:02–11:05:13、2119 请求 → 2116 命中 → 3 个缺口（`body`/`metadata`/
  `supplement2`，是附件路径段不是刊代码）、465,048 字节、sha256 与字段含义、复现/校验命令。
- `metapy/data/jstage_journals.manifest.json`：manifest 副本（sha256 与实测一致
  `9a535ee6…a132`）。逐请求 `fetch_log.jsonl` 594KB 仍在任务目录，不入库（README 里写明位置）。

### P1-8 覆盖 15 篇空刊名 —— 已回刷（实际 25 篇）

- `jstage_backfill.py --apply`：**填充 25 / 副作用回滚 0**
  （review 时点 15，残留清洗后又多了 10 篇同族；明细 `backfill_detail.csv`）。
- 统一口径（**分母 + 时点 + 脚本都写清**）：分母 = `out/` + `zones/zone_b/out/` 下有
  `metadata.json` 的目录，2026-11-30 12:45 统计 ——
  **1855 篇｜有刊名 1743（94.0%）｜空 112（6.0%）｜「代码可解析但仍为空」0 篇**。
  早前 handoff 的「111 篇 / 93.9%」「127 篇 / 93.1%」作废。

## 环境事实（会影响 reviewer 复跑）

- **`.worktrees/workbuddy/out` 已不是 junction**（11-27 21:12 被重建为实体目录，只有 1027 篇，
  且没有 `zones/zone_b`）；`channels.local.json` 也不是硬链接。所以本次所有数据面操作都显式
  `--root D:\处理工具\2\multidoc-ocr-compare-main` 指向主库，`golden.py run --ws main` 同理。
  建议 Integrator 之后重建这两个链接，否则 worktree 里跑 GUI/pipeline 会写到私货上。
- 结论数字一律以主库（1855 篇）为准。

## 给 reviewer 的看点

1. `_jname_reject` 的二段判据会不会放回假值：`__` 裸会议名仍拒，但「会议名 + of」型如
   `Annual Meeting of …` 现在放行 —— 语料里这 24 个值都是 J-STAGE 官名（可与
   `metapy/data/jstage_journals.json` 对照）。
2. kind 门用「排除 text」是否有遗漏：`top` 必须在内（首页刊头），`kind=""` 保持旧行为。
3. golden ① 的 `quality.flags` 归属：`journal_missing→journal_from_code` 是刊名兜底带来的，
   所以放在 ①，不是 ② 的 schema 同步。
4. `coordination/backups/` 与 `coordination/tasks/T-20261130-*` 仍是未跟踪文件；
   `merge_check` 的 clean-tree 闸门可能仍会挡（review P2-16 提过），这属 Integrator 侧收口。

## 未做 / 留给后续

- 全库重跑（1855 篇）未做：本次只重刷 70 篇 + 25 篇兜底，其余存量与当前代码的漂移仍在
  （`impact_before.csv` 显示重算下 1248/1851 篇 journal 与落盘不同，多数是 `jstage_code` 兜底
  与未重跑篇的差异）—— 这是 RERUN-META 的范围，不属于本任务。
- `_JBOOK` 把正文『万葉集』当刊名（P1-9 测试里可见 `journal=万葉集`）：pre-existing，
  JNAME-GUARD handoff 遗留 5，未动。
