# T-20261208-ENTITY-LOCATE 交付说明

- 任务：数据集/基金/软件 三类值错 95 行逐篇定位单
- 基线：`280b918`；分支 `agent/workbuddy/T-20261208-ENTITY-LOCATE`
- 输入：`coordination/eval/tasks_inputs/entity_rule_targets.csv`（数据集 42 / 基金 27 / 软件 26）
- 本卡只定位、不改代码：`metapy/entity.py` 在 forbidden 列表

## 0. 三条结论（影响集成侧怎么排期）

**结论一：`pred` 取的是 `raw`（原文证据串），不是实体名 `name_model`。**
95 行里 **85 行** `pred` 与 `join(raw)` 逐字相同，另外 10 行只差全角逗号/换行归一。
`name_model` 与 `pred` 完全一致的只有 0 行。
后果：基金 `raw` 是整句致谢 → pred 变整句；数据集 `raw` 是含『』和并列名的匹配跨度 → pred 变长串。
**「多值粘连」「值截断」两个类里的大半，本质是取值字段问题，不是抽取错。**

**结论二：改 `entity.py` 规则只能覆盖一部分。**
`rulecheck.py` 复刻 `entity_doc` 的三套块集合与三个抽取器（只读）后逐行比对：
规则能全中 gold 的只有 **5/95**，部分命中 **21/95**，全不中 **69/95**——其中 **16 篇靠 LLM 补上**，
剩下 **53 篇规则与 LLM 都没拿到**（其中 13 行至少有一条 gold 在文本层找不到）。

**结论三：53 篇里有明确的结构性阻塞，不是词表能修的。**
- **数据集/软件读不到 `in_ref` 页**（`load_body_blocks(include_ref=False)`）：5 篇数据集的 gold 直接落在参考文献页，规则必然 0；
  全批共 **28 行** 的 gold 锚点在 `in_ref` 页上（基金因为用了 `include_ref=True` 不受影响）。
- **块类型被排除**：gold 在 `Picture`（图注里写数据来源）5 行、在 `Section-header`（正文挂在小节头下）6 行。
  软件/数据集的块集合是 `CONTENT_TYPES|{"Caption"}` = `{Text,Footnote,Caption}`，这两类都进不去。

## 1. 按错因（卡片口径 6 类）

| 错因 | 行数 | 说明 |
|---|---|---|
| 其它 | 61 | 漏抽为主：词典缺、后缀不认、触发词不到、块/页被过滤、LLM 多出与漏项混杂 |
| 命中错误行 | 11 | pred 取到正文提及、脚注机构行、参考文献条目、表头，而不是该实体的来源句 |
| 值截断 | 11 | pred 是 gold 的子串：只回编号不回项目名、丢机构前缀、丢版本号、丢括号说明 |
| 多值粘连 | 8 | 一条 pred 里装了两个以上实体（整句致谢 / 并列书名 / `および` / `and by`） |
| 应判无(源缺失) | 4 | gold 在 unified 任何块都找不到（另有 6 篇是「gold 部分条目找不到」，记在 `其它`+`blocker=gold`） |
| 语种混用 | 0 | 本批没有纯语种错：日英写法差异都伴随「取错行」（如 00214 取脚注机构行），已归入命中错误行 |

## 2. 按阻塞点（给集成侧排序用，CSV 的 `blocker` 列）

| blocker | 行数 | 该改哪里 |
|---|---|---|
| 词典·软件 | 17 | `_SOFTWARE_DICT` 补名（见 §4） |
| 后缀 | 16 | `_DATASET_SUFFIX_STRONG/WEAK` + `_clean_ds_name` |
| LLM | 12 | `ner_lite` prompt / `_merge_records` 采纳策略（不是 `entity.py` 正则） |
| gold | 10 | 评测侧回改（见 §5） |
| raw字段 | 7 | `_rule_records` 的 `raw` 只该存被收下的那一段；或评测改读 `name_model` |
| 基金触发 | 7 | `_ACK` / `_FUNDING_TRIGGER` / `_is_funding_sent` |
| in_ref页 | 5 | `load_body_blocks(include_ref=…)` 口径 |
| 基金词典 | 5 | `_FUNDING_AGENCY` / `_FUNDING_PROGRAM` |
| 编号 | 5 | `_FUNDING_NO_STRICT` 命中后只回编号 |
| 词典·数据集 | 3 | `_DATASET_DICT` |
| accession | 2 | `_extract_datasets` 无 accession 分支 |
| 块类型 | 2 | 块集合加 `Picture` / `Section-header` |
| 合并 | 1 | `_merge_records` 把两个编号并成一条 |
| 机关 | 1 | `_DATASET_ORG` 共现条件过松 |
| 词边界 | 1 | `_alias_rx` 的 `(?![A-Za-z0-9])` |
| head块 | 1 | `merge_out` 跨页合并目标（见 §3.3） |

## 3. 四个值得单独处理的发现

### 3.1 `raw` 当值（7 行直接、影响面更大）

`00206` 的 `name_model` 是 `Ministry of Education, Culture, Sports, Science and Technology`（= gold），
`raw` 却是整句 `respectively. This work was supported in part by grants from the Ministry of Education…`。
评测拿 `raw` 比，于是「正确」被记成「错」。同类还有 `00492`（一句三个资助方）、`00419`、`01110`、`02064`、`29_0`、`00998`。
**建议二选一**：`raw` 只存被收下的片段；或评测侧改读 `name_model`。

### 3.2 块/页过滤（11 行）

- `in_ref=True` 的页整页不进数据集/软件抽取。`00124` 的 gold「内閣府 平成25年版障害者白書」就写在参考文献 `[1]` 里；
  `02115`（E-Stat 木材統計調査）、`02191`（JCPDS 26-1479）、`10`（農林業センサス等 3 条）、`00629`、`00124` 同型。
- `Picture` 块：`2025_1` 的 QGIS/基盤地図情報写在**图注**里；`02193` 的 accession 在图上。
- `Section-header` 块：`01113` 的「Statistical analysis\nThe SPSS Version 14.0…」整块类型是 Section-header → 被丢。

### 3.3 「假合并」：664 字正文连 SPSS 一起消失（1 行，但面可能更大）

`01716` 第 5 页 `u4_7`（664 字正文，末尾 `…conducted by using SPSS 16.0 for Windows.`）被标
`cross_page.role=head, backfilled=True, from=u3_13`，而 `u3_13` **只有 30 字**（`NII-Electronic Library Service` 水印）。
`load_body_blocks` 见 `role=head` 就跳过 → 这 664 字在 body 里完全不存在，任何抽取器都看不到。
扫描本批 95 篇：`role=head` 块 409 个，其中带 `from` 的 97 个，**90 个 head 块正文长度 > from 目标 2 倍**（多数 from 指向 30–40 字的水印块）。
建议作为独立卡：`merge_out` 的跨页合并目标要校验「目标块真的收下了这段文本」。

### 3.4 `_alias_rx` 挡住紧贴版本号

`00903` 的「統計処理はSPSS21.0を用い」——`spss` 右边紧跟 `2`，被 `(?![A-Za-z0-9])` 挡掉。
日文语料 `SPSS21.0` / `SPSS16.0` / `Excel2016` 很常见，建议右边界只挡字母，或对「词典名+数字」特判。

## 4. 待补词表（从 95 行里摘出来的原名）

- **软件 `_SOFTWARE_DICT`（17 行）**：Cluster Creator Kit、Unity、OpenGL、カシミール3D、ホームページ・ビルダー、
  MANDARA、地図を描く！、住所2KML for Excel、z-Tree、lme4、lmerTest、ggplot2、STAT FLEX、Origin（裸名）、
  SENKIN、CHEMKIN2、Xcalibur、IntelliSuite、MIKE by DHI、Definiens/eCognition、S・F・X、OpenURL Generator、
  LinkFinderPlus、ASP.net、LabView、QGIS（词典已有但值在 Picture 块）。
- **数据集后缀（16 行）**：「(協会|工業会|学会)の統計」「(省|庁)が(開示|公開)した.+データ」「標準.+データ」
  「XX データベース Y」形态（名字在前、产品名在后）、「Statistical Data on …」「Report on …」、
  「(IKONOS|QuickBird|Landsat).+画像」、「学会の統計調査」。
- **基金触发（7 行）**：`_ACK` 补 **委託研究 / 委託事業 / 受託研究費 / 委託プロジェクト研究 / 研究助成金提供**；
  同时收紧「机构名+支援」即收的口子（`01827`、`02046` 就是这样把正文政策名收成基金的）。
- **基金词典（5 行）**：`Utilization and Sequestration … program`、`National Natural Science Foundation of China`（带编号整句）、
  `Long-Term Research Project`、`SIP` / `ImPACT`、`research project for utilizing advanced technologies…`。
- **编号（5 行）**：命中编号时 `name` 要保留项目全串，而不是只留 `18750194` / `23K09266` / `JP18am0101065` / `99L01203`。

## 5. gold 本身有问题（10 行，建议回改评测集）

| 行 | doc | 问题 |
|---|---|---|
| 01 | 00102 | gold 括号里的「monthly precipitation and average temperature， 2000 and 1971–2000」全文不存在，只有地名 Utsunomiya |
| 25 | 01233 | 「内閣府「外国人労働者の受け入れに関する世論調査」」文本层无（其余 3 条已对上） |
| 27 | 01273 | 「国土地理院 1:25，000 地形図「Kotaki」「Echigohiraiwa」」文本层无 |
| 36 | 01859 | 「各都道府県作成の…報告書 2019年データ（約2万活動組織）」是合成描述 |
| 38 | 02145 | 「病床予約システム（…院内構築システム）」是自建系统，是否算 software 需定口径 |
| 55 | 59_3-4 | gold 单个字母 `R`，全文无 R 的出现（正文只有 SPW Ver. 2） |
| 58 | 00310 | gold 内部重复：`xgboost` 与 `XGBoost` 同物，去重后 pred 已全中 |
| 76 | 01045 | 「みりん製造企業・化工でんぷん製造企業からの受託研究費」文本层无 |
| 78 | 01061 | 前 2 条（Webページアーカイブ / Twitter・ブログのクロールデータ）文本层无 |
| 80 | 01096 | 「S·F·X KnowledgeBase」「CrossRef MDDB」都不在原文（全文只有裸 CrossRef） |

## 6. 校验方式

`annotate.py` 写盘前三条硬断言，任一不过 `SystemExit(1)` 且不写文件：

1. 指定了 `uid` 的，该块必须存在（34 行带 uid 的候选块全部命中）；
2. `offending` 是从**该块原文按 fold 定位后切出的连续切片**（不是转写），且已把换行折成空格；
3. 行数 95、列数 13（原 10 + `cause` + `blocker` + `mech`），`cls/doc/gold` 与输入零差异。

辅助证据：
- `probe.py` → `review.txt`（993 行）：逐行给 gold/pred 每条命中块（页/uid/类型/上下文 120 字）；
- `classify.py` → `facts.csv` / `facts.txt`（422 行）：每条 gold/pred 是否在文本层、与对方是包含还是无关、缺项是「有未抽」还是「文本无」；
- `rulecheck.py` → `rulecheck.csv`：复刻 `entity_doc` 的块集合与抽取器，给出「规则能不能抽到 gold」与「pred 来自 rule/llm」。

## 7. 输入缺陷（第 4 次，且这次是致命的）

`entity_rule_targets.csv` 第 15 条（`00568_taiikushi_30_0_30_1`）的 `pred` 字段**内含未转义的换行**，
把一条记录劈成一个 5 字段行 + 一个 6 字段行；`csv.reader` 读出来是 96 行（其中 1 行是假行），
`DictReader` 那行 `doc` 为空 → 直接漏掉一篇。
`repair.py` 已按「首字段是否是 cls 词」判续行把它拼回一条，并改成标准 CSV 转义（pred 内的换行折成空格）。
拼回后 95 条，`cls/doc/gold` 与 git 原版零差异。**生成侧必须用 `csv.writer` 并加引号。**

## 8. 未做 / 风险

- 未改任何代码、未跑 `golden.py`/`unittest`（只读 `out/`，只改输入 CSV 与任务目录）。
- 本批 95 行来自「gold 实测值错」，不含 `entity.py` 的假阳性全集；改词表后必须全库重跑看 FP（尤其 `_DATASET_SUFFIX_WEAK` 放宽后）。
- 「规则能不能抽到 gold」是用当前 main 的抽取器算的；若集成侧先改 `raw`/块集合，这个数会变。
- `01716` 那条「假合并」只有在整链重建 `unified` 后才会消失，回刷 `entity` 不动它。
