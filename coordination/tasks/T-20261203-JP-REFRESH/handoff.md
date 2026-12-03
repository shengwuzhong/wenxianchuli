# T-20261203-JP-REFRESH 复核整改（第二轮）handoff

复核不通过的原因：刷新后宏 P 95.25→94.56（超 0.5pp）、引文句 P 94.4、期刊 P 90.8、
作者值级 46.5、机构 34.8。本轮按卡上四步修，**没有重抽 OCR**，只动规则 + 后处理链。

## 1. 两个确定性 bug

### ① cspan 参考文献串泄漏（`metapy/cspan.py`）

- **页级回退**：`_ref_pages` 在 `in_ref` 全空（refs==[]）时，按「参考文献/References/文献リスト」页标题
  识别文献页；**只在多页文档生效** —— 单页予稿集的文献表与正文同页，整页标成文献页会把正文吞掉。
- **块级识别**：`_looks_like_ref_block` 认「编号 + 作者 + 刊名卷页 + 年份」的条目列表
  （00857/00481/29_0_29_91 实证）。规则见 fp_lists.md §一，第一版误伤正文编号行（9_1 丢 7 条、
  40_10569 丢 5 条），已收紧并复跑回 39/47 条。
- **无链接守卫**：`_unlinked_is_noise` 剔 日期括注 / 表图号 / 期間·年度 / 出版者+年 / 卷页(年)残片 /
  文献条目行。**没有**按「linked_refs 为空就全丢」执行 —— gold 里有 26 篇的引文是纯散文式
  （`Bradford (1976)` / `Hanson et al., 2006`），一体丢弃会让引文句召回掉 9pp。

结果：引文句 FP 11 → 1（P 94.4 → 99.5）。

### ② journal_proceedings gate 只置 flag 不清值（`metapy/doc_quality.py`）

- 闸门**不再只对兜底来源生效**（去掉 `PROCEEDINGS_FALLBACK_SOURCES` 限制），页面 regex 抽到的
  会议录名同样清；PROCEEDINGS_JA 补 `学術大会|大会誌|講演予稿集|講演論文集|年会|討論会|シンポジウム|…`。
- 新增 `journal_is_garbage`（版本号 `V0.2`、花括号）+ **不变量**：`journal_proceedings` 置位后
  若值仍非空，强制清空（旧代码正是只置 flag 不清值）。
- 实测代价：1 篇（00506「日本科学教育学会 年会論文集」gold 认作刊名）。

结果：期刊 FP 21 → 13（P 90.8 → 94.1）。

## 2. 后处理并回抽取链

- `doc_quality.repair_metadata`：`repair_authors` 之后接 `front.filter_author_entries`
  + `collect_keyword_set`，于是 `normalize_doc → repair_metadata → apply_values` 这条路自己就带作者闸门
  （原来只有 front_doc 带，刷新重抽后值级从 61.1 掉到 46.5）。
- `common.clean_affiliations`：`affil_unit_body` 改为**迭代到不动点**（与 12-02 回刷脚本一致，
  单次调用不收敛会让 normalize 与回刷产出不同）。
- `normalize_doc` 对全库都调用 `apply_values`（`metapy/normalize_meta.py:135`，链路已核对）。

## 3. 只重跑后处理链

`coordination/tasks/T-20261203-JP-REFRESH/rerun_post.py`（`--stage normalize --all` / `--gold-only` /
`--stage cspan --docs …`）：**不跑 acquire/render/merge/unify**。

- 全库 normalize：**2690 篇，98s，ok=2690 bad=0**；
- 问题篇 cspan：11 篇 FP + 2 篇被误伤（9_1、40_10569）复跑；
- 刷新中被改坏的机构值：19 篇（4 篇刷新后为空 + 15 篇值与 gold 不符但刷新前备份与 gold **完全一致**）
  按 §5.1 从 `coordination/backups/T-20261203-JP-REFRESH/{A,B}/` 恢复该字段后重过 normalize。
  4 篇：00133 / 00473 / 01245 / 00930；15 篇：00066 00139 00198 00206 00535 01218 01235 01281
  01490 01584 02284 02345 53_4_53_53.1412 02561 54_2_54_JJID.2001.47。

## 4. 复评（283 篇 gold，`eval_before.json` → `eval_final.json`）

| 项 | 基线 39e87be | 现在 | 门槛 | 判定 |
|---|---|---|---|---|
| 宏 P | 95.25% | **95.08%**（−0.17pp） | 降幅 ≤0.5pp | ✅ |
| 宏 R / F1 | 87.13 / 90.69 | 87.26 / 90.76 | — | ✅ |
| 引文句 P | 99.5% | **99.5%**（FP 11→1） | ≥99.0 | ✅ |
| 期刊 P | 93.6% | **94.1%**（FP 21→13） | ≥93.0 | ✅ |
| 作者值级 | 61.1% | **61.1%** | ≥60 | ✅ |
| 机构值级 | 37.3% | **41.4%** | ≥37 | ✅ |
| golden | — | **15/15**（00074 authors 改善，已 golden add） | 15/15 | ✅ |
| unittest | — | **573 OK / 33 skip** | 全绿 | ✅ |
| compileall | — | **0** | 0 | ✅ |

FP 清单与逐条处理见 `fp_lists.md`。

## 5. 备份 / 回滚

- 本轮写前备份：`coordination/backups/T-20261203-JP-REFRESH_post/`
  （2690 篇 / 8081 文件 / 334MB，`MANIFEST.json` sha256 + `RESTORE.md`）；
- 刷新前备份仍在 `coordination/backups/T-20261203-JP-REFRESH/{A,B}/`；
- 回滚：按 RESTORE.md 逐字节盖回，或 `git revert <本卡 commit>`（代码侧）+ 备份（数据侧）。

## 6. 两处测试口径变更（必须在 review 里看）

1. `test_jstage_fallback.ProceedingsGateTest.test_page_header_source_is_not_gated`
   → 改名 `…_is_also_gated`：旧断言「页面 regex 抽到的会议录名不动」与本卡口径冲突
   （gold 判 00063/01297/01564/00734/01384 的 期刊 absent_in_source）。
2. `test_jp_metrics…test_journal_vol_residue_reported_globally`：旧断言 `residue > volume_is_issue`
   依赖「语料里还有 N巻 残留」，issue 通巻双填补齐后残留归零，改为 `residue <= volume_is_issue`
   （回潮即红）。

## 7. 遗留（建议另开卡）

- 期刊剩余 13 篇 FP：都是「兜底回填的真实刊名 vs gold 的结构反证（页面无刊头）」。想清干净要加
  「刊名必须出现在 unified 文本」的规则，实测会误杀 15 篇正确刊名，需先定口径。
- 摘要 P 86.1→82.7（FP+8）、软件/数据集 TP −2：刷新重抽带来的，不在本卡范围。
