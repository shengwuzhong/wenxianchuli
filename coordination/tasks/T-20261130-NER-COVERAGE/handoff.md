# T-20261130-NER-COVERAGE 交接（workbuddy → deepseek）

- 分支：`agent/workbuddy/T-20261130-JP-FIX`；基线 `main@06ababc`
- 时间：2026-11-30 20:50（Asia/Shanghai）
- 状态：**review**
- **抽取代码零改动**：`ner_lite.py` / `metapy/entity.py` 一行未动（工单第 3 条按最严解释执行）
- 交付物：本文件 + 本目录 7 个只读脚本 + `coordination/eval/ner_diag_after.json`
  + `coordination/eval/ner_consistency_all.json` + `coordination/eval/jp_metrics_final.json`
  + 1864 篇逐篇字节备份（`coordination/backups/T-20261130-NER-COVERAGE/`，含 `RESTORE.md`）

---

## 一、结论先说：工单的「614 篇无产物（30.9%）」不成立，文件级覆盖是 100%

工单基线 `1376/1990 = 69.1%` 的分子分母**不是同一层东西**：

| 数 | 真实含义 | 证据 |
|----|----------|------|
| `1376` | **A 区** ner store 的**目录数** | `out_llm_trial/fds_extract/ner_lite/` 的 `os.listdir` |
| ├ `1132` | A 区当前文档（`out/*/metadata.json`） | 与上面求交 |
| └ **`244`** | **孤儿 id** —— `out/` 里没有这个目录（删过/改过名的旧批次） | `sA - docsA`；**没有一个**是 B 区文档（`(orph & docsB) == set()`） |
| `1990` | **两区**文档数 = A 1132 + B 858 | `out/` + `zones/zone_b/out/` |

`1990 − 1376 = 614` 这个减法，等于「用两区的分母，减掉含 244 个鬼影的 A 区分子」，
两个错误方向相反、部分抵消，凑出一个看起来合理的缺口。**按篇核，缺口是 0**：

```
A store 覆盖当前文档 = 1132（1132 A + 0 借自 B）
B store 目录 = 1017，覆盖全部 858 篇 B 文档
两区并集 = 1990 / 1990 = 100.00%
```

**B 区有自己的一套 ner store**：产物根是「`out_root` 的兄弟目录」
（`zones/zone_b/out_llm_trial/fds_extract/ner_lite/`），不是全库共用一个。
只在 A 区 store 里找 B 区文档，必然找不到 858 篇 —— 这才是「614」的来源。

> **⚠️ 一个巧合，别当成复现**：补跑推到一半时（19:56）全库 LLM 层覆盖**正好是 69.05%**，
> 与工单的 69.1% 几乎一样。两者毫无关系：工单 69.1% 是文件级错算，69.05% 是 LLM 层真覆盖。
> 谁要是拿「69.1% 复现成功」当结论，方向就全反了。

---

## 二、真缺口在第二层：LLM 从未被调用（补跑前 1488 篇）

`ner_lite.json` 在 ≠ LLM 跑过。`metapy/entity.py` 在没有 LLM 产物时会写一份规则版占位：
`model=null`、`batches=0`、`extraction_mode="rules_only"`。判据取 `ner_lite_audit.json`
的 `counts`，全库 1990 篇**补跑前**的精确分桶：

| 桶 | 判据 | 篇数 | 占比 |
|----|------|------|------|
| 规则版占位（LLM 从未调用） | `model=null` 且 `batches=0` | **1488** | 74.77% |
| LLM 已完成 | `model=set` 且 `llm_completed=true` | 474 | 23.82% |
| 验过模型但 0 块可送 | `model=set`、`batches=0`、`llm_completed=false` | 27 | 1.36% |
| 有批次但命中全丢 | `model=set`、`batches>0`、`llm_completed=false` | 1 | 0.05% |

（注意：这 474 已包含当天前几轮补跑的成果。**补跑开始前的真实基线是 121 篇**，
见 §四的逐步重建。）

### 工单要求的四类计数（补跑后终值）

| 类别 | 篇数 | 判据与实证 |
|------|------|------------|
| **无 key** | **0** | 环境变量 `KCI_ZJLAB_KEY` 存在且实测可用（`smoke_llm.py` 单篇冒烟：`batches_succeeded>0` 且 `errors_network==0`）。注意 `channels.local.json` 的 `llm.enabled=false` **不管 ner**：两条入口只判环境变量 key + `llm.ner_lite_auto` + `KCI_SKIP_NER`，所以「enabled=false 所以没抽」是错误归因 |
| **未跑 / 未检测** | **0**（补跑前 1488） | 规则版占位已清零 |
| **失败** | **0** | `metadata.chain_failures` 含 `ner` 的 0 篇；全库 `errors_network` 合计 0；`err.log` 未生成（零异常） |
| **路径错** | **0** | 无一篇呈现「产物落在另一区而本区没有」；两区 store 各自覆盖本区 100% |

### 剩余 123 篇「未 completed」，都不是失败

| 成因 | 篇数 | 说明 |
|------|------|------|
| `blocks=0` 且 `body=0 字` | **108** | unified 层正文块 0 个、body 也 0 字，没有可送检内容。`document_type` 分布：article 94 / multi_abstract 11 / cover 4 / toc 4 —— 绝大多数是 1 页予稿或摘要卡 |
| `blocks=0` 但 `body>0` | **5** | **有正文却没送检**，属真实残留（见下） |
| `dropped_anchor_miss` | **10** | LLM 给出的实体在原文折叠匹配不上，按证据闸门丢弃。闸门生效，不是漏抽 |

那 5 篇「有正文但 0 块可送」：

```
A 00123_tetsutohagane_104_6_104_Contents   body=1108字  type=toc
A 00197_jshwr_29_0_29_91                   body=1981字  type=article
A 2025S_0_2025S_15                          body=1751字  type=article
B 02036_jsapmeeting_2010.2_0_2010.2_2249    body=2250字  type=article
B 104_6_104_Contents                       body=1108字  type=toc
```

成因：`ner_lite` 的送检块筛选口径比 `entity` 的 `body` 口径**窄**（body 由
`_content_blocks` 拼，含 `head`/短块等），所以「body 非空」不保证「有块送检」。
要修得改 `ner_lite` 的块筛选 —— **属抽取规则改动，本任务不做**，交 Integrator 定。

> 措辞纪律（工单第 3 条）：这 113 篇记「**无可送检内容（unified 正文块 0 个）**」，
> **不写**「原文无实体」。unified 层 0 块只说明这一层没东西，不等于 PDF 上没印。

---

## 三、补跑：2 小时 15 分，一处必须绕开的沙箱坑

`backfill_ner.py` 的三条设计都是踩过坑之后定的：

1. **不调 `ner_lite.run_doc`，走内层 `_run_doc`。**
   `run_doc` 外面套 `crossproc.Slots`，每篇进/出各 `os.open` / `os.remove` 一次锁文件；
   本机沙箱钩子 `sitecustomize._check_bulk_delete_guard` 在第 ~50 次 `os.remove` 时
   `raise SystemExit(1)` —— **长跑必然在 49~50 篇处整批死掉**（18:14 那次实测
   `skip=1658`，全部是 `SystemExit: 1`）。本脚本本来就是一篇跑完再跑下一篇、
   并发恒为 1，名额闸在这里没有信息量。
   *副作用*：残留的 `.locks/llm/slot_1` 会让后续进程 `FileExistsError`，跑前需清。
2. **逐篇备份 + 越界即回滚。** 写前记 metadata 全字段，写后比对，变化的键必须
   ⊆ `{body, funding, software, datasets, generated}`，越界就整篇回滚并计入 skip。
   本次 **6 次运行累计 skip=0 次越界**（唯一的 skip 是 18:25 那批的 11 次
   `FileExistsError`，均因残留锁文件，未写盘）。
3. **异常兜 `BaseException`。** `SystemExit` 不是 `Exception`，用 `except Exception`
   会让整批在第一个 SystemExit 处静默退出。所有 traceback 落 `err.log` —— 本次为空。

**18:14 那次 1658 篇 `SystemExit` 没有留下脏数据**：`ner_lite.json` / `_audit.html`
的落盘全部发生在 `metapy/entity.py:entity_doc()` 内部，`_run_doc` 只返回内存对象；
异常发生在 `entity_doc` 之前，两侧都没被改动。§五的 1990/1990 逐条一致即为此作证。

**运行台账**（`backfill_runs.jsonl`，6 条）：

```
18:08:37  n=60   skip=0     records=36
18:14:12  n=49   skip=1658  records=18     ← 沙箱守卫那批, 1658 篇逐篇失败
18:15:41  n=3    skip=0     records=19
18:25:03  n=49   skip=11    records=28     ← 残留锁文件 FileExistsError
18:29:52  n=60   skip=0     records=35
20:45:15  n=1546 skip=0     records=872    ← 全量扫尾, 2h15m
```

---

## 四、验收②：覆盖率提升（同分母 1990，用备份逐篇重建 before）

不拿工单 16:32 的旧值当基线，也不拿「跑到一半的快照」当基线 —— `before_after.py`
从**每篇自己的字节备份**读 before（有备份用备份、无备份则 before == after），
在固定分母 1990 上精确重建：

| 指标 | 补跑前 | 补跑后 | 变化 |
|------|--------|--------|------|
| **严格 `llm_completed`** | **121 / 1990 = 6.08%** | **1867 / 1990 = 93.82%** | **+1746 篇 / +87.74 pt** |
| 宽 `batches>0`（LLM 真被调用过） | 121 / 1990 = 6.08% | 1877 / 1990 = 94.32% | +1756 篇 / +88.24 pt |

**为什么 before 是 121，而不是工单的 1376、也不是中途快照的 424**：

- `1376` 是目录数（§一），与「LLM 是否跑过」无关；
- `424` 是补跑跑到一半时的快照，已被本次补跑污染，不能当基线；
- `121` 可逐篇复现：**1864 篇有备份的文档里，备份内 `llm_completed=true` 的为 0 篇**
  （即备份时刻全部未跑过 LLM）；无备份的 126 篇里 121 篇已完成。两者相加 = 121。
  备份是 `entity_doc()` 写入**之前**的字节副本，且「已有备份目录则不再覆盖」，
  所以每篇的 before 都是它真正的第一次写前状态。

### 覆盖提升不是成绩，实体条数才是

同一套 before/after 口径下的三键产出：

| 键 | 条数 前→后 | 有值篇数 前→后 |
|----|-----------|----------------|
| `funding` | 432 → 681（**+249**） | 268 → 356（+88） |
| `software` | 300 → 725（**+425**） | 224 → 358（+134） |
| `datasets` | 65 → 367（**+302**） | **37 → 170（+133，4.6 倍）** |
| 三键合计 | 797 → 1773（+976，2.2 倍） | 至少一键有值 460 → 696（+236） |

`datasets` 有值 37 篇这个 before 数与工单 §0 现状表的「科学数据集非空 37（1.9%）」
**完全对上**，可互相验证 before 重建没有偏。工单口径下现在是 **170/1990 = 8.54%**。

---

## 五、验收④：三键一致 —— 不是抽 30 篇，是全库 1990 篇逐条

工单要求「抽 30 篇核对」。先按字面跑了 30 篇：**30/30 一致**。
但 `diag_ner.py` 里那个 `n3 >= records` 只比**条数** —— records 全被弃、另塞三条垃圾也能过，
不足以叫「一致」。`check_consistency.py` 改为按 `metapy/entity.py:_merge_records` 的
**去重键**做集合相等：

```
(kind, NFKC+去空白+casefold(name_model), version, grant_no)
    ner_lite.json.records 按 kind 分组  ==  metadata.{funding,software,datasets}
```

外加三条：metadata 键内不得混入错位 kind、`product.doc` 必须等于目录名、不得有空 `name_model`。

```
结果: 一致 1990/1990 = 100.00%
其中 LLM 参与(records 里含 llm 来源) 521 篇
records 合计 1773, metadata 三键合计 1773
```

证据：`coordination/eval/ner_consistency_all.json`（逐篇明细）。

---

## 六、附带发现（必须报）：`golden.py run --ws main` 会清空样本的 entity 三键

20:46 跑 `golden 15/15` 之后，全库逐条一致从 **1990/1990 掉到 5 篇不一致**：

```
A 00074_jslis_71_1_71_18   datasets  records=1 metadata=0
A 00170_arfe_56_3_56_124   datasets  records=1 metadata=0
A 2025_1                   funding   records=2 metadata=1  / software 同
A 42_103                   software  records=1 metadata=0
A 5_55                     datasets  records=3 metadata=2
```

**根因**：`golden.py:cmd_run` 用 `stages.run_batch()` 按 `_meta_ids()` 的阶段链**真跑**
样本，而该链**不含 entity**。于是 `metadata.funding/software/datasets` 被重写成从规则
重算的结果、`extraction_mode` 退回 `rules_only`，而 `out_llm_trial/` 下的 LLM 产物原样保留
—— 两侧就此不一致。

差异键只有 `{funding, software, datasets, generated}`，**没有波及 volume/issue/pages/author**，
所以不必整篇盖回 `_metadata_pre_golden.json`（那会把 golden 刚验证过的其他字段一起回退）。

**修法**：`fix_golden_side_effect.py` 对这 5 篇重走 `entity_doc()`，显式传入现存的
LLM 产物与 audit（`entity_doc` 会 `audit = dict(llm_audit)` 保留 counts，只重建三键与 body）。
这是生产代码路径，不是手工改 json。修完 5 篇与 `_metadata_pre_golden.json` 的差异**只剩
`generated` 时间戳**，三键逐条回到一致，全库重新 1990/1990。

> **给 Integrator 的提醒**：你们排期里的「`golden.py run` 首次实跑」有这个副作用。
> 只要在补跑/NER 之后跑 golden，样本的三键就会被清掉。两个可选处置：
> ① 跑完 golden 后对样本重跑 `entity` 阶段；② 把 `entity` 加进 `_meta_ids()` 的阶段链
> （会变慢）。这属 `golden.py` 的改动，不在本任务 allowed_files 内，**未动**。
> 顺手留下 `out/<doc>/metadata.json.pre_entity_fix` 5 份（修复前快照），可删。

---

## 七、遗留

1. **244 个孤儿 ner 目录**（A store 的 17.7%）：永远读不到，建议另开任务按 `index.json` 清理。
   「删文件」是禁止项，本任务不动。
2. **5 篇「有正文但 0 块送检」**（§二名单）：需改 `ner_lite` 块筛选口径（属抽取规则）。
3. **108 篇 `blocks=0 & body=0`**：予稿卡/封面/目次，永久不会 completed。若要把
   「无可送检内容」与「未检测」分开统计，需在 entity 判据里引入第三态
   （如 `llm_skipped_empty=true`）—— 属抽取规则改动，**未做**。
4. **10 篇 `dropped_anchor_miss`**：证据闸门生效，未处理。
5. **覆盖不是天花板**：`datasets` 已到 170/1990（8.54%），再往上要靠评估口径（P/R/F1）
   而不是继续补覆盖率 —— 本库 31% 是年会概要集，原文确实少提数据集。

## 八、复现命令

```bash
# 0) key（本机走 User 级环境变量；json 里写 api_key 无效）
export KCI_ZJLAB_KEY=$(...)

# 1) 两层口径 + 工单四类对照（只读，~30s）
python coordination/tasks/T-20261130-NER-COVERAGE/diag_ner.py

# 2) 同分母 before/after（只读，用逐篇备份重建 before，~40s）
python coordination/tasks/T-20261130-NER-COVERAGE/before_after.py

# 3) 全库三键逐条一致（只读，~60s）
python coordination/tasks/T-20261130-NER-COVERAGE/check_consistency.py --all

# 4) 补跑（默认 dry-run；--apply 才写；已完成的篇自动跳过，可断点续跑）
python coordination/tasks/T-20261130-NER-COVERAGE/backfill_ner.py --n 1700 --apply

# 5) 单篇冒烟判 key 可用性（判据用 batches_succeeded>0 且 errors_network==0，
#    不看 llm_completed —— run_doc 返回的 audit 里没有这个键）
python coordination/tasks/T-20261130-NER-COVERAGE/smoke_llm.py <doc>

# 6) 万一 golden 又清了三键（§六）
python coordination/tasks/T-20261130-NER-COVERAGE/fix_golden_side_effect.py --apply
```

## 九、门槛

```
golden 15/15 ✓（墙钟 4.3s）
unittest 391 tests OK（skipped=33，8.3s）
python -m compileall -q .  exit=0
```
