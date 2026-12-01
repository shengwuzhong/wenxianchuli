# 16 类实体标注规范（T-20261201-JP-EVAL-GOLD）

> 本文件是标注员唯一依据。与工单 `coordination/tasks/T-20261201-JP-EVAL-GOLD` 冲突时，以本文件为准（本文件是工单 §3 的落地细化）。
> 版本：v1（2026-12-01）。冻结后改动须走 `eval16_gold_v2.json`。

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
| 4 | 期刊 | 和文刊名进 `journal`，英文进 `journal_en` | 页眉第一行常是完整刊名+卷期页（`日緑工誌, J. Jpn. Soc. Reveget. Tech., 46(4), 400-404, (2021)`），这是最可靠来源；`Proceedings of the Annual Meeting of …` 是**正式刊名**，不是会议名 |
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

## 4. 值级规范

- **原文原样**写进值字段（保留全角/半角、空格、元号、`Suppl.`）
- 同时写 `normalized`：NFKC + 去首尾空白 + 折叠连续空格（由脚本自动生成，不需手写）
- 数字字段（`year`/`volume`/`issue`）能用数字就用数字，不能就字符串原样（`"Suppl.1"`）
- 空值统一 `null`，不要空字符串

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

## 7. 双标与仲裁

- 从 703 篇里抽 60 篇（种子 20261202），A/B 两人各自独立标
- 逐字段比 `presence` 与值；一致率 = 一致条目 / 总条目（16 类 × 60 篇 = 960 条）
- **≥90% 才继续**；不足先修本规范（改 `ANNOTATION.md` 并记版本），不要硬标
- 不一致写 `adjudication.jsonl`：`{doc, field, a, b, verdict, reason}`
