# T-20261202-JP-HYGIENE 交接（2026-12-02 10:2x +0800）

> 分支 `agent/workbuddy/T-20261202-JP-HYGIENE`（基于三件 ROI 分支尖 `45191e8`，未合并 main）。
> 范围：三件 ROI 的收口，**未改任何抽取规则**（`metapy/` 零改动）。
> 改动：3 份备份目录 RESTORE.md + 6 篇 out/ 刊名清空 + DATASET handoff 定稿 + 42_103 举证。

## 一、三份 RESTORE.md（备份目录内）

| 备份目录 | MANIFEST | 恢复命令 | 恢复后重跑 |
|---|---|---|---|
| `backups/T-20261202-JP-JOURNAL-FP/` | **503**（A 256/B 247，三件套 1509） | `backfill_journal.py --restore` | `issue`+`normalize`（`tools/jname_rerun.py`，字段级守卫）；若同时回退代码则不要再跑 |
| `backups/T-20261202-JP-ABS-PRECISION/` | **576**（A 331/B 245，三件套 1728） | `backfill_abs.py --restore` | `abs`+`normalize`（`rerun_stage.py --stage abs`）；`MANIFEST_round1.json`(2363) 不是还原清单 |
| `backups/T-20261202-JP-DATASET-RECALL/` | **94**（A 54/B 40，**只有 metadata.json**） | `backfill_ds2.py --restore` | 只 `entity`+`normalize`（`--stage entity`）；94 = 一轮 60 ∪ 二轮 49（重叠 15），`--restore` 会连一轮一起盖回 |

配套脚本：`coordination/tasks/T-20261202-JP-HYGIENE/rerun_stage.py`（`--stage abs|entity|issue`
+ `--zone A|B` + `--from-manifest`，不备份、依赖已 restore 的原始快照，失败再 restore 盖回）。

## 二、42_103「登録施設令和5年年報」= TP（保留）

证据见 `evidence_42_103.md`，要点：

- 第 4 页表 4 表头（三渠道一致）：`病理学会認定施設，登録施設年報*1 からの平均病理専門医数`；
- 同页脚注 \*1：`日本病理学会認定施設，登録施設令和5年年報`；
- 表内 `病理専門医数 / 認定・登録病院数 = 平均人数`（316/246=1.28、976/394=2.48、520/69=7.54 全部对得上）
  —— 该年報是表 4 的**数据来源**，不是参考文献引用。

`out/42_103/metadata.json` 与 `golden/main/42_103.json` 的 `datasets` **逐字节相同**
（`登錄施設年報` 表头变体 + `登録施設令和5年年報` 脚注全称，同一数据集两次命中），
不存在两边不一致，**未做 §5.1 移除**。一轮 handoff 把它记成「参考文献引用 → FP」是误判，已在
`DATASET-RECALL/handoff.md` §六更正。

## 三、00043 / 00889 及全库残留

### 3.1 是不是旧 GUI 写的：不是

| 证据 | 内容 |
|---|---|
| `gui_runs.jsonl` | 2417 条，`started` 最大 **2026-12-02 09:38:04**；09:50 之后 **0 条** |
| 当前 GUI | `pythonw.exe` **PID 28456**，`StartTime 2026-12-02 09:59:45`，命令行 `…\pythonw.exe D:\…\gui.py`（09:59 重启后一直空闲） |
| `00043` | 最后一次 GUI 运行 **11-20 09:05**；metadata mtime **12-02 09:12:06** = JOURNAL-FP 回刷窗口，不是 GUI |
| `00889` | 最后一次 GUI 运行 **11-23 09:26**；metadata mtime **11-30 19:55**，早于闸门上线，从未进入候选集 |

真正原因：**闸门正则没覆盖这两个形态** —— `日本地質学会学術大会講演要旨`（`講演要旨` 无「集」）、
`東海北陸理学療法学術大会誌`（`大会誌`），`is_proceedings_name()` 返回 False，所以 09:12 的回刷与
11-30 的存量都没清掉。

### 3.2 清空结果（§5.1，`fix_journal_hits.py`，MANIFEST 6 篇）

| 区 | doc | 清空字段 | 原值 | gold |
|---|---|---|---|---|
| A | `00043_geosocabst_2005_0_2005_222_2` | journal | 日本地質学会学術大会講演要旨 | absent |
| A | `00099_japannctam_66_0_66_157` | journal_en | NCTAM papers, National Congress … | absent |
| A | `00560_jspehss_70_0_70_178_2` | journal_en | Japan Society … Conference Proceedings | absent |
| A | `00889_thpt_22_0_22_0_28` | journal | 東海北陸理学療法学術大会誌 | absent |
| A | `00207_jfsc_130_0_130_628` | journal + journal_en | 日本森林学会大会発表データベース / The Japanese Forest Society Congress | unknown |
| B | `00458_jfeskouen_138_0_138_103` | journal_en | Journal of the Reports of … Meeting | unknown |

清空后统一：`value=null, source=proceedings_gate`、`quality_flags += journal_proceedings`、
`journal` 清空时补 `journal_missing`、原值/来源/人工判据写入 `metadata_audit.journal_proceedings.blocked`、
`metadata_normalized.fields.<field>` 同步置空。备份 `backups/T-20261202-JP-HYGIENE/`（6 篇）。

### 3.3 全库扫描（2501 篇）

`scan_journal_residue.py`：**`gold_absent_residue = 0`**（清空前为 4：00043/00099/00560/00889）。

- `gate_hits = 50`：全部是 `source=regex`（页眉原文印了这一行），按路线 A 设计**不拦**，其中
  gold 判 absent 的 **0 篇** —— 即「gold-A 篇会议录名残留」已归零。
- `diag_only = 97`：诊断宽口径（`学術大会/梗概集/Proceedings/Meeting…`）命中但闸门未拦的值，
  多数是 `大会学術講演論文集` 这类页眉原文；不进本轮处置。

## 四、DATASET-RECALL handoff 已定稿

`coordination/tasks/T-20261202-JP-DATASET-RECALL/handoff.md` 重写为二轮口径：

- 验收表 R **75.7** / P **82.8** / F1 79.1，宏 F1 88.6，golden 15/15，unittest 483 OK；
- **33 个 FN 逐条归因表**（基线 52.9% 时的 33 条）→ 16 已修（表格块 2 / 弱后缀 4 / 强后缀 7 / 服务名·机关 3）、
  17 仍 FN（规则未选中 9 / OCR未读 6 / 部分缺失 2），两轮 gold 同为 70 正例，无新增 FN；
- 回刷 49 补 + 7 重清洗、备份 94=60∪49、golden 3 篇改动、42_103 更正说明。

## 五、指标变化（本次清空带来的）

| 项 | 清空前 | 清空后 |
|---|---|---|
| 期刊 P | 91.8%（FP 19） | **93.0%**（FP 16） |
| 期刊 R / F1 | 97.7% / 94.7% | 97.7% / **95.3%** |
| 宏平均 P/R/F1 | 93.6/85.7/88.9 | 93.6/85.7/**89.0** |
| 微平均 P/R/F1 | 95.4/86.5/90.7 | **95.5**/86.5/**90.8** |

只有 `journal` 进 16 类指标（`journal_en` 不计分）；3 个 FP 减少来自 00043、00889、00207。
00207/00458 是 gold `unknown`（不进召回分母），清空只为口径一致。

## 六、闸门

- `golden.py run --ws main`：**15/15，≠0 ✗0**（4.9s）
- `python -m unittest discover -q`：**Ran 483 tests · OK (skipped=33)**
- `python -m compileall -q metapy coordination/tasks/T-20261202-JP-HYGIENE tools`：**exit 0**
- 清空后复扫：`gold_absent_residue 0`；42_103 `datasets` 仍为 2 条、golden ✓

## 七、遗留 / 风险

1. **闸门正则仍有 3 类缺口**：`講演要旨`（无集）、`大会誌`、`… Conference Proceedings` /
   `NCTAM papers … Congress` / `Journal of the Reports … Meeting`。本轮按纪律未改 `metapy/`，
   下次任何人重跑这 6 篇的 `issue/normalize` 都会把它们写回 —— 建议单开规则卡扩
   `PROCEEDINGS_JA/EN`（并补 6 条单测）。
2. `eval16_report.md/json` / `eval16_failures.json` 未刷新（不在本卡 allowed_files）；
   最新数字见 `coordination/tasks/T-20261202-JP-HYGIENE/eval16_final.{json,md}`。
3. 42_103 的值级重复（表头/脚注各一条）未去重，存在性无影响。
4. 本轮 `out/` 写入只有 6 篇 + golden 15 篇（golden run 自身重写），无并发写者：
   GUI 09:59 重启后 `gui_runs.jsonl` 无新记录。
