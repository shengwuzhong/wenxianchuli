# 参考文献「条目切错」80 篇：切分形态定位（2026-12-08）

数据：`coordination/eval/refs_attr_20261208.csv` 里 `class==条目切错` 的 80 篇。产出：`refs_misshape_20261208.csv`（逐篇）+ 本文。过程只读 `out/`、`eval16_gold.json`，未跑流水线、未改 `metapy/`、`unify.py` 或 `out/` 任何文件。

## 一、shape 计数

| shape | 篇数 | 可修性 |
| --- | ---: | --- |
| 内联编号(已修) | 7 | 已修×7 |
| 编号后缺空 | 4 | 是×4 |
| 条目跨块被切碎 | 0 | — |
| 条目被并为一条 | 7 | 是×7 |
| 续行粘到下一条 | 0 | — |
| 无编号纯行式 | 20 | 是×20 |
| 其它 | 42 | 否×30 / 是×12 |

可修性合计：否 30，已修 7，是 43（`是`=改规则现在就能救；`已修`=代码已覆盖、等重跑；`否`=不是切分问题或需 OCR/原文）。

`其它` 内部的子机制（都不是「切分点没命中」）：

| 子机制 | 篇数 | 该改 |
| --- | ---: | --- |
| 条目已对齐 | 14 | `_extract_fields` / `_year_pick`（字段值，非切分） |
| 混合/未定 | 7 | 见逐篇 evidence，多为两种以上形态叠在同一篇 |
| 准入闸误杀 | 7 | `_entry_like` / `_looks_cite`（无年/弱线索条目被拒） |
| 区页未标 | 6 | `refs_doc` 的 L1 `ref_pages` 起点（`in_ref`/`regress.ref_region`）与 `_noheader_ref_pages` 兜底 |
| 括号编号准入误杀 | 5 | `_paren_num_entry_ok`（括号编号条目的准入证据太窄） |
| 多收(正文/区外块混入) | 3 | `refs_doc` 的 L2 块收集（`_in_ref_region` + 类型/running 过滤） |

> 口径 1：`n_pred` 是**当前** `out/<doc>/metadata.json` 复算值，与 `refs_attr_20261208.csv` 快照有 3 篇不同（`00026_ieejpes_132_4_132_4_309` 7→15、`00179_fpj_130_5_130_5_362` 23→34、`00526_jjrs_9_2_9_09020093` 8→9；12-08 内联编号修复后重跑了 178 篇），差异篇以本表为准。
>
> 口径 2：`条目切错` 是按「年份+首作者+首页」键集合判的，所以其中 14 篇的条目数/边界其实已经逐条对齐（见 `其它`/`条目已对齐`），残差属字段值——这批不该再按「切分」修。

## 二、每类的例子与「该改 refs.py 哪个函数」

### 内联编号(已修)（7 篇）

该改：`_split_entries_block` 的内联编号分支（2026-12-08 T-20261208-REF-INLINE-NUM，已落地）

- `00026_ieejpes_132_4_132_4_309`（gold 14 / 现状 15，已修）：`…（ 1 ）「低炭素社会づくり行動計画」, http://w`
- `00179_fpj_130_5_130_5_362`（gold 34 / 现状 34，已修）：`12) Lommel S, et al. EMBO Rep. 2001;2:850-857. / 13) Benesch S, et al. J Cell Sc`
- `00526_jjrs_9_2_9_09020093`（gold 9 / 现状 9，已修）：`…a の1例. 診断病理 2001; 18:403-6. / 9）日本臨床腫瘍学会編．原発不明がん診療ガイドライン`

### 编号后缺空（4 篇）

该改：`_detect_style`（`(?m)^\s*[\(（]?\d{1,3}[\)）.．、]\s` 硬要求编号后有空白）+ `_split_entries_block` 的 numbered 分支 + `common.LIST_MARK`

- `00600_cha1953_2004_97_2004_97_1`（gold 11 / 现状 8，是）：`2）池ヶ谷賢次郎(1988)：茶期，熟度，品種，茶種による化学成分の相違。静岡県茶業会議所編，新茶業全書8版，静岡県茶業会議所，pp.486-493。`
- `01178_jcul_78_0_78_1231`（gold 25 / 现状 22，是）：`5）Kibbee, Jo ; Ward, David ; Ma, Wei. Virtual service, real data : results of a `
- `38_0_38_78`（gold 4 / 现状 3，是）：`4）水源の森百選（林野庁, 1995 年）、日本の重要湿地500（環境省, 2001 年）、ミツガシワ等生育地保護区（滋賀県条例,2008年）の指定等を受けてい`

### 条目跨块被切碎（0 篇）

本批 80 篇里没有独立样本：`_split_entries_block` + `refs_doc` 的跨块缝合（`_complete(prev)` + `new_head`）吸收掉了，没有形成独立可修形态；若后续在别的语料里出现，优先看 `refs_doc` 的缝合段。

### 条目被并为一条（7 篇）

该改：`_split_entries_block` 的 authoryear 分支 + `_ay_head`/`common.AY_HEAD`（条目头年份形态）

- `00006_jasvet_33_1_33_17`（gold 29 / 现状 23，是）：`…[25] B. J. Zimmerman: “A social cognitive view of s`
- `00138_jjsai_23_3_23_404`（gold 35 / 现状 3，是）：`…ol. 23, No. 4（2008，掲載予定） [iGEM] The international Genetically Engineered`
- `00535_irdr_12_4_12_2023.01086`（gold 13 / 现状 15，是）：`…tment of Medical Affairs, National Health Commission of China. Notice on`

### 续行粘到下一条（0 篇）

本批 80 篇里没有独立样本：`_split_entries_block` + `refs_doc` 的跨块缝合（`_complete(prev)` + `new_head`）吸收掉了，没有形成独立可修形态；若后续在别的语料里出现，优先看 `refs_doc` 的缝合段。

### 无编号纯行式（20 篇）

该改：`_split_entries_block` 的 authoryear 分支（缺「一行一条」兜底）+ `_ay_head`/`_ja_entry_head`（年份形态）+ `_entry_like` 的无编号准入

- `00043_geosocabst_2005_0_2005_222_2`（gold 2 / 现状 2，是）：`…星住，1988，地質学雑誌，94，769-781. 紺谷ほか，2004、日本地質学会第111年学区術大会講演要旨 丹後半島北部には、古第三紀の宮`
- `00084_jsis_2010_611_2010_611_157`（gold 25 / 现状 20，是）：`Breit, William=Spencer, Roger W. [1986], Lives of the Laureates Seven Novel Econ`
- `00528_ssi_4_1_4_1`（gold 29 / 现状 17，是）：`Akaike, H.（1973）Information Theory and An Extension of the Maximum Likelihood P `

### 其它（42 篇）

按子机制拆分见上表；例子按子机制各取一条：

- `00010_arepj_53_0_53_199`（区页未标，gold 9 / 现状 2，否）：`市川伸一 (2002). 学力低下論争 ちくま新書`
- `00032_kakyoshi_49_10_49_KJ00003522507`（条目已对齐，gold 6 / 现状 6，否）：`1) 半谷高久, 水質調査法, 丸善, 239 (1960).`
- `00034_pscjspe_2007S_0_2007S_0_187`（混合/未定，gold 3 / 现状 2，否）：`1） NAS979, Profile – Cone frustum cutting test, Aerospace Industries Association`
- `00506_jssep_31_0_31_183`（准入闸误杀，gold 9 / 现状 1，是）：`(2) 総務省・統計局 http://www.stat.go.jp/`
- `00536_let_57_0_57_1`（多收(正文/区外块混入)，gold 41 / 现状 66，否）：`known in Kanazawa (2016b) and the few words with higher frequency of unknown res`
- `01245_ieejpes_132_2_132_2_163`（括号编号准入误杀，gold 15 / 现状 10，是）：`(1) C.W. Gellings: The Smart Grid: Enabling Energy Efficiency and Demand Respons`

## 三、最值得先修的一类：`无编号纯行式`（20 篇）

按篇数排序（`其它` 不是可修的单一类、`内联编号(已修)` 已落地，两者不计入比较）：无编号纯行式 20 > 条目被并为一条 7 > 编号后缺空 4。

`无编号纯行式` 与 `条目被并为一条` 都落在 `_split_entries_block` 的「条目头识别」这一段（前者无编号、后者有编号/标签，但都必须先认出「这一行是另一条的开头」才切得开），合计 27 篇，占 80 篇的三分之一。

这 20 篇 gold 条目的主「年形态」分布（每种年形态对应一条 `_ay_head`/`_ja_entry_head` 判据；少数篇是条目头已认出、但被准入闸拦下，见下文第 3 条）：

| 年形态 | 篇数 |
| --- | ---: |
| 半角括号年(2007) | 6 |
| 句点年后 2007. | 4 |
| 全角括号年（2007） | 3 |
| 姓 年 名（空格分隔） | 3 |
| 逗号年, 2007, | 2 |
| 方括号年[1986] | 1 |
| 逗号年, 2007: | 1 |

机制（三句话）：

1. 这些篇的文献区没有编号/标签，条目靠换行分隔（一行一条）；`_split_entries_block` 的 `authoryear` 分支只按「条目头」切，而 `AY_HEAD` / `_JA_AY_HEAD` / `_ja_entry_head` 只认 `(2007)`、`, 2007,`、`[1986]`、`著者，年，` 这几种年份形态；
2. 语料里实际还有：**全角括号年** `著者（2015）：題名`、**年后冒号** `Surname, 1977: 題名`（AGU/AMS 式）、**年后句点且非缩写名** `Sheehan. 2009. 題名`、**日文全角句点年** `青柳真智子編．2004．『題名』`、**姓 年 名** `Bühnemann 1980 Gudrun …`；另外 `_JA_AY_HEAD` 把作者段限在 30 字内，5 人以上长作者表（`久保和也・柳沢幸夫・利光誠一・… (2002)`）也一律认不出；
3. 认不出头 → 整行被当「上一条的续行」并进前一条（`n_gold` 大、`n_pred` 1~3）；无编号块又过不了 `num is None` 的两道准入闸（`_ay_head/_ja_entry_head` + 著录线索）→ 条目整条丢（`entry_filtered`）。

改法（只动 `metapy/refs.py`，不碰 `common.AY_HEAD` 以免影响别的阶段）：

- `_split_entries_block` 的 `authoryear` 分支加一条**逐行兜底**：块内某行满足「行内含合法年 + 行末有终止符（句点/页码/出版社/DOI）」且不是上一行的续行时，按行独立成条（把现有 `_ja_line_selfcontained` 的思路从「仅日文块」放开到日/英通用，并改成**逐行判定**而不是 all-or-nothing）；
- `_ay_head`（含 `_JA_AY_HEAD`）与 `_ja_entry_head` 扩年份形态：`（年）`、`, 年:`、`. 年.`、`年` 后随 `：`/`．`；
- `_entry_like` 的 `num is None` 分支对「逐行兜底切出的整行」放宽准入（有年 + 行末著录线索即可）；`_paren_num_entry_ok` 的括号编号误杀属于 `其它`，放下一批。

三个证据篇（gold 与现状差最大、形态各不相同的）：

- `01584_jmsj_88_5_88_5_799`（gold 41 条 / 现状 1 条）：`Atkinson, G. D., 1977: Forecasters guide to tropical meteorology. U.S. Air Force`
- `01259_todaibusseironshu_8_0_8_2`（gold 14 条 / 现状 2 条）：`Bühnemann 1980 Gudrun Bühnemann, Der allwissende Buddha. Wien.`
- `00660_asafas_20_2_20_195`（gold 28 条 / 现状 15 条）：`青柳真智子編．2004．『国勢調査の文化人類学一人種・民族分類の比較研究』古今書院.`

## 四、判定口径（可复现）

- gold 条目 = `eval16_gold.json` 的 `references[].raw`（缺 raw 回退 `direct_accuracy.els()`）；预测条目 = `out/<doc>/metadata.json` 的 `references[].raw`。
- 文献区 = `unified/page_*.json` 中 `in_ref=true` 的页；块 = 与 `refs_doc` 同口径（Text/Footnote/Table、剥水印、`_clean_lines`、剔 running 头/关键词块/自引块）。
- 把 gold 条目折叠首段（24/16/12 字）当锚：pred 以它开头=对齐；出现在 pred 内部=并条；pred 不以任何 gold 开头但内含下一条 gold=续行粘下条；两者都不是=碎片。
- 在本进程里复算 `refs_doc` 的四步（区→块→`_split_entries_block`→准入闸），复算条数与产物条数 78/80 一致；不一致的篇只作参考。
- 「区页未标」= 半数以上缺口条目的原文根本不在 `in_ref` 页内；「条目已对齐」= 条数与 gold 相等且逐条对齐，残留属字段值（年份/作者/页码键）问题；「多收」= 预测条数比 gold 多 15%+3 条以上（正文/区外块混入文献区）。

复现：`.\.venv\Scripts\python.exe coordination\eval\refs_misshape.py`（只读、只写本 CSV/MD）。

