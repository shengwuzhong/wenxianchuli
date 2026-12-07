# T-20261207-REF-ZERO-19 · 19 篇 references=0 逐篇判定

- 任务：`coordination/tasks/T-20261207-REF-ZERO-19.json`（P0，owner=workbuddy，handoff=deepseek）
- 基线：`cf562c3`（main 现 `0e0cda0`）
- 输入：`coordination/eval/tasks_inputs/refs_zero_targets.csv`（19 行）
- 交付：`coordination/eval/ref_zero_19_review.csv`（19 行 × 18 列）+ 本文件 + `coordination/reviews/T-20261207-REF-ZERO-19.json`
- 未改任何 `metapy/**`、`out/**` 逻辑代码（脚本全在 `coordination/tasks/T-20261207-REF-ZERO-19/`，只读产物）

## 1. 一句话结论

**19 篇没有一篇是「源缺失」，也没有一篇是「文献在图片」。** 17 篇是规则漏抽（可修），2 篇是**指标口径**问题——文献已经抽到了，只是落在 `footnote_refs` 而不是 `references`。19 篇 gold 合计 **203 条**参考文献，现全部为 0。

## 2. 方法（可复现）

1. `probe.py`：把每篇的 `unified/` + `metadata.json` 复制到临时目录，用**当前 main 代码**重跑 `refs.refs_doc`——19 篇重抽后仍全为 0，排除「产物陈旧」这一解释。
2. `dump.py`：打印文献区（`in_ref` 页 / 标题兜底页）内每个块的字数、换行数、首 100 字，逐篇看结构。
3. `classify.py` / `report.py`：统计候选著录行、`_ay_head` 命中率、最长块字数；与 `eval16_gold.json` 对照 gold 条数。
4. 人工逐篇核对原文块（含 00048 单页四个摘要的 `[1]-[3]` 小表、00067 的「【先行研究書誌】」、00593 的 Table 块等）。

## 3. 分类计数（按可回收条数排序）

| # | 类别 | 篇数 | gold 条数 | 篇目 |
|---|---|---|---|---|
| 1 | 裸点号年份条目头不认（`Surname A.B. 2006.`） | 5 | **88** | 02096(26) 01550(19) 01110(16) 00563(15) 00881(12) |
| 2 | 阅读序 / 版面错乱 | 2 | **51** | 00046(42) 01532(12) |
| 3 | 水印粘连（`NII-Electronic Library Service` 前缀） | 2 | **25** | 01716(9) 01979(16)* |
| 4 | 编号条目混在正文块 / `[标签 YY]` 式 | 2 | **16** | 126_3(9) 02340(7) |
| 5 | 脚注式引文、无文献区（含文献紹介体裁） | 2 | **6** | 00165(4) 02138(2) |
| 6 | 指标口径：已在 `footnote_refs` | 2 | **5** | 01297(4) 02311(1) |
| 7 | 标题词表缺项 / 标题与条目同块 | 2 | **4** | 00067(3) 00419(1) |
| 8 | 无标题 `[n]` 小表（兜底未触发） | 1 | **3** | 00048(3) |
| 9 | 文献被 OCR 判成 Table 块 | 1 | **2** | 00593(2) |
| | **合计** | **19** | **203** | |

\* 01979 同时命中「水印」与「裸点号年份」，按主因归到水印行。

## 4. 五个根因（按性价比排序，均给了具体失败点）

### R1 `AY_HEAD` 不认裸点号年份 —— 88 条，最大单点

`metapy/common.py:276` 的 `AY_HEAD` 只接受两种年份形态：`(2006)` 或 `, 2006`。而日语刊的英文文献、农林/畜产/生物类刊大量使用 **`姓 首字母. 年.`**：

```text
Boyer R.F. 2006. Biochemistry laboratory: modern theories and techniques.       (00881 p7 u6_3)
Backer C. A. and Bakhuizen van den Brink Jr. R. C. 1963. Flora of Java 1.        (01550 p8 u7_8)
Andersson K, Schaub A, … Hansson I. 1997. The effects of feeding s…              (02096 p5 u4_9)
Carr, C. E. 1935. Two collections of orchids from British North Borneo.          (01110 p3 u2_6)
Conze, E[dward], trans. 1975. The Large Sutra on Perfect Wisdom.                 (00563 p7 u6_2)
```

实测这三行 `AY_HEAD.match` / `_ay_head` / `_ja_entry_head` **全为 False**。后果是双重的：

- 块级：`_split_entries_block` 的 authoryear 分支 `marks == 0` → 整块 1 段（00563 2581 字/14 行、02096 2675 字/11 行都粘成 1 条）；
- 条目级：`num is None` 时要求 `_ay_head or _ja_entry_head` → 整段被丢。

建议：`AY_HEAD` 增加第三分支 `(?m)^(?=[A-Z])[^\n]{0,120}?[A-Z]\.\s*(?:19|20)\d{2}\.`（大写首字母 + 缩写句点 + 裸年份 + 句点），并在 `_ja_entry_head` 同步。**这是唯一一个改一条正则就能撬动 ~88 条的点，建议第一个做。**

### R2 阅读序错乱 —— 51 条，需版面侧配合

- `00046`：`文 献` 在 p7 `u6_5`，但同页 `u6_4` 是 3989 字的**正文块**（総説后半段），条目 `12）Okaz…` 被排到正文块之后；`in_ref` 把整页计入 → 风格被判 `authoryear`（本应是 numbered），切分与闸门双双失效。
- `01532`：`参考文献` `u5_12` 之后紧接 `5. 実験と考察` `u5_14`，条目块 `u5_13` 反而排在节后；第 2 条与页眉水印粘成 `NII-Electronic Library Service Extraction of Special Effects…`（p7 `u6_4`）。
- `126_3`：条目 `（1） 寺田夏樹：「デジタル ATC」…` 与「むすび」正文、受付日期同块，而 `in_ref` 起点落到 p8（著者紹介页）。

这三篇不是正则能修的，属 `merge_out` 阅读序 / `in_ref` 起点，建议单列。

### R3 水印前缀导致整块被丢 —— 25 条

`01716` 的文献块（p15 `u14_4`，1407 字/16 行，条目 `Clément, R. and B. G. Kruidenier (1983)` 形态**本来能过 AY_HEAD**）因为首行是 `NII-Electronic Library Service Clément, …`，被块级 cleaning 判成 running 行 → **整块 0 块进 L2**（`blocks=0`）。01979 同型。建议：块首水印前缀先剥（`^NII-Electronic Library Service\s*`），再判 running，而不是整块丢。

### R4 标题/区形态 —— 9 条

- `00067`：标题是「【先行研究書誌】」（p14 `u13_16`），不在 `REF_HEAD`；且 3 条条目年份是**漢数字**（二〇二一/一九七六），`YEAR_RE` 只认 ASCII → 即使标题修好也要补漢数字年。
- `00419`：`【参考文献】日経 BP コンサルティング，2003: …` 标题与条目同在 Footnote 块 `u1_9`，`REF_HEAD` 要求标题独占行。
- `00048`：multi_abstract 单页四个摘要各带 `[1]-[3]` 小表（`u0_9/u0_10/u0_30`），无标题；`_noheader_ref_pages` 的 `_REF_TAIL_HINT` 不认 `Phys. Rev. Lett.` / `JPSJ` 这类缩写刊名 → 兜底不触发。

### R5 其他两种形态 —— 9 条

- `00593`：两条文献在 **Table 块** `u0_14`（`<table><tr><td>[1] 西本友成ほか…`），`CONTENT_TYPES` 不含 Table。
- `02340`：条目为 `[blender.org 21] …(2021)` 式（方括号标签 + 两位年），`AY_HEAD` 要 `(19|20)xx` → 零命中。
- `00165`（文献紹介）/ `02138`（トピックス）：引文以「1 行引文 + 大段评述」散在正文 Text 块，无文献区。

### R6 指标口径 —— 5 条（不需要改代码）

`01297` 的 4 条、`02311` 的 1 条**已经抽到了**，落在 `metadata.json` 的 `footnote_refs`，与 gold 条数完全一致；`references` 只收 `in_ref` 区，所以记 0。要不要并入取决于 `eval16` 的口径定义——建议要么合并口径，要么在 gold 侧明确「只算 references」。

## 5. 对「改判源缺失」的回答

**没有一篇建议改判源缺失。** 19 篇在 OCR 文本里都能定位到著录行（01297/02311 已抽到 `footnote_refs`；00593 在 Table 块里；01716 在被打成 running 的块里）。若要从名单里摘掉，只可能是口径问题（01297、02311），不是源缺失。

## 6. 副作用声明（必须记录）

排查初期我直接把 `refs.refs_doc` 跑在真实产物上（`out/01532_jin_125_0_125_KJ00007563162`、`out/02340_pjsai_JSAI2021_0_JSAI2021_3G4GS2i02`）两次，该函数会回写 `metadata.json` 与 `metadata_audit.json`：

- `references` 前后都是 `[]`，**值未变**；
- `metadata.json` 的 `generated` 时间戳被刷新为 2026-12-07 14:5x；
- `metadata_audit.json` 的 `ref_validation` / `ref_style` / `references` 段按当前代码重算（entry_count=0，与原来一致）。

后续 17 篇全部改为在 `_scratch` 副本里跑，未再触碰 `out/`。若需要字节级回滚，这两篇可从 `coordination/backups/`（12-04 版）取回旧 `metadata.json`，但会连带回退 12-04 之后的其他字段，**不建议**。

## 7. 闸门

- 本任务只产出 CSV/JSON/MD，未改代码 → 未跑 `unittest` / `golden`（不适用）。
- `ref_zero_19_review.csv` 19 行 = 输入 19 行，逐行有 verdict + 失败点 + 20 字上下文 + 块定位。
