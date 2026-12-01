# 交接：T-20261201-JP-AUDIT-FIX（P0 整改 2/6）

- 任务：`T-20261201-JP-AUDIT-FIX`（P0，评审 §三 #3/#4 must_fix）
- 执行：WorkBuddy ｜ 基线 `agent/workbuddy/T-20261130-JP-FIX` @ `f67679f`
- 依据：`coordination/reviews/T-20261130-JP-FIX-STACK.md` §三、`coordination/tasks/REWORK-20261201-JP-FIX.md` §2
- 状态：**待复审**

## 1. 结论（分母 1990，前后都由本任务脚本 `verify_vsource.py` 现算）

| 指标 | 前 | 后 |
|---|---|---|
| 分母（有 `metadata.json` 的篇，A+B 两区） | 1990 | 1990 |
| `volume` 非空的篇 | 960 | 960 |
| 其中 `audit.issue.volume_source` 非空 | **193 = 20.10%** | **960 = 100.00%** |
| `issue_fallback` | 1（`2025_1`） | **0** |
| `2025_1` 的 `volume_source` | `issue_fallback` | **`header_kugou`** |
| `volume_conflict: null` 的死键 | 196 | **0**（改为有冲突才落键） |
| `volume_conflict` 非空 | 0 | 0（日文库无真实冲突，见 §5） |

**先纠一个数**：工单 §2.3 写的「1829 篇量级」是估的。实测 `volume` 非空的篇是 **960**
（1990 − 1030 空卷）。所以选项 A 的分母是 960，不是 1829。193/960 = 20.10% 与评审给的
"196/1990 = 9.85%" 是两个分母（评审用全库做分母），本任务一律以 **volume 非空 960** 为分母。

回填后的形态分布（仅 `volume` 非空）：

| `volume_source` | 篇数 | 含义 |
|---|---|---|
| `header_kugou` | 937 | 卷号形态（`N巻`/`Vol.N`/`권`/`집`/`卷.期:`/`卷(年)`）或刊头通巻号 |
| `doi` | 3 | 只由 DOI 派生 |
| `unverified` | **20** | 有卷号但用当前来源行复算不出同值（见 §4） |

## 2. 四项 must_fix 怎么改的

### 2.1 通巻判据（`metapy/issue.py`）

旧：`vol_source = "header_kugou" if i_dropped != vol_w else "issue_fallback"`。
`i_dropped` 是「期号与卷号同值且票数更少而被丢弃」的那支，通巻号**正好**满足这个条件，
于是每本通巻刊都被标成 `issue_fallback`。`2025_1` 的实测形态：

```
volume_candidates = {"vol:63": [0,2,4,6,8,10,12,14,16]}   # 9 页
issue_candidates  = {"63": [0]}                           # 1 页 → 被 i_dropped 吸收
→ i_dropped = 63 = vol_w  →  旧判据判 issue_fallback
```

新：`vol_w in vol_go` 时只看「这个 `N号` 是不是从**非正文行**读到的」= `vol_w in vol_on_hdr`。

工单 §2.1 建议写成 `+ 支持页 ≥ 2`。照做后全库仍留 **8 篇** `issue_fallback`：

| 文档 | 形态 | 命中行 kind |
|---|---|---|
| `00541_arws_42_0_42_66` | `女性学年報 第 42 号`（1 页） | header |
| `02295_iesj_41_0_41_144` | `異文化間教育 41 号`（4 页） | footer |
| `5` | `『筑波応用言語学研究』16号`（15 页） | header |
| `00655_ritsumeikanasiajapan_1_0_1_152` | `第 1号`（4 页） | header |
| `00980_jinnavi_188_0_188_…` | `188号`（1 页） | header |
| `02476_kanrin_103_0_103_10` | `第 103 号`（1 页） | header |
| `02492_uhs_2011_73_2011_66` | `都市住宅学 73号`（2 页） | footer |
| `02516_kanrin_54_0_54_…` | `第 54 号`（4 页） | header |

8 篇全是 1~4 页短篇、命中行 kind 全是 header/footer —— 通巻号在刊头只印一次，页数条件把
合法证据判死了。故**去掉页数条件**，只留 `vol_on_hdr`，验收「`issue_fallback` = 0」才成立。

去页数条件不会放进噪声，理由在代码里也写了：`vol_go` 这支的 `hdr_line` 只可能等价于
`kind != "text"` —— 同时含「N巻」「N号」的行会被 `_looks_like_hdr` 判真，但那时
`has_kanji_vol` 已为真，号在上一支就被记进 `issue` 了，落不到 `vol_go`。
正文裸号那族（`00525`）kind 是 `text`，仍判 `issue_fallback`（单测锁住）。

### 2.2 单测改真实形态

`test_tongkwan_number_is_header_kugou` 原来是 1 页合成样本（issue 与 volume 同票），
判据一改还照样过 —— 假通过。现在喂 **9 页真实形态**（`2025_1` 原样）：

```python
src = ([(p, "h", u"活断層研究 63号 1~17", "header") for p in range(9)]
       + [(9, "h", u"活断層研究 No. 63", "header")])
# 断言: vol:63 支持 9 页 / issue_candidates == {"63": [9]} / issue 被吸收为 None
#      / issue_dropped_same_as_volume == 63 / volume_source == "header_kugou"
```

另加 `test_single_page_header_tongkwan_is_header_kugou`（`00541` 形态），锁住
「1 页短篇刊头通巻号也是合法卷号」，与 `test_body_bare_number_is_issue_fallback`
合成一对：**刊头 `N号` → 卷；正文裸 `N号` → 期号顶替**。

### 2.3 覆盖口径（写死，选项 A）

> 分母 = `out/` 与 `zones/zone_b/out/` 下有 `metadata.json` 的目录（A+B 合计 1990）。
> 覆盖 = 该篇 `volume` 非空 **且** `audit.issue.volume_source` 非空。
> `volume_source == "none"` 视为有值（本篇无卷号证据），但本任务**不给空卷篇新增**这个键
> （口径取工单选项 A「只对非空 volume 回填」，避免 1030 篇挂 `"none"` 噪声；存量 3 篇
> `"none"` 原样保留）。

结果：**960/960 = 100.00%**。验收命令：

```
python coordination/tasks/T-20261201-JP-AUDIT-FIX/verify_vsource.py
```

### 2.4 `volume_conflict`：从恒 null 改成「有冲突才落键」

旧判据只比 `vol_juan`（刊头「N巻」）与最终卷号，而「N巻」本身就在 `vol_vol` 组里 →
永远相等 → 全库 0 样本、键恒 null（196 篇挂着 null 的死键）。

新实现两件事：

1. **按组比**：`vol_pick` 记下赢家来自哪一组（`kwan`/`vol`/`jip`），其余组若也有赢家且值
   不同，才记 `{"value","from","pages","chosen","chosen_from"}`；
2. **有冲突才落键**：不冲突就 `pop` 掉这个键 —— 键在 = 有冲突，键缺 = 无冲突。

196 篇存量死 null 全部清掉（`cleared` 3 篇 + `filled` 路径顺带清 193 篇 → 实际 196 篇归零，
`verify_vsource.py` 复核 `volume_conflict` 非空 = 0、死 null = 0）。

## 3. 回填脚本怎么保证不越界（`backfill_vsource.py`）

不跑 `issue_doc`（会重算 journal/year/volume/issue/pages，破 JP-VOL 与 JP-AUDIT 已过验收），
也不跑 `normalize_doc`。做法：

1. 用 `issue.collect_source()` 收集**与生产完全相同**的来源行（该函数本次从 `issue_doc`
   里抽出来，就是为了一处实现、两处调用）；
2. `issue.extract()` 重算，只取 `volume_source` / `volume_conflict`；
3. **只有重算卷号 == `metadata.volume.value` 才回填**（不是则记 `unverified`/`volume_mismatch`，
   绝不改卷号）；
4. 写前把该篇 `metadata_audit.json` 复制到主工作区；写后重读，**逐键比对**，除
   `issue.volume_source` / `issue.volume_conflict` 外有任何变化立即整篇回滚（本轮 ROLLBACK = 0）。

一轮 `--apply` 结果：`filled 940 / unverified 20 / cleared 3 / skip_none 1012 / volume_mismatch 15`
= 1990。二次 `--apply`（幂等验证）：`already 943 / unverified 20 / skip_none 1012 / volume_mismatch 15`，
**新写 0 篇异值**。

## 4. `unverified` 20 篇（新增状态，需个案核）

语义：`volume` 有值，但用当前来源行复算不出同值。**没有改卷号**（改值等于重开 JP-VOL 验收）。

清单（`stored` = 现值，`recomputed` = 当前来源行复算值）：

| 文档 | stored | recomputed |
|---|---|---|
| `02274_jscejseee_72_4_72_I_659` | 72 | 35 |
| `123_3_123_3_623` | 3 | 123 |
| `126_3_126_3_345` | 3 | 126 |
| `17_5_17_553` | 5 | 17 |
| `33_1_33_17` | 1 | 33 |
| `49_10_49_KJ00003522507` | 10 | 49 |
| `66_1_66_79` | 1 | 66 |
| `68_11_68_11_2853` | 11 | 68 |
| `76_11_76_2674` | 11 | 76 |
| `00756_eaef_11_2_11_65` | 1 | 11 |
| `00964_jscejer_68_6_68_II_527` | 68 | 40 |
| `01363_fmsj1963_46_2_46_73` | 137 | 46 |
| `01410_jspccs_31_1-2_31_310114` | 2 | 31 |
| `01868_faruawpsj_54_2_54_186` | 10 | 53 |
| `02469_jibi_63_Suppl.1_63_S1` | 1 | 63 |
| `23_3_23_404` | 3 | 23 |
| `46_2_46_2_185` | 2 | 46 |
| `48_4_48_4_61` | 4 | 48 |
| `56_4_56_243` | 4 | 56 |
| `58_2_58_87` | 2 | 58 |

**结构性发现**：16 篇的现值是「**期号**」（`stored` 等于目录名里的期次段，如 `123_3` → 3），
复算值是卷号 —— 即 JP-VOL 治过的「期当卷」在 `volume` 值上仍有残留（20/960 = 2.1%）。
这不是 audit 能修的（改值属 JP-VOL 范围），已作为遗留单独立项建议写进 §7。
剩下 4 篇（`02274`/`00964`/`01363`/`01868`）两边都对不上，需人工看图。

## 5. `volume_conflict` 没有真实样本，为什么仍保留这个键

全库干跑 0 篇存在「两种卷号体系打架」（日文库不用 `권/집`，`N巻` 与 `Vol.N` 由同一支投票，
天然不冲突）。工单 §2.4 允许「做不到就删键并说明」，这里选**不删键、改语义**，理由：

- 下游（`field_audit` / `review_today`）按固定键读，删键会让它们取值报错；
- 「有冲突才落键」比「恒 null」信息更强：键存在即异常，比重载 null 更有用；
- 语义由单测 `test_conflict_between_two_volume_systems` 固定（页眉 `Vol. 42` 2 页 vs
  `제40권` 1 页 → 记 `{"value":42,"from":"vol","pages":2,"chosen":40,"chosen_from":"kwan"}`）。

若评审要求「必须有真实样本」，只能等中文/韩文库入库后再验；日文库确实没有。

## 6. 数据写入、备份、闸门

**写了哪里**：`out/` 与 `zones/zone_b/out/` 共 **963** 个 `metadata_audit.json`
（940 filled + 20 unverified + 3 cleared），只改 `issue.volume_source` /
`issue.volume_conflict` 两个键。

**备份（主工作区，逐篇逐字节）**：`coordination/backups/T-20261201-JP-AUDIT-FIX/{A,B}/<doc>/metadata_audit.json`
—— **963 个文件 / 14 MB**。整篇回滚命令（可执行，勿用占位符）：

```
cp -r coordination/backups/T-20261201-JP-AUDIT-FIX/A/. out/
cp -r coordination/backups/T-20261201-JP-AUDIT-FIX/B/. zones/zone_b/out/
```

**golden 写 out/**：`golden.py run --ws main` 会重写 15 篇样本的 metadata，脚本自带
`out/<doc>/_metadata_pre_golden.json` 备份（**15 个文件**）。本轮复核：15 篇的 `funding` /
`software` / `datasets` 三键与 `_metadata_pre_golden.json` **逐键零差异** —— 即本轮 golden
没有改动实体三键（NER-COVERAGE 的 1985/1990 遗留是上一轮留下的，已在 `T-20261201-JP-KW-FIX`
handoff §6 登记待裁决，本任务未加深）。

**三闸门**：

| 闸门 | 结果 |
|---|---|
| `python golden.py run --ws main` | **✓15 ✗0**（5.5s） |
| `python -m unittest discover -p "test_*.py"` | **Ran 400 tests, OK (skipped=33)** |
| `python -m compileall -q metapy *.py` | exit 0 |

## 7. 遗留（不在本任务 allowed_files，未动）

1. **`unverified` 20 篇里 16 篇是「期当卷」残留在 `volume` 值上**（§4 表）。
   建议单独立项 `T-20261201-JP-VOL-RESIDUE`：只改这 20 篇的 `volume`，逐篇看图定值，
   改完再跑一次 `backfill_vsource.py --apply` 把 `unverified` 收成 `header_kugou`。
2. `volume_mismatch` 15 篇：`metadata.volume` 为空、当前来源行复算却有值（如
   `00793_nihonbungaku_59_12_59_…` 复算 1、`02283_rsjars_87_Suppl_…` 复算 87）。
   属「该抽没抽到」而非「抽错」，不在本任务范围（改值 = 重开 JP-VOL）。
3. `volume_conflict` 日文库无真实样本（§5）。

## 8. 改动文件

| 文件 | 改了什么 |
|---|---|
| `metapy/issue.py` | 抽出 `collect_source()` / `excluded_heads()`；通巻判据改 `vol_on_hdr`（去页数条件）；`vol_pick` 记来源组；`volume_conflict` 按组比 + 有冲突才落键 |
| `test_pipeline.py` | `VolumeSourceAuditTest` 8 例（9 页真实形态、单页刊头、正文裸号、两体系冲突、`volume_conflict` 键缺失） |
| `coordination/tasks/T-20261201-JP-AUDIT-FIX/backfill_vsource.py` | 回填（逐篇备份 + 逐键校验 + 越界回滚） |
| 同上 `verify_vsource.py` | 验收量具（分母/覆盖/分布/issue_fallback/2025_1） |
| 同上 `vsource_runs.jsonl` | 每轮干跑与 apply 的统计 + 逐篇明细（含 unverified / mismatch / ROLLBACK） |
