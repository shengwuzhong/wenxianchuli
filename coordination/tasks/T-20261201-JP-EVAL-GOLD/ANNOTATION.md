# 16 类实体标注规范（T-20261201-JP-EVAL-GOLD）

> 本文件是标注员唯一依据。与工单 `coordination/tasks/T-20261201-JP-EVAL-GOLD` 冲突时，以本文件为准（本文件是工单 §3 的落地细化）。
> 版本：**v2（2026-12-01，整改 P0-1）**。v1 的双标 75.21% 暴露 §4 值级规范缺四类归属规则，
> v2 补齐并给出「状态一致 / 严格值级」双口径（§7）。已冻结的 v1 产物保留，
> 重算不许重标，只许按 §4 归一后重比。
>
> **v2.1（2026-12-02，JOURNAL-FP 路线 A）**：表 4 与 §4.5 重写期刊口径 ——
> 予稿集/要旨集/講演論文集/裸大会名 一律不算刊名（`absent_in_source`，须写反证）。
> 这条**推翻 v2 的「`Proceedings of the Annual Meeting of …` 是正式刊名」**，
> 已按新口径把 37 篇原判 present 改判，`eval16_gold.json` 重建（只动期刊计数）。

---

## 0. 你只能看什么（盲评硬约束）

允许：

- `coordination/tasks/T-20261201-JP-EVAL-GOLD/blind/<区>/<doc>.json` —— 脚本裁出的**纯 OCR 文本视图**，每块带 `[p页:uid]` 标号
- `<doc>/pages/page_N.jpg` —— 页图，OCR 读不清时目视核对

**严禁**打开 `metadata.json`、`metadata_audit.json`、`metadata_normalized.json`、`out_llm_trial/`。里面有系统预测值，看了就会锚定，评估就废了。需要查原文时只看 `unified/page_N.json`（盲视图就是它裁的）。

---

## 1. 四态（沿用 `qc.py`，不许自创）

| 值 | 含义 | 硬要求 |
|---|---|---|
| `present` | 原文有，且能给出证据 | 必须有 `evidence`：`{page, uid, quote}` |
| `absent_in_source` | 原文**确实没有** | 必须写反证（见 §2） |
| `missing` | 原文有，但我没拿到 | 只能在 `present` 的证据也在、只是值抽错/抽空时用 |
| `unknown` | 判不了 | 必须写原因（`notes` 或 evidence 的 `why`） |

**铁律：`absent_in_source` ≠ "我没找到"。** 拿不到反证就只能 `unknown`。这条是 `qc.py` 用血换来的（见 `vol_issue_evidence` 注释：非 article 类型 + 全文无形态 + 篇幅 ≥300 字，三件齐才判 absent）。

---

## 2. 反证的写法

`absent_in_source` 的 `evidence` 条目也必须有 `page` + `uid`，但语义是「**我查了这里，这里确实不是它**」：

```json
"evidence": {
  "关键词": [{"page": 0, "uid": "u0_7", "kind": "counter",
             "quote": "ここは要旨本文。キーワード見出し行は p0~p4 の全ブロックに無い。"}]
}
```

`quote` 必须**逐字**取自该 `uid` 块的文本（脚本会校验，编造会被拒收）。台账里另写 `how` 说明查了哪些页、依据什么结构：

```json
{"page": 0, "uid": "u0_7", "kind": "counter",
 "quote": "ここは要旨本文。",
 "how": "全文 5 页 62 块扫描完毕；无「キーワード/Key words/索引用語」任一标记；末块为本文结论段，无关键词区"}
```

三条判据（照抄 `qc.py` 的思路，满足其一即可判 absent，但 `how` 要写清）：

1. **结构反证**：该字段在原文里必然有固定位置/标记，而那个位置/标记不存在（例：参考文献必在文末且带标题行；关键词必有标记行）
2. **类型反证**：`document_type` 是 `toc`/`cover`/`announcement`/`program` 这类，本身不该有该字段
3. **篇幅反证**：全文不足 300 字（OCR 基本失败），**判 `unknown` 而不是 `absent`**

---

## 3. 16 类判定要点

页码一律用盲视图的 `p` 号（0 起）；`uid` 照抄标号里的值。

| # | 类 | 判什么 | 常见坑（本库实证） |
|---|---|---|---|
| 1 | 标题 | 首页题名区 | 排除页眉 running head（`{Page-header}` 已标出）、目次行、被引文献行；日英双题各记一条（和文进 `title`，英文进 `title_en`） |
| 2 | 作者 | 署名区逐个，保留原文 | **竖排会被 OCR 逐字拆行**（`市`/`沢`/`哲` 三行），要拼回一个人；`○` `＊` `正会員` 是标记不是名字；`1)` `2)` 上标是机构序号，剥掉 |
| 3 | 机构 | 机构行/脚注 | 日本学会的 `正会員/学生会員/工修/工博` 与地址（`〒350-1298 埼玉県…`）**不是机构名**；机构行常带全角冒号 + 长地名，别当正文 |
| 4 | 期刊 | 和文刊名进 `journal`，英文进 `journal_en` | 页眉第一行常是完整刊名+卷期页（`日緑工誌, J. Jpn. Soc. Reveget. Tech., 46(4), 400-404, (2021)`），这是最可靠来源。**予稿集/要旨集/講演論文集/大会名是「会场名」不是刊名**，一律 `absent_in_source`（见 §4.5，2026-12-02 路线 A 裁决；本条推翻 v2 的「`Proceedings of the Annual Meeting of …` 是正式刊名」） |
| 5 | 出版年 | 西历 4 位 | 元号要换算（令和 N = 2018+N，平成 N = 1988+N，昭和 N = 1925+N）但**原文只写元号时照实记元号并注明**；`2015-2016` 这种是页码范围不是年份 |
| 6 | 卷 | `第N巻`/`N巻`/`Vol.N` | **通巻号不得当卷号**；`Vol. 40, No. 14` 的 40 是卷、14 是期，别串 |
| 7 | 期 | `第N号`/`N号`/`No.N` | `通巻 N 号` 记在期并注明「通巻」；`Suppl.` / `Supplement` 是期；`No.19` 是期不是卷 |
| 8 | 页码 | 印刷页码区间 | **`2031—2036` 这种四位数若是真实页码就照实记，不是年份**（`Biol. Pharm. Bull. 30(11) 2031—2036` 实证）；`-181-` / `- 7 -` 是破折号包页码；`S1332` 是补页页码；`pp.` 前缀要去掉；起止相同只写一个数（`743`，不写 `743-743`） |
| 9 | 关键词 | 关键词行（`キーワード`/`Key words`/`索引用語`/`Keywords`） | 有的刊把关键词塞在要旨首行（`Key words：頻脈性心房細動…`）；日文关键词常无分隔符连成一串，**照原文记一条**，不要硬拆；原文没有就 `absent_in_source` |
| 10 | 摘要 | 要旨/抄録/梗概/Abstract/Summary 段 | 日英双摘要分别进 `abstract`/`abstract_en`；`§ 抄録` 这种带节符号的是标题；别把正文首段当摘要 |
| 11 | 正文 | 正文起始到参考文献前 | 页眉页脚、图注、表注不计；只有标题没有正文的 `cover`/`toc` 判 `absent_in_source` |
| 12 | 引文句 | 正文内引文标记：`[1]` / `^{1}` / `（著者 2019）` / `注N` | **与脚注二存一**（`qc.py` 的 `QC_ONE_OF`）：有脚注 `footnote_refs` 也算非空；数学指数 `Y_{i}^{1}` 里的 `^{1}` 不是引文（这是 CITE-BLOCK 修过的坑）；参考文献表里的 `[1]` 编号不算引文句 |
| 13 | 参考文献 | 文末文献表逐条 | 逐条拆 `题名/作者/年/刊/卷/期/页/DOI`，能拆多少拆多少，拆不出就整条进 `raw`；`References`/`文献`/`引用文献` 都是标题行；正文引了但无文献表 → `absent_in_source` |
| 14 | 基金 | 科研費/JSPS/KAKENHI/課題番号/助成金/Grants-in-Aid | 必须有原文证据（通常首页脚注）；只写「本研究は…の助成を受けた」而无编号也算；**不要把致谢里的「ご協力に感謝」当基金** |
| 15 | 软件 | ImageJ/R/SAS/SPSS/MATLAB/Python/COMSOL 等 | 只在「用于分析」语境才算（`R` 单字母极易假阳性，要看到 `R 3.6.1` / `R を用いて` 这类）；`Excel` 只在明确说用于统计处理时算 |
| 16 | 科学数据集 | PDB/NCBI/UniProt/GenBank/**日文统计调查与数据库**（国勢調査/全国消費実態調査/気象庁/CCDC 号/○○データベース） | 日文稿里「数据集」很宽，不止英文 accession；必须是在「用了某数据集」语境；`データ` 单独出现不算 |

---

## 4. 值级规范（v2：新增 4.1~4.4 四类归属规则）

- **原文原样**写进值字段（保留全角/半角、空格、元号、`Suppl.`）
- 同时写 `normalized`：NFKC + 去首尾空白 + 折叠连续空格（由脚本自动生成，不需手写）
- 数字字段（`year`/`volume`/`issue`）能用数字就用数字，不能就字符串原样（`"Suppl.1"`）
- 空值统一 `null`，不要空字符串

### 4.1 长列表（references / citation_spans / keywords / authors / affiliations）

- **逐条拆，禁止连写**：一条一个元素。原文一整行用全角逗号连写的关键词必须拆开——
  `["朝日ソノラマ","ソノラマ文庫"]`，不许写成 `["朝日ソノラマ，ソノラマ文庫"]`
- **录入上限 40 条**：超出时前 40 条照录，第 41 个位置放哨兵字符串 `"…(+M 条)"`（M=省略条数）。
  例：`references` 原文 150 条 → 40 条 + `"…(+110 条)"`
- 哨兵不计入条数、不参与 anchor 校验、不参与比对
- **上限只是录入上限，不影响 presence**：原文有 150 条就是 `present`，不是"太多所以省略"
- `citation_spans` 去重（同一编号重复出现只记一次），顺序按首次出现

### 4.2 截断文本（abstract / abstract_en / body_excerpt）

- 统一**取前 600 字**（按 Unicode 字符计，不按字节）
- 截断时该字段必须置 `"truncated": true`，并在 `notes` 里写原文总字数
- 未截断（≤600 字）时 `truncated` 省略或 `false`
- 摘录必须**从该字段的真实起点开始**，不许从中间挑一句
- `body_excerpt` 起点 = 正文第一个字符（跳过页眉/页脚/关键词区），不许从"绪言"之后起

### 4.3 上标与脚注编号：NFKC 归一

原文的 `^{1)}`、`^{1}`、`¹）`、`¹`、`(1)`、`1)` 一律**视为同一形态**。做法：

- 值里仍写原文形态（原样原则不变）
- **比对与去重时**先归一：全角→半角、上标数字→普通数字、`）`→`)`、去掉 `^` `{` `}` 与空白
- 归一表（`dual_sample.py: norm_sup` 实现）：`⁰¹²³⁴⁵⁶⁷⁸⁹`→`0123456789`，
  去 `^` `{}` `_`，`（）`→`()`，然后 NFKC
- 实证：`00129` 的 A 标 `['^{1)}','^{2)}']` 与 B 标 `['^{1)}','^{2)}']` 一致；
  `00198` 的 `['1)','2)']` 与 `['₁）','₂）']` 归一后也一致

### 4.4 `absent_in_source` vs `unknown`（v2 收紧，替 v1 §2 的模糊表述）

沿用 `qc.py` 的三条反证，**拿不到反证一律 `unknown`**：

| 反证 | 判据 | 落点 |
|---|---|---|
| 类型反证 | 该 `document_type` 结构上不含此字段（`toc` 无摘要、`program` 无正文） | `absent_in_source` |
| 版面反证 | 该字段在本类刊物版面上有**固定位置且该位置存在**，但位置上印的是别的东西 | `absent_in_source` |
| 篇幅反证 | 全文篇幅不足以容纳该字段（1 页予稿无参考文献） | `absent_in_source` |
| **三条都不成立** | 抽印页/无刊头/该字段位置不固定，无法断定原文没有 | **`unknown`** |

**关键分界（v2 明确，用于解决 v1 的 22 条分歧）**——「本页没印卷期」怎么判：

1. 该刊该类文档的卷期**有固定位置**（页眉/页脚/奥付栏），且该位置存在但为空 → `absent_in_source`（版面反证）
2. 该刊该类文档**没有固定位置**（予稿集、抽印本、单页抄録、会议录、年報续页）→ `unknown`

**硬约束**：判 `absent_in_source` 必须能写出反证所在的 `page`+`uid`；写不出就是 `unknown`。
这条是仲裁的判定标准——仲裁时先看主张 `absent_in_source` 的一方能否指出反证位置。

### 4.5 期刊 v3：会议录/予稿集/大会名不算刊名（2026-12-02 路线 A 裁决）

**规则**：以下形态作为 venue 时，`journal` / `journal_en` 一律 `absent_in_source`：

- 日文：`予稿集` / `講演予稿集` / `講演要旨集` / `発表要旨集` / `大会予稿集` / `要旨集` /
  `講演概要集` / `発表論文集` / `大会論文集` / `講演論文集` / `抄録集` / `発表データベース`
- 英文：`Proceedings of … (Meeting|Conference|Congress|Symposium|Convention)` /
  `Meeting Abstracts` / `Extended Abstracts` / `Technical Papers of …` / `Annual (Autumn|Spring) Meeting`
- **裸大会名**（`第 51 回自動制御連合講演会`、`日心第 73 回大会`、`3 次元画像コンファレンス 2004`）同判

**为什么**：这些是「论文发表在哪个会上」的会场名，不是期刊名。旧口径把 J-STAGE 刊代码映射回来的
`日本物理学会講演概要集` 当刊名，导致 295 篇 gold 里 38 篇 FP，其中 22 篇 FP 与 36 篇「判对」
**同名同形态**（`日本物理学会講演概要集` 一篇判 A 一篇判 P），口径不可复现。

**反证写法**（照 §2，必须写）：

```json
{"page":0,"uid":"u0_1","kind":"counter",
 "quote":"第76回応用物理学会秋季学術講演会 講演予稿集 (2015 名古屋国際会議場)",
 "how":"全文 1 页 21 块扫描完毕；该行是大会名+予稿集，后接会場，无「誌名, 巻(号), 頁」形态；判 absent_in_source"}
```

- 页眉连予稿集行都没有（只有学会名/大会番号）时，引该页首块（学会名）作反证，
  `how` 里写明「全文 N 页 M 块、无刊名行」
- **真刊名照旧判 present**：`土木学会論文集`、`日本建築学会計画系論文集`、`日本機械学会論文集`、
  `Proceedings of the Japan Academy` 这类裸「論文集 / Proceedings of」不算会议录

**本规则的落地**：37 篇原判 present 的篇目按此改判（逐条见
`coordination/tasks/T-20261202-JP-JOURNAL-FP/journal_realign_plan.json`），
抽取侧同步加闸门（`metapy/doc_quality.PROCEEDINGS_JA/EN` + `journal_proceedings` flag）。
`eval16_gold.json` 因此重建：期刊 present 255 → 218、absent 23 → 60，其余 15 类计数不变。

---

## 5. 单篇产出格式

写到 `coordination/tasks/T-20261201-JP-EVAL-GOLD/annot/<区>/<doc>.json`：

```json
{
  "doc": "00005_jjsrt_46_4_46_400",
  "zone": "A",
  "document_type": "article",
  "title": "…", "title_en": null,
  "authors": ["…"], "affiliations": ["…"],
  "journal": "日本緑化工学会誌", "journal_en": "J. Jpn. Soc. Reveget. Tech.",
  "year": 2021, "volume": "46", "issue": "4", "pages_range": "400-404",
  "keywords": [], "abstract": "…", "abstract_en": null,
  "citation_spans": ["…"], "references": [{"raw": "…", "title": "…", "authors": ["…"],
     "year": 2019, "journal": "…", "volume": "12", "issue": "3", "pages": "45-52", "doi": null}],
  "funding": [], "software": [], "datasets": [],
  "presence": {"标题": "present", "作者": "present", "…": "…"},
  "evidence": {"标题": [{"page": 0, "uid": "u0_2", "kind": "quote", "quote": "…"}],
               "关键词": [{"page": 0, "uid": "u0_7", "kind": "counter",
                          "quote": "…", "how": "…"}]},
  "notes": ["…"]
}
```

`presence` 必须 16 个键齐全（缺一个验收就红）。

---

## 6. 批次与节奏

- 每批 **20 篇**（约 4 小时人工；机器辅助下 40 分钟）
- 每批收尾：`gold_build.py --batch` 合并 → 追加一条 `coordination/audit/` 事件（篇数、耗时、累计正例数）
- 单篇 `notes` 写判不了的地方，不要硬猜

---

## 7. 双标与仲裁（v2）

- 从 703 篇抽 60 篇（种子 20261202），A/B 各自独立标
- 逐字段比，16 类 × 60 篇 = 960 条

### 7.1 两个口径同时报

| 口径 | 定义 | 用途 |
|---|---|---|
| **状态一致率**（主口径） | `presence` 归一后相同即一致；两边 `present` 时另按 §4.1~4.3 归一值比一遍，值不同记为「状态一致、值有差」，**不扣状态分** | **闸门 ≥90%** |
| **严格值级一致率** | `present` 且值按 §4 归一后逐字相等才算一致 | 供人裁，不作闸门 |

- `missing` 与任何态互不算一致（`missing`=标注失败，不是"原文没有"），一律进仲裁
- 值归一规则（`dual_sample.py: norm_field` 实现）：
  - 长列表：逐条 NFKC + 去空白；取双方较短长度做**前缀比对**（一方录 4 条、一方录 10 条，前 4 条相同即算一致）
  - 截断文本：取双方较短长度做前缀比对（一方 271 字、一方 419 字，前 271 字相同即算一致）
  - 上标：按 §4.3 归一后比

### 7.2 仲裁

- 不一致逐条写 `adjudication.jsonl`：
  `{doc, field, annotator_a, annotator_b, verdict, arbiter_note}`
- `verdict` 只能是 `present` / `absent_in_source` / `unknown` / `null`；`null` = 待升级
- **能按 §4.4 判定的**（主张 absent 一方能指出反证 page+uid，或主张 present 一方能给出原文片段）：
  写 `verdict` + 采纳值，回写 gold
- **判不了的**（双方证据都不足、需要看原 PDF 图像以外的事实）：写 `escalation.jsonl` 单列，
  `adjudication.jsonl` 里 `verdict` 保持 `null`，**禁止自行改判**
- `escalation.jsonl` 字段：`{doc, field, reason, need, blocker}`
