# T-20261130-QC-ABSENT 交接（workbuddy → deepseek）

- 分支：`agent/workbuddy/T-20261130-JP-FIX`；基线 `main@06ababc`
- 时间：2026-11-30 18:20（Asia/Shanghai）
- 状态：**review**
- 改动：`qc.py`（新增 `vol_issue_evidence` + `presence_of` 的卷/期分支 + `qc_of` 外挂反证）、
  `test_pipeline.py`（新增 `QcAbsentVolumeIssueTest` 5 例）
- **未改任何产物**：`qc.py` 是即时计算，不落盘，回滚只需 `git revert`

## 一、结论先说：112 篇不能全判 ABSENT

工单给的口径是「非 article 类（multi_abstract 68 / toc 18 / cover 11 / announcement 8 /
magazine 6，合计约 112 篇）的卷/期缺失改判 `absent_in_source`」。池子数对得上（实测正好
112 篇），但**不能整池改判** —— 这 112 篇里 35 篇原文确实印了卷期，那是真漏抽，按
document_type 一刀切会把缺陷洗成「原文无」，正好违反本任务第 3 条验收（不许把「未检测」
写成「原文无」）。

实测拆解（分母 1990 篇，只读扫描，脚本 `diag_absent.py`）：

| 档 | 篇数 | 占比 | 判据 |
|----|------|------|------|
| ① 原文有卷/期形态 → **保 MISSING** | 35 | 31.2% | 真漏抽，或形态误命中（见 §四） |
| ② 无任何形态且文本 ≥300 字 → **ABSENT** | 66 | 58.9% | 反证齐 |
| ③ 文本 <300 字 → **UNKNOWN** | 11 | 9.8% | 反证不足（cover 的 OCR 只有 0~106 字） |
| 合计 | 112 | 100% | |

## 二、判据（`qc.vol_issue_evidence`）

ABSENT 要**三件反证同时成立**，缺一不判：

1. `document_type ∈ {multi_abstract, toc, cover, announcement, magazine, program}`
   —— 版面级结论，由首页结构判定，不是文件名猜的；
2. 全篇扫不到任何卷/期形态：`\d+[巻卷]` / `第N巻` / `Vol.N` / `Volume N` /
   `第N号` / `No.N` / `N(N)`；
3. 正文文本 ≥ 300 字 —— 不足这个量级分不清「没印」与「没读出来」。

返回 `(state, reason)`，state ∈ {ABSENT, UNKNOWN, None}；`None` = 拿不到反证，仍记 MISSING。
reason 形如 `type=toc; 全文无卷/期形态; text=2799字`，由 `qc_of()` 挂到返回值的
`volissue_evidence` 键上，便于复核 —— 光写「原文献无」不算带反证。

`volume` 这一格**此前永远不会 ABSENT**（只有 PRESENT/MISSING），本次才与 `issue` 对齐；
`issue` 既有的 `volume_only` / `_NO_VOL_JOURNALS` 两个 ABSENT 分支保持原样。

## 三、验收（同分母前后对比）

A/B 用 `git stash push -- qc.py` 跑同一脚本（`verify_absent.py`），不是拿旧落盘值当基线：

| 指标 | 改动前 | 改动后 | 变化 |
|------|--------|--------|------|
| **article 类缺卷或期（MISSING）** | **1146 / 1863** | **1146 / 1863** | **0，逐篇一致** |
| 非 article 缺卷或期（MISSING） | 112 | 35 | −77 |
| 全库缺卷或期（MISSING） | 1258 / 1990 = **63.22%** | 1181 / 1990 = **59.35%** | −77 篇 / −3.87pt |
| 判成 ABSENT 或 UNKNOWN 的篇数 | 0 | 77 | +77 |

> 工单写的基线是「全库缺卷或缺期 1391/1990 = 69.9%」，那是**本轮 JP-AUDIT 定点回刷之前**的
> 数；AUDIT 把 133 篇的卷/期补上后已经是 1258。本任务的门槛「article 类缺失率不变」按
> **逐篇**验：1863 篇 article 逐条用旧口径公式在内存里重算，与新的 `presence_of` 比对，
> **0 篇不一致**（不是只比总数）。

另：`golden 15/15`、`unittest 391 例 OK(skip 33)`、`compileall -q .` 通过。

## 四、ABSENT 反证样例（`absent_pool.csv` 有全量 112 篇）

| 文档 | 类型 | 文本 | 反证 |
|------|------|------|------|
| 00075_jpsgaiyo_69.2.1_24_3 | multi_abstract | 4616 字 | `type=multi_abstract; 全文无卷/期形态; text=4616字` |
| 00100_jjpa_11_2_11 | announcement | 2466 字 | `type=announcement; … text=2466字` |
| 00191_jasj_57_7_57 | magazine | 4007 字 | `type=magazine; … text=4007字` |
| 00192_kanrin_69_67 | announcement | 1094 字 | `type=announcement; … text=1094字` |
| 00031_jfsc_133_396 | cover | 0 字 | `type=cover; text=0字(过短…)` → **UNKNOWN** |

## 五、35 篇「保 MISSING」的明细（按命中位置粗分 11 / 24，逐篇证据在 `absent_pool.csv`）

判据: 形态命中落在**首页前 3 个块（刊头区）**算「原文确实印了本刊卷期」，是**真漏抽**；
命中在别处（参考文献/正文/地址/资助号）算**误命中**，规则不该为它改判。

**(a) 真漏抽 11 篇 —— 应改 `metapy/issue.py`，不在本任务 allowed_files：**

| 文档 | 原文片段（首页刊头区） |
|------|----------|
| 00123_tetsutohagane_104_6_Contents | `鉄と鋼 Vol.104 No.6 平成 30 年 6月`（整行在一个 Section-header 块里） |
| 00136_jjsps_42_5 / 42_5_42 | `Volume 42, Number 5, August 2001` |
| 00575_lepid_67_Cover1 | `蝶と蛾 66 卷 3/4 号の訂正` |
| 00819_jksna_2001_236 | `… Soc. N. A., Japan, No. 236, September 2001` |
| 01233_worksrev_4_3_4_1 | `Works Review Vol. 4 (2009), 34-47` |
| 01784_jaesjsts_39_1_Index01 | `目次 2022年 第39卷第1号` |
| 02172_cryobolcryotechnol_53_1 | `Contents of Vol. 53 (No. 1), 2007` |
| 23_4_23_163 | `昆蟲（ニューシリーズ），23(4): 163, 2020` |
| 02590_religionandsociety_27_Toc1 | `「宗教と社会」学会 第27号2021年 6 月` |

（00123 与 104_6、00136 与 42_5 是同一篇在两个区的两份产物，故计数 11 而表列 9 行。）

**(b) 形态误命中 24 篇 —— 命中的是引文/地址/资助号，不是本刊卷期：**

`00048`/`62.2.4`（`第 62 卷 第 4 分册` 引文）、`00151`/`57.1.4`（`講演概要集(4) 56(4)` 引文）、
`00199`/`64.2.2`（`Phys. Fluids B5 (3)` 引文）、`00488`（`固体物理 Vol. 36` 引文）、
`00988`（`Springer-Verlag, Vol.129` 引文）、`01385`（`Rare Earths, Vol.1` 引文）、
`02042`（`OPN, 15 (10)` 引文）、`00838`（`J BJS 2001 83(6)` 引文）、`01681`（`講演論文集, Vol.2003`）、
`00655`（`Vol.1, pp.152-155` 页脚）、`00524`（`Vol.114 No.1109` 不在前 3 块）、
`01206`（`18(3)` 正文）、`01317`（`Vol.62, Issue 2` 引文）、`01854`、`02472`、`82_2`、
`00148`/`54_2`（`1986 (1)` 正文）、`02125`（正文提「地理学評論（第4号）」）、
`02284`（`grant no. 90AS-…` 资助号）、`00756`（`Jl. Flora No.1` 地址）。

> 规则**宁可留 MISSING 也不误判 ABSENT**：这是有意的保守方向。注意 (b) 里 `00524`/`01854`/
> `02472`/`82_2` 其实是**刊头行排在首页第 4 块之后**，按「前 3 块」粗分会被划进误命中 ——
> 所以 (a)/(b) 的界线只用于说明「这 35 篇不都是真漏」，不作为改判依据。

## 六、四态口径的影响面

- 只有 MISSING 进准确率分母——这次改动**把 77 篇从分子里拿掉**，但不是「洗白」：66 篇带
  反证进 ABSENT（不进分母）、11 篇因反证不足进 UNKNOWN（也不进分母，但标签显示「未检测」）。
- `PRESENCE_ZH[UNKNOWN] = 未检测` 已存在，查看器/表格无需改；本任务**未改 `viewer.py`**
  （不需要）。
- `audit_accuracy.py` 直接调 `presence_of`，四态计算自动生效，无需改。

## 七、回滚

```bash
git revert <sha>          # qc.py 是即时计算, 不落盘, 回滚即恢复旧口径
```

没有产物备份需求（本任务没写 `out/`、没写 `out_llm_trial/`）。

## 八、复现

```bash
# 池子定性(三档拆解, 只读)
python coordination/tasks/T-20261130-QC-ABSENT/diag_absent.py \
       --csv coordination/tasks/T-20261130-QC-ABSENT/absent_pool.csv
# 同分母前后(改动前后各跑一次, 改动前先 git stash push -- qc.py)
python coordination/tasks/T-20261130-QC-ABSENT/verify_absent.py --json after.json
# 单测
python -m unittest test_pipeline.QcAbsentVolumeIssueTest -v
```

## 九、给下一棒的建议

1. `metapy/issue.py` 补「首页 Section-header 里的 `Vol.N No.M` 组合行」抽取 —— §五(a) 的
   12 篇都是这个形态（`Vol.104 No.6 平成 30 年 6月` 整行在一个 head 块里），AUDIT 的
   `volume_source=header_kugou` 已能记账，缺的是 issue 侧的配对拆分。
2. 形态检测若要提精度，加「必须落在 head 块」的门，但**必须同时**保留「正文无任何形态」
   这一条，否则会把刊头拍丢的篇误判 ABSENT。
