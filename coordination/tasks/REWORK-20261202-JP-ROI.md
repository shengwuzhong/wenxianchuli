# 整改工单：ROI 五项（REWORK-20261202-JP-ROI）

- 出单：Integrator（DeepSeek）｜执行：WorkBuddy｜生成时间：2026-12-01 17:01（Asia/Shanghai）
- 基线：`main` @ `e0f111d`（含 `T-20261202-JP-*` 五条任务记录）
- 证据源：`coordination/eval/eval16_report.md`（逐类 P/R/F1）+ `coordination/eval/eval16_failures.json`（**逐条 FN/FP 清单**，本文件所有表格都是它的前 15 行）
- 验收口径：**只看存在性 P/R/F1**（gold presence 四态）；值级列仅参考（基金/软件/数据集 gold=证据句、引文句 gold=符号、正文 gold=摘录，不可直接比）

## 0. 五条的现状（同批 gold 295 篇）

| 任务 | 类别 | P | R | F1 | FN | FP |
|---|---|---|---|---|---|---|
| KW-RECALL | 关键词 | 100% | **38.5%** | 55.6% | 115 | 0 |
| AFFIL-RECALL | 机构 | 96.4% | **68.8%** | 80.3% | 84 | 7 |
| ABS-PRECISION | 摘要 | **73.5%** | 67.4% | 70.3% | 71 | 53 |
| DATASET-RECALL | 数据集 | 78.7% | **52.9%** | 63.2% | 33 | 10 |
| JOURNAL-FP | 期刊 | **86.8%** | 98.0% | 92.1% | 5 | 38 |

---

## T-20261202-JP-KW-RECALL ｜ P0 ｜ 关键词 recall 38.5% → ≥70%

**证据（**`eval16_failures.json` → `关键词.fn`，共 115 条，其中 规则未选中 115 / OCR未读 0 / 部分缺失 0）**

**关键线索**：**705 篇的 `keywords_lines` 非空但 `keywords` 为空**（1144 vs 448）——漏点在「行 → 主项」的赋值/过滤，不在行识别。先查 `issue.py` 里 keywords_lines → keywords 的链路（是否被 confidence/长度/去重门拦掉），再补体例。

| doc | zone | 归因 | gold 摘要 |
|---|---|---|---|
| `00006_jasvet_33_1_33_17` | A | 规则未选中 | Cognitive Load, Cognitive Strategies, Expertise Reversal, Sk |
| `00011_jacc_51_0_51_0_133` | A | 规则未选中 | Electroencephalogram analysis, subspace identification, slee |
| `00038_tjem_208_3_208_3_261` | A | 规则未选中 | matrix metalloproteinase-9 \| tumor necrosis factor α \| C-rea |
| `00052_jsmeiip_2001_0_2001_169` | A | 规则未选中 | Contact Problem \| Micro-slip \| Boundary-Element Method |
| `00066_internalmedicine_56_21_56_8968-17` | A | 规则未选中 | botulism \| botulinum toxin A \| Takotsubo syndrome |
| `00068_bpb_43_10_43_b20-00050` | A | 规则未选中 | propofol \| caspase-1 \| caspase-6 |
| `00087_jjske_15_4_15_TJSKE-D-16-00015` | A | 规则未选中 | Mental model \| Individual differences \| Usability |
| `00092_jsmemecjo_2007.4_0_2007.4_223` | A | 规则未选中 | Conductive Lapping Tape, Electro-abrasive Polishing, Polishi |
| `00102_jes_13_3_13_3_93` | A | 规则未选中 | Australian stringhalt, baclofen, electromyography, exercise, |
| `00106_ajhs_6_0_6_59` | A | 规则未选中 | 特別支援教育, 病弱児, 自立活動, HRQOL |
| `00124_jsmermd_2016_0_2016_2A2-03a5` | A | 规则未选中 | Soft actuator, Pneumatic walker, One-way valve |
| `00132_jappstat1971_33_1_33_1_51` | A | 规则未选中 | information criterion, local linear fitting, optimization, s |
| `00133_dentalradiology_48_4_48_4_61` | A | 规则未选中 | CBCT (cone beam CT), Dental CT, Effective dose / コーンビーム CT,  |
| `00138_jjsai_23_3_23_404` | A | 规则未选中 | biocomputing, bio-inspired computing, evolutionary computing |
| `00139_analsci_32_1_32_79` | A | 规则未选中 | Microfluidics, nanofluidics, nanostructure, Laplace valve, h |

> 完整清单（115 条）见 `coordination/eval/eval16_failures.json`，用 python 读即可：
> `python -c "import json;d=json.load(open('coordination/eval/eval16_failures.json',encoding='utf-8'));print(len(d['关键词']['fn']))"`

**验收**

- recall 38.5% → **≥70%**（gold 187 正例口径）
- `keywords` 非空率 19.7% → **≥32%**（同分母），FP 不得增加（gold absent 而 pred 有 = 0 现在就不许新增）
- 覆盖三类体例：行内 `キーワード：…`、标记独占一行后接词条、`【…】/［…］` 包裹
- golden 15/15、单测全绿、抽 20 篇人工核假阳性 0

## T-20261202-JP-AFFIL-RECALL ｜ P0 ｜ 机构 recall 68.8% → ≥85%

**证据（**`eval16_failures.json` → `机构.fn`，共 84 条，其中 规则未选中 80 / OCR未读 3 / 部分缺失 1）**

**关键线索**：84 个 FN 里 **80 个是「规则未选中」**（存在度 ≥0.8，原文有机构行但没入区）。优先查三条路：①Footnote 块类型过滤是否把机构行当正文 ②`_push_affil_line` 的 AFFIL_HEAD/JP_AFFIL_HEAD 是否漏「独法/官厅/公司」写法 ③机构行无编号时是否被当作者行。

| doc | zone | 归因 | gold 摘要 |
|---|---|---|---|
| `00006_jasvet_33_1_33_17` | A | 规则未选中 | NPO 法人ロッコ, 〒104-0061 東京都中央区銀座 6 丁目 13 番 16 号 銀座 wall ビル UCF5 |
| `00010_arepj_53_0_53_199` | A | 规则未选中 | 法政大学 \| 東京大学 \| 久留米大学 |
| `00032_kakyoshi_49_10_49_KJ00003522507` | A | OCR未读 | 大阪府教育センター科学教育部（558-0011 大阪市住吉区苅田 4-13-23） \| 美原町立さつき野小学校 |
| `00049_jsoft_28_6_28_952` | A | OCR未读 | 筑波大学図書館情報学系 \| 筑波大学大学院図書館情報メディア研究科 |
| `00057_jjca1963_43_2_43_2_AP3` | A | 规则未选中 | 国土地理院 |
| `00063_jsapmeeting_2015.2_0_2015.2_2972` | A | 规则未选中 | 産総研 太陽光発電研究センター |
| `00064_chiikiigaku_31_6_31_27` | A | 规则未选中 | 野村内科クリニック |
| `00084_jsis_2010_611_2010_611_157` | A | 规则未选中 | 西南学院大学商学部 |
| `00095_scej_2007f_0_2007f_0_873` | A | 规则未选中 | 早大理工 |
| `00102_jes_13_3_13_3_93` | A | 规则未选中 | Equine Research Institute, Japan Racing Association \| Educat |
| `00124_jsmermd_2016_0_2016_2A2-03a5` | A | 规则未选中 | 滋賀県立大 \| 滋賀県立大 \| 滋賀県立大 |
| `00133_dentalradiology_48_4_48_4_61` | A | 规则未选中 | 日本大学歯学部放射線学教室 \| 総合歯学研究所高度先端医療研究部門 \| 放射線医学総合研究所重粒子医科学センター医学物理 |
| `00150_circj_82_2_82_CJ-66-0148` | A | 规则未选中 | Department of Cardiology, Nagoya University Graduate School  |
| `00160_jsmemag_105_1005_105_KJ00001449263` | A | 规则未选中 | スズキ (株) \| 三菱重工業 (株) \| （株）IPA |
| `00165_jjsre_32_5_32_KJ00006628872` | A | 规则未选中 | 木村内科・呼吸器科医院 |

> 完整清单（84 条）见 `coordination/eval/eval16_failures.json`，用 python 读即可：
> `python -c "import json;d=json.load(open('coordination/eval/eval16_failures.json',encoding='utf-8'));print(len(d['机构']['fn']))"`

**验收**

- recall 68.8% → **≥85%**
- precision 96.4% 不得下降超过 1pp
- 同时清零「作者行当机构」（`00235`、`01115` 类）
- golden 15/15、单测全绿；抽 20 篇值级核查：机构串不含地址/会员标记

## T-20261202-JP-ABS-PRECISION ｜ P1 ｜ 摘要 precision 73.5% → ≥88%

**证据（**`eval16_failures.json` → `摘要.fp`，共 53 条，gold 为 absent/unknown）**

**关键线索**：**421 篇是「只有 abstract_en、abstract 空」**，833 篇两者都有——53 个 FP 极可能是把英文摘要写进了 `abstract`。先做日/英分流：`abstract` 只收原文语种摘要，英文进 `abstract_en`；只有英文时按规范记 absent 或按 `test_meta_language` 口径处理。

| doc | zone | gold | pred 现填的值 |
|---|---|---|---|
| `00010_arepj_53_0_53_199` | A | absent_in_source | 初等教育から高等教育まで，多様な教育実践の中で，「学習者同士に話し合い，教え合いをさせる」という活動は，よく取り入れられ |
| `00032_kakyoshi_49_10_49_KJ00003522507` | A | absent_in_source | 屋久島は，九州南端佐多岬から南へ約60 kmの所に位置する周囲約135 km，面積500 km²の円形の島である。199 |
| `00064_chiikiigaku_31_6_31_27` | A | absent_in_source | 当院は神奈川県の三浦半島にあり，人口約40万人の横須賀市の西側に位置している．横須賀市の高齢化率は29%に達し，人口の減 |
| `00095_scej_2007f_0_2007f_0_873` | A | absent_in_source | 臓器移植で用いられる免疫抑制剤は、過剰投与すると感染症などの副作用を引き起こす。したがって、患者の免疫機能を把握し、最適 |
| `00136_jjsps_42_5_42_KJ00004362624` | A | absent_in_source | Study of Secondary Pulmonary Perfusion Abnormality in Long-T |
| `00144_jjrt_73_5_73_2017_JSRT_73.5.411` | A | absent_in_source | がんの治療法は大きく「手術療法」、「化学療法」、「放射線治療」に分けられるが、その中で放射線治療は手術療法と同じ局所治療 |
| `00150_circj_82_2_82_CJ-66-0148` | A | absent_in_source | On behalf of the Circulation Journal, I am pleased to announ |
| `00160_jsmemag_105_1005_105_KJ00001449263` | A | absent_in_source | 2001年の建設機械の国内需要は対前年度約18%の大幅な減少となり，各社生残りをかけたリストラと市場競争が行われた。その |
| `00165_jjsre_32_5_32_KJ00006628872` | A | absent_in_source | Cooper の鬼才ぶりはだれもが認めるところで本論文を提出する 10 年以上前の 1983 年に彼が Toronto  |
| `00183_pscjspe_2025S_0_2025S_15` | A | absent_in_source | CFRTP 製ブラインドリベットを試作し、そのリベットによってアルミ板と CFRP 板を接合できるかどうかの確認を行った |
| `00185_circj_79_9_79_CJ-15-0811` | A | absent_in_source | characteristics with 10-fold the axial and lateral resolutio |
| `00191_jasj_57_7_57_KJ00001457723` | A | absent_in_source | こうした折，“光の「光速」一瞬止めた”（Nature 2001 年 1 月 25 日号）のニュースを日経新聞で見つけまし |
| `00213_jscstaikai_28_0_28_23` | A | absent_in_source | 本研究の目的は工業製品の品質管理から得られた。この分野ではしばしば，製品上にある傷の長さ等を評価することが必要になる。し |
| `00222_ajg_2018s_0_2018s_000028` | A | absent_in_source | では，えびの高原の「環境省所管地の旧えびの高原ホテル跡地」に上質な宿泊施設を誘致し，周辺地域を含めたエリア全体の魅力向上 |
| `00461_jssst_35_4_35_44` | A | absent_in_source | ソフトウェア工学の基礎ワークショップは，ソフトウェア工学の基礎技術を確立することを目指し，研究者・技術者の議論の場を提供 |

> 完整清单（53 条）见 `coordination/eval/eval16_failures.json`，用 python 读即可：
> `python -c "import json;d=json.load(open('coordination/eval/eval16_failures.json',encoding='utf-8'));print(len(d['摘要']['fp']))"`

**验收**

- precision 73.5% → **≥88%**
- recall 67.4% 不得下降超过 1pp（防一刀切清空）
- `abstract` 非空率下降不超过 1pp
- golden 15/15、单测全绿

## T-20261202-JP-DATASET-RECALL ｜ P1 ｜ 数据集 recall 52.9% → ≥70%

**证据（**`eval16_failures.json` → `数据集.fn`，共 33 条，其中 规则未选中 23 / OCR未读 6 / 部分缺失 4）**

**关键线索**：33 个 FN：**23 规则未选中 / 6 OCR未读 / 4 部分缺失**。规则未选中为主 → 先扩 `metapy/entity.py` 的 dataset 词典（PDB/NCBI/UniProt/JGI/GenBank/DDBJ/EMBL 等 + 版本号形态），再看 LLM 提名是否覆盖（NER 已跑 82.7%）。OCR 未读的 6 条不要用词典硬凑。

| doc | zone | 归因 | gold 摘要 |
|---|---|---|---|
| `00067_shogakushodoshi_2024_34_2024_1` | A | 规则未选中 | 早稲田大学図書館古典籍総合データベース |
| `00084_jsis_2010_611_2010_611_157` | A | 规则未选中 | Webcat Plus |
| `00087_jjske_15_4_15_TJSKE-D-16-00015` | A | 规则未选中 | 平成25年版消費者白書 |
| `00102_jes_13_3_13_3_93` | A | 部分缺失 | Utsunomiya Local Meteorological Observatory (monthly precipi |
| `00106_ajhs_6_0_6_59` | A | 部分缺失 | 沖縄県総合教育センター研究集録、病弱特別支援学校の研究集録（文献抽出に用いたデータベース、全173件） |
| `00124_jsmermd_2016_0_2016_2A2-03a5` | A | OCR未读 | 内閣府 平成25年版障害者白書（下肢機能障害児童数 約七千人） |
| `00129_jshuppan_52_0_52_1` | A | 规则未选中 | 『出版指標年報』の統計情報 |
| `00228_sanjigen_12_0_12_181` | A | OCR未读 | フリーの顔座標データ [3] |
| `00568_taiikushi_30_0_30_1` | A | 规则未选中 | 文部省年報 各年度版 \| 埼玉県統計書 各年度版 |
| `01273_geosoc_115_8_115_8_423` | A | OCR未读 | 国土地理院 1:25,000 地形図「Kotaki」「Echigohiraiwa」 |
| `01291_swsj_63_1_63_1_29` | A | 部分缺失 | Digital data from the Japan Coast Guard（海上保安庁水路部提供の海底地形デジタルデ |
| `01532_jin_125_0_125_KJ00007563162` | A | 规则未选中 | Nakayoshi と Kuchibue データベース \| 朝日新聞 1993 年版・日本経済新聞 2002 年版（tr |
| `02115_jieenermix_100_1_100_62` | A | 规则未选中 | E-Stat 木材統計調査 木材需給報告書（農林水産省） \| 資源エネルギー庁 B表 市町村別認定・導入量 |
| `02163_jsmemag_105_1005_105_KJ00001449328` | A | 规则未选中 | 日本産業機械工業会の統計 |
| `02180_johokanri_45_11_45_11_798` | A | 规则未选中 | 香港センサス統計局 \| 総務省「平成14年度情報通信白書」 \| 香港電訊管理局 |

> 完整清单（33 条）见 `coordination/eval/eval16_failures.json`，用 python 读即可：
> `python -c "import json;d=json.load(open('coordination/eval/eval16_failures.json',encoding='utf-8'));print(len(d['数据集']['fn']))"`

**验收**

- recall 52.9% → **≥70%**
- precision 78.7% 不得下降超过 2pp
- 33 个漏项逐条归因写入 handoff（哪条改了词典、哪条是 OCR 问题）
- golden 15/15、单测全绿

## T-20261202-JP-JOURNAL-FP ｜ P2 ｜ 期刊 precision 86.8% → ≥93%

**证据（**`eval16_failures.json` → `期刊.fp`，共 38 条，gold 为 absent/unknown）**

**关键线索**：38 个 FP，而 JSTAGE 抽检正确率 91.7% —— 说明错在「不该填的也填了」。三条路排查：①`journal_en → journal` 的回填越界（issue.py 的回填分支）②刊名缩写被错误扩张成全称 ③JSTAGE 刊代码与目录名第二段错配。

| doc | zone | gold | pred 现填的值 |
|---|---|---|---|
| `00043_geosocabst_2005_0_2005_222_2` | A | absent_in_source | 日本地質学会学術大会講演要旨 |
| `00048_jpsgaiyo_62.2.4_0_62.2.4_743_2` | A | absent_in_source | 日本物理学会講演概要集 |
| `00057_jjca1963_43_2_43_2_AP3` | A | absent_in_source | 地図 |
| `00067_shogakushodoshi_2024_34_2024_1` | A | absent_in_source | 篆隷文体 |
| `00075_jpsgaiyo_69.2.1_0_69.2.1_24_3` | A | absent_in_source | 日本物理学会講演概要集 |
| `00094_shogakushodoshi_2010_20_2010_20_81` | A | absent_in_source | 書学書道史研究 |
| `00182_vconf_2022_0_2022_108` | A | unknown | バーチャル学会発表概要集 |
| `00186_toxpt_48.1_0_48.1_AWL2` | A | absent_in_source | 日本毒性学会学術年会 |
| `00207_jfsc_130_0_130_628` | A | unknown | 日本森林学会大会発表データベース |
| `00213_jscstaikai_28_0_28_23` | A | unknown | 日本計算機統計学会大会論文集 |
| `00222_ajg_2018s_0_2018s_000028` | A | unknown | 日本地理学会発表要旨集 |
| `00478_toxpt_52.1_0_52.1_IL-1` | A | unknown | 日本毒性学会学術年会 |
| `00481_jpsgaiyo_63.2.4_0_63.2.4_604_4` | A | absent_in_source | 日本物理学会講演概要集 |
| `00488_jpsgaiyo_57.1.4_0_57.1.4_790_1` | A | absent_in_source | 日本物理学会講演概要集 |
| `00501_jpsgaiyo_68.2.3_0_68.2.3_395_1` | A | absent_in_source | 日本物理学会講演概要集 |

> 完整清单（38 条）见 `coordination/eval/eval16_failures.json`，用 python 读即可：
> `python -c "import json;d=json.load(open('coordination/eval/eval16_failures.json',encoding='utf-8'));print(len(d['期刊']['fp']))"`

**验收**

- precision 86.8% → **≥93%**
- recall 98.0% 不得下降
- 38 个 FP 逐条写归因（映射错/回填越界/缩写误扩）
- golden 15/15、单测全绿

---

## 通用规则

1. 顺序：KW-RECALL → AFFIL-RECALL → ABS-PRECISION → DATASET-RECALL → JOURNAL-FP；改 `issue.py` 的必须串行。
2. 每项收尾：跑验收 → **单独 commit（message 带任务 ID）** → `claim.py set-status <ID> --owner workbuddy --status review --handoff-to deepseek`。
3. 写 `out/` 的定点回刷按 **AGENTS §5.1**：脚本默认 dry-run、`--apply` 才写、写前断言仅目标字段变化、备份落**主工作区**并含 sha256 MANIFEST + RESTORE、前后各一条审计。
4. 禁止：不 push、不改写历史、不动 `layoutx/`/`webfill` 检索层/`langid.py`、不越出各任务 allowed_files。
5. 不许用「清空字段」换精度：每条验收都带了对冲项（非空率/召回/精确率不得下降）。
6. 复测命令（交付前自测）：`python coordination/eval/eval_16class.py` → 对比 `eval16_report.json` 的 `classes[].precision/recall/f1`。
