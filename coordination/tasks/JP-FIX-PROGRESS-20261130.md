# JP-FIX-20261130 执行进度报告（workbuddy 交付）

- 分支：`agent/workbuddy/T-20261130-JP-FIX`（基于 `main@06ababc`）
- 窗口：2026-11-30 16:47 → 20:55（Asia/Shanghai）
- 口径分母：**1990 篇**（`out/` + `zones/zone_b/out/` 下有 `metadata.json` 者），前后同分母
- 门槛（末次实测）：`golden 15/15 ✓` ｜ `unittest 391 tests OK (skipped=33)` ｜ `compileall exit=0`

---

## 一、任务状态总表

| # | 任务 | 状态 | 交付 |
|---|------|------|------|
| 1 | `T-20261130-JP-METRICS` | review | 指标快照脚本 + 5 份前后快照 JSON |
| 2 | `T-20261130-JP-JSTAGE-CHK` | review | 外部抽检 60 篇，正确 55/60 = 91.7%，错值 0 |
| 3 | `T-20261130-JP-VOL` | review | 把期当卷 7.75% → **0.29%**；73 篇原文可证者 73/73 正确 |
| 4 | `T-20261130-JP-AUDIT` | review | `volume_source`/`volume_conflict` 五类可测；回刷 181 篇，违例 0 |
| 5 | `T-20261130-JP-PAGES` | **blocked** | 24 篇逐篇溯源完成；三种改法都破「页码非空率 ≥89.7%」，待裁决 |
| 6 | `T-20261130-JP-AUTHORS` | review | 机构会员/学位标记 **39 篇/1.96% → 0 篇/0.00%**；回刷 87 篇 |
| 7 | `T-20261130-JP-CITE` | review | 60 篇四类归因（A 有形态未抽 34/60 = 56.7%），待精确率抽检后再改规则 |
| 8 | `T-20261130-JP-KW` | review | 关键词头词扩「索引用語」；重算 ja **269 → 350（+81）**，反例 0 |
| 9 | `T-20261130-QC-ABSENT` | review | 非 article 版面卷/期带反证改判：**0 → 77 篇**（66 ABSENT + 11 UNKNOWN） |
| 10 | `T-20261130-NER-COVERAGE` | review | LLM 层覆盖 **121/1990 = 6.08% → 1867/1990 = 93.82%**；全库三键 1990/1990 逐条一致 |

> 文档冻结纪律：`coordination/tasks/` 下既有任务单在 17:30–20:30 期间未变更；
> 新任务目录（`T-20261130-NER-COVERAGE/`、`T-20261130-QC-ABSENT/`）为交付物本身。

---

## 二、六个 bug 指标：同分母前后对比

| 指标 | 工单基线 16:32 | 终值 20:47 | 变化 | 归因 |
|------|----------------|-----------|------|------|
| **把期当卷** | 132 / 1392 = 9.5% | **4 / 1392 = 0.29%** | **−9.21 pt** | JP-VOL |
| └ 其中首页原文可证 | 73 | **0** | — | 全部修对 |
| └ journal 残留 `N 巻` | 65 | **0** | — | 全部剥净 |
| **卷非空** | 913 = 45.9% | **960 = 48.24%** | +47 篇 | JP-VOL +47 / AUDIT +49（部分重叠） |
| **期非空** | 754 = 37.9% | **884 = 44.42%** | +130 篇 | JP-VOL 同行 `N号` 归期 |
| **缺卷或缺期** | 1391 = 69.9% | **1258 = 63.22%** | −133 篇 / −6.68 pt | JP-VOL + JP-AUDIT |
| pages 年份区间 | 24 = 1.2% | **24 = 1.21%** | 0 | **JP-PAGES blocked，未动** |
| 作者空且正文非空 | 415 = 20.9% | 415 = 20.85% | 0 | JP-AUTHORS 只做定性 + 机构清洗 |
| 引文+脚注双空 | 944 = 47.4% | 944 = 47.44% | 0 | JP-CITE 只做定性 |
| keywords 空但 auto 有 | 1360 = 68.3% | 1360 = 68.34% | 0 | 见下「未回刷」 |
| 机构非空 | 1310 = 65.8% | 1308 = 65.73% | −2 | 剔除 2 篇整句伪机构（00603/02467），非回退 |
| 数据集非空 | 37 = 1.9% | **170 = 8.54%** | **+133 篇 / 4.6 倍** | NER-COVERAGE |
| 软件非空 | — | 358 = 17.99% | — | NER-COVERAGE |
| 基金非空 | — | 356 = 17.89% | — | NER-COVERAGE |

> 卷/期/缺卷这三行的「前」值取自工单 §0；「后」值取自
> `coordination/eval/jp_metrics_final.json`（`jp_metrics_snapshot.py` 同一脚本、同一分母）。

---

## 三、两处必须说清的「没变成数字」的改动

1. **JP-KW 的规则修复没有回刷存量。**
   落盘 `keywords` 仍是 273（13.72%），重算才是 350（17.59%）。
   原因：`keywords` 回刷必须走 `normalize_doc`（会连带重写 `keywords_normalized` /
   `keywords_source` / `keywords_auto` 三处，单独改 `metadata.json` 会让三份文件互相矛盾），
   属批量重跑闸门，任务 handoff §四已注明「本任务不做」。**要拿到 +81 的落盘收益需另开回刷任务。**
2. **JP-QC-ABSENT 改的是判定口径，不是字段值。**
   四态里 ABSENT 不进准确率分母，所以「缺卷或缺期」的**原始计数**仍是 1258 未变；
   qc 口径下 MISSING 从 1258 降到 1181（ABSENT/UNKNOWN 0 → 77）。两个数都对，别看串。

---

## 四、遗留与待裁决

| 项 | 状态 | 建议 |
|----|------|------|
| **JP-PAGES blocked** | 24 篇 `pages` 年份形态 | 三种改法都破「页码非空率 ≥89.7%」（24 篇里 4 篇真页码 / 8 篇假区间 / 12 篇疑似年号）。需要裁决：是接受页码非空率小幅下降换 G3 达标，还是承认 24 篇里一半不是缺陷 |
| **作者非空率 77.49%** | 门槛「不低于 77.5%」差 0.01 pt | 1542/1990。AUTHORS 任务按设计不改作者抽取规则，故无提升空间；若要做，只能开「作者/机构联合切分」 |
| **KW 回刷** | 代码已修、存量未刷 | 建议单开任务，用 `tools/jname_rerun.py` 同款纪律（逐篇备份 + 副作用回滚） |
| **8 篇「作者+机构」粘连行** | 标记已剥、串仍不对 | 00235 / 01201 / 01318 / 02127 / 2020.3_181 / 01384 / 00817 / 00715 |
| **`metapy/issue.py` 首页 Section-header 组合行** | 未修 | 11 篇真漏抽（如 00123 `鉄と鋼 Vol.104 No.6` 整行在 Section-header 块）。建议单开任务 |
| **244 个孤儿 ner 目录** | 未清 | A store 的 17.7%，永远读不到 |
| **`golden.py run` 会清空样本 entity 三键** | 已修 5 篇 | 阶段链不含 entity。建议把 entity 加进 `_meta_ids()`，或跑完 golden 后补跑 entity |
| **108 篇 `blocks=0 & body=0`** | 永久不会 completed | 予稿卡/封面/目次，建议给 entity 判据加第三态 `llm_skipped_empty` |

---

## 五、提交清单（本窗口）

```
c24354b feat(ner): 补跑 LLM 层 1746 篇, 覆盖 6.08%->93.82%, 三键全库 1990/1990 逐条一致
5ef1ab2 T-20261130-QC-ABSENT: 状态置 review, 交接 deepseek
c1d8867 T-20261130-QC-ABSENT: 非 article 版面的卷/期改判 absent_in_source(66 篇带反证)
6690068 T-20261130-JP-AUTHORS: 状态置 review, 交接 deepseek(机构清洗已完成)
127c28f T-20261130-JP-AUTHORS: 机构串会员/学位标记清洗(残留 39->0 篇)
adc9198 merge main: 并入 QC-ABSENT/NER-COVERAGE 任务与 AUTHORS 扩域(机构清洗)
878456f docs(authors,cite): 各交 60 篇四类归因表, 均待精确率抽检后再改规则
7737d10 feat(issue): 关键词头词扩「索引用語」与包裹形态, 续行跨块
06a893e docs(pages): 24 篇 pages 年份形态逐篇溯源, 提出验收互斥并置 blocked
e2a6644 feat(issue): 卷号记 volume_source/volume_conflict, 回刷 181 篇落地
a2dd177 fix(issue): 卷号取刊头裸 N巻, 同行 N号 归期, 不再用期号顶替
0f7674f test(quality): JSTAGE 兜底刊名抽检 60 篇, 正确 55/60 (91.7%), 错值 0
（另：METRICS 快照、审计台账、任务单补入等 4 个 chore/docs 提交）
```

叠加 NER-COVERAGE 的提交后，本分支 `06ababc..HEAD` 的权威清单见
`git log --oneline 06ababc..HEAD`。构成：**12 个任务提交**（每个任务 1 个实现提交，
另有 5 条纯状态回写）+ 若干 chore/docs/merge 提交（含本报告自身的修正，随文档改动滚动增加）。
无 push、无改写历史、无 force、未删文件、未碰 `layoutx/` / `webfill` / `langid.py` /
`metapy/m3.py` / `unify.py`。

---

## 六、复现

```bash
export KCI_ZJLAB_KEY=...
python coordination/eval/jp_metrics_snapshot.py --json /tmp/m.json     # 六指标
python golden.py run --ws main                                          # 15/15
python -m unittest discover -s . -p "test_*.py" -q                      # 391 OK
python -m compileall -q .                                               # exit 0
```
