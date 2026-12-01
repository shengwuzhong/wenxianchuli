# T-20261201-JP-EVAL-GOLD 交接（冻结于 2026-12-01T14:29:21+0800）

## 一、一句话结论

16 类实体标注集已**按验收 5/6 冻结**：703 篇分层样本可复现、16 类正例全部 ≥60（最低「数据集」69）、
295 篇逐条盲标且证据全过 anchor 校验；**唯一未达标项是双标一致率 75.21%（阈值 90%）**，
238 条差异已逐条写入 `adjudication.jsonl`，未做任何自行改判，等评审裁定。

## 二、进度

| 项 | 数 |
|---|---|
| 语料池（`out/` + `zones/zone_b/out/` 有 metadata 的目录） | 1990（A 1132 + B 858，两区无重名） |
| 分层抽样（种子 20261201 写死） | **703** |
| 已标（单标，盲评） | **295**（A 235 + B 60） |
| 未标 | **408** → `untagged.txt`（含 zone/doc/document_type/分层原因，留作后续增量，本轮不标） |
| 双标（种子 20261202） | **60/60 篇全完成**，A 标复用主标注、B 标独立产出在 `annot_dual/B/` |

## 三、冻结指纹（可逐位复核）

```
eval16_gold.json        295 篇 / 5.01 MB
  sha256 = 380516f1a96d388861e6b42f6c99bdc5dec1a4d4dde40e943b039e97adbfc603
eval16_gold_counts.json
  sha256 = 208cb646e36a8c146a7b959277924951431a3e5aa783945df8913530f54fe603
sample.csv              sha256 = 648c46f2230fb501546bb475cce189ced21a8ef995825312d4d7aa56b3aeecb3
冻结时间                2026-12-01T14:29:21+0800
```

`short_of_60` 逐类校验：**16 类全 0**。

| 类 | present | absent | missing | unknown |
|---|---|---|---|---|
| 标题 | 286 | 7 | 0 | 2 |
| 作者 | 276 | 16 | 0 | 3 |
| 机构 | 269 | 22 | 0 | 4 |
| 期刊 | 254 | 24 | 0 | 17 |
| 出版年 | 242 | 32 | 0 | 21 |
| 卷 | 190 | 81 | 0 | 24 |
| 期 | 176 | 88 | 0 | 31 |
| 页码 | 266 | 23 | 0 | 6 |
| 关键词 | 187 | 106 | 1 | 1 |
| 摘要 | 218 | 76 | 0 | 1 |
| 正文 | 277 | 17 | 0 | 1 |
| 引文句 | 236 | 58 | 0 | 1 |
| 参考文献 | 234 | 60 | 0 | 1 |
| 基金 | 74 | 220 | 0 | 1 |
| 软件 | 89 | 205 | 0 | 1 |
| 数据集 | 69 | 225 | 0 | 1 |

## 四、验收逐条自检（`verify_gold.py`，5/6）

```
PASS 1 抽样可复现              sha256 一致, 同种子重跑一致
PASS 2 16 类正例 >=60          16 类全部 >=60
FAIL 3 双标一致率 >=90%        一致率 75.21% (722/960 条), 仲裁 238 条
PASS 4 presence 四态/反证       四态齐全, 问题 0 条
PASS 5 证据 page+uid           6603 条证据, 缺 page/uid 0 条
PASS 6 未改抽取代码             改动 1 个文件, 触及抽取代码 0 个
```

第 6 条的「改动 1 个文件」是 `coordination/audit/*.jsonl`，不属抽取代码。
本任务全程未碰 `metapy/**`、`qc.py`、`viewer.py`、`issue.py`、`front.py`、`cspan.py`、`unify.py`，也未写 `out/`。

## 五、双标一致率（IF-3 未达标，如实上报）

口径按收口要求：present 值 NFKC+去空白后逐字相等算一致；双 `absent_in_source` 算一致；
**任一侧 `missing` 一律不算一致**（`missing`=标注失败，与"原文确实没有"是两个口径）。

| 口径 | 一致 / 总 | 一致率 |
|---|---|---|
| 严格（值逐字，收口口径） | 722 / 960 | **75.21%** |
| 仅状态（忽略值录入粒度） | 912 / 960 | **95.00%** |

238 条差异按性质拆开——这是评审最需要看的一层：

### 5.1 真判断分歧 48 条（5.0%）

| 形态 | 条数 | 含义 |
|---|---|---|
| A=unknown / B=absent_in_source | 22 | **A 保守、B 激进**：反证够不够的分歧，集中在「期/卷/出版年/期刊」（该刊确有卷期但本页未印） |
| A=absent_in_source / B=present | 11 | 真分歧：一方认为原文有该字段 |
| A=present / B=absent_in_source | 9 | 真分歧（反向） |
| A=absent_in_source / B=unknown | 5 | 与第一行反向，B 更保守 |
| A=unknown / B=present | 1 | — |

按字段：期 10、期刊 7、出版年 7、卷 7、参考文献 3、引文句 3、正文 3、数据集 2、软件 2、页码 2、标题 1、机构 1。
**「期/卷/年/期刊」四类占了 31/48** —— 根因是规范 §2 判据 2「类型反证」与判据 1「结构反证」的优先关系没写死：
本页没印卷期，但该刊确实有卷期时，到底算 `absent_in_source`（本页确实没有）还是 `unknown`（不能断定原文没有），两人理解不同。

### 5.2 值录入粒度差异 190 条（19.8%）

| 字段 | 条数 | 典型成因 |
|---|---|---|
| 参考文献 | 38 | 长文献表录前 N 条，A 录 10 条 / B 录 4 条（如 00536 原文 150 条） |
| 引文句 | 37 | **OCR 上标形态不一致**：A 记 `^{1)}`，B 记 `¹）`；同一篇两套形态都"忠实原文" |
| 摘要 | 28 | 摘取长度不同（原文整段 vs 前 271 字） |
| 正文 | 23 | `body_excerpt` 取一句 vs 取两句 |
| 关键词 | 20 | 原文一整行（全角逗号连写）vs 按逗号拆成 5 条 |
| 机构 | 12 | 机构行合并 vs 拆分 |
| 期刊 | 10 | 和文缩写「日緑工誌」vs 全称「日本緑化工学会誌」 |
| 其余 | 22 | 页码/基金/数据集/作者/软件/标题 |

这 190 条**不是判断错误**，是规范 §4「值级规范」缺了三件事：
① 长列表（参考文献/引文句）录多少条、是否必须全录；
② 摘录类字段（abstract/body_excerpt）截断到哪；
③ OCR 上标/脚注的形态归一（`^{1)}` / `¹）` / `1)` 是否视为同一值）。

## 六、需要评审裁的三件事

1. **双标 75.21% 是否可接受**：若认可"仅状态口径 95%"，则偏差主要来自值录入粒度，属规范缺陷而非标注质量；
   若坚持严格口径，则需先补 §4 值级规范再重标双标 60 篇（约 2 人日），不宜直接放宽。
2. **22 条 `unknown` vs `absent_in_source`**：建议在规范里写死「本页无该字段标记 + 该刊该字段必有固定位置 → absent；
   该刊该字段位置不固定或本页是抽印页/无刊头 → unknown」，然后按新口径重标这 48 条。
3. **`document_type` 分层的可靠性**：见 §7.1，抽到的样本里有 4 篇 dt 与实际内容不符，影响分层权重的解释。

## 七、本轮顺带查实的四个事实（对后续任务有用，不在本任务范围）

### 7.1 `metadata.document_type` 有误判（分层据此，需知）

| doc | 标成 | 实为 |
|---|---|---|
| `02284_eaef_9_3_9_201` | `toc` | 完整 Research paper（7 页：Abstract / 1.Introduction–4.Conclusions / 30 条 References） |
| `01681_jsmemsd_2011_0_2011_35` | `program` | 2 页講演論文（生産システム部門研究発表講演会 2011, pp.35-36） |
| `01233_worksrev_4_3_4_1` | `toc` | 14 页全文（有卷期页、正文、文献） |
| `54_2_54_JJID.2001.47` | `toc` | 完整 Review（SUMMARY + 正文 + 56 条文献） |

gold 的 `document_type` 按工单「照抄抽样表」保留原值，未改；但评估时若按 dt 分桶，这 4 篇会落到错桶。

### 7.2 `00057_jjca1963_43_2_43_2_AP3` 的文件名与内容不符

内容是国土地理院《新潟県中越地震災害状況図（10月28日）》单幅地图（OCR 仅 421 字，全是图例/地名），
与文件名 `jjca1963_43_2` 指向的日本地図学会誌论文不相干。标注按图面实际内容判（12 类 absent），已如实记录。
**这是入库环节的错配**，建议在 QC 里加一条「首页文本与 doc 名的刊名/卷期是否互证」。

### 7.3 `00207_jfsc_130_0_130_628` 整页纯白

OCR 全文 16 字符，页图为纯白。按规范判据 3（篇幅反证）**16 类全 `unknown`**，未洗成 `absent`。

### 7.4 分层器 q 值与工单估算差 2.4 倍

工单以 `q_datasets = 0.0854` 推出 703 篇即可让数据集达 60 正例。实测：

| 口径 | 数据集命中 | q | 达 60 需 |
|---|---|---|---|
| 英文 accession 词表（PDB/NCBI/UniProt…） | 72 / 1990 | 0.0362 | 1659 篇 |
| 补日文宽词表（国勢調査/○○データベース/気象庁/CCDC…）后 | 231 / 1990 | 0.1161 | 517 篇 |
| `metadata.datasets` 非空 | 168 / 1990 | 0.0844 | 711 篇 ← 与工单 0.0854 接近 |

工单的 0.0854 应是**预测值口径**，不是原文口径。纯随机抽 703 篇按原文口径只能拿到约 82 篇（且含假阳性），
所以本任务把 `sample.csv` 里的 138 篇稀有类配额篇**优先标注**，才在 295 篇规模上把三类拉到 60 以上。
分层权重已在 `sample_manifest.json` 记 `pool/sampled`，评估时按层加权即可还原全库比例。

## 八、遗留

1. **408 篇未标**（`untagged.txt`）。按当前速率（约 48 篇/轮，含并行自检）约需 9 轮；不标不影响本轮 16 类 ≥60 的验收。
2. **值级规范缺口**（§5.2）：补完才能让双标达到严格口径 90%。
3. **`unknown` / `absent_in_source` 边界**（§6-2）：48 条真分歧里 27 条卡在这。
4. `annot/`（295 篇）与 `annot_dual/`（60 篇 B 标）**未入库**：按收口要求只提交任务目录顶层产物，
   这两个目录留在工作区。若需入库（gold 可复现性依赖它们），请示后补一个 commit。
5. `blind/`（46.6 MB 盲视图）未入库，已在任务目录 `.gitignore` 排除；可用 `blind_view.py --sample` 重建。

## 九、复现命令

```bash
PY="C:/Users/zj/AppData/Local/Programs/Python/Python311/python.exe"
"$PY" coordination/tasks/T-20261201-JP-EVAL-GOLD/presence_scan.py       # 全库 16 类字面命中（13s）
"$PY" coordination/tasks/T-20261201-JP-EVAL-GOLD/sample_eval16.py       # 抽样 703（可加 --verify 校验）
"$PY" coordination/tasks/T-20261201-JP-EVAL-GOLD/blind_view.py --sample # 重建盲视图（不含 metadata）
"$PY" coordination/tasks/T-20261201-JP-EVAL-GOLD/gold_build.py          # 合并 + anchor 校验 + 出 counts
"$PY" coordination/tasks/T-20261201-JP-EVAL-GOLD/dual_sample.py --pick --compare
"$PY" coordination/tasks/T-20261201-JP-EVAL-GOLD/verify_gold.py         # 6 条验收
```

## 十、回滚（可执行，无占位符）

```bash
git checkout HEAD -- coordination/eval/eval16_gold.json coordination/eval/eval16_gold_counts.json
git rm -r --cached coordination/tasks/T-20261201-JP-EVAL-GOLD 2>/dev/null
git checkout HEAD -- coordination/tasks/T-20261201-JP-EVAL-GOLD
```
若要把 gold 退回到「未生成」状态：`rm -f coordination/eval/eval16_gold.json coordination/eval/eval16_gold_counts.json`
（这两个文件是本任务新增，删掉即回到基线；`coordination/eval/` 下其余文件未动）。
