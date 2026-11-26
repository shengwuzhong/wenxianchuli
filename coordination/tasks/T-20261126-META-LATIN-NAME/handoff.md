# 拉丁长姓名拆名修复交接（T-20261126-META-LATIN-NAME）

提交：`9e383ef`（分支 `agent/workbuddy/T-20261126-UPSTREAM-PORT`，前序 `2a302d3`）
起因：`T-20261126-META-3DEFECT` 遗留第 1 条——`00170_arfe` 的作者被拆成 `Apichaya` / `Lilavanichakul` 两人。

---

## 缺陷 1 · 20 字上限把长拉丁姓名整串判否 → 退回双空格切分

**样本**：`00170_arfe_56_3_56_124`（The Economic Impact of Arabica Coffee Farmers' …）

**原文**（`raw/mineru_api/full.md`）：

```
# The Economic Impact of Arabica Coffee Farmers’ Participation in …
Apichaya Lilavanichakul<sup>1)</sup>\*
```

**链路**：`<sup>1)</sup>` 先被换成全角逗号 → 行尾残留 `，`；`is_person_name` 里 `len(s) > 20` 对 23 字的整串直接判否 → 落到 `re.split("[,，;；]|\band\b|\s{2,}")` → 拆成两段后各自都是合格人名 → 入库两位作者。

**修法**（`metapy/doc_quality.py`）：

1. `is_person_name`：`len(s) > 20` 改为对「名+姓」**两段式**拉丁形态放宽到 40：
   `_LATIN_NAME = ^[A-Z][A-Za-z\-']{1,15}\s+[A-Z][A-Za-z\-']{1,20}$`，另加 `_EN_META`
   挡 `Received/Accepted/Published/…` 这类同样满足形态的编辑部日期行。
2. `raw_author_names`：整行判名前 `strip(" .,，、;；:：")`，避免全角逗号把整行判否后
   又退回切分路径。

**为什么限死两段**：全库 873 篇做过前后对比（见下）。三/四段一旦放宽，
`Japan Meteorological Agency`、`Junichi KUROKAWA Jun MATSUI`（两个人）、
`Kyoto Japan Shoji IMATANI`（地址+人名）都会粘成一条，得不偿失。
两段式放宽后剩下的两段机构名（`Materials Engineering` / `Intelligent Metrology`）
由 `_EN_AFFIL` 补全词形挡住——旧词表只有 `Sci`/`Eng` 缩写，`\b` 匹配不到 `Sciences`/`Engineering` 全词。

**结果**：`authors = ['Apichaya Lilavanichakul']` ✅（golden 已重冻）

---

## 缺陷 2 · 首页正文自带的「目 次」小节被当成目录页

样本 `00074_jslis_71_1_71_18`（図書館が媒介しようとしている本と書店が媒介しうる本の…）：
首页是 `論文 / 題名 / 著者 / 要旨(约 450 字) / 目 次 / 1 はじめに`，
`detect_document_type` 在 `first[:1200]` 里命中 `^\s*目\s*次\s*$` 就返回 `toc`，
把一篇正常论文判成目录页、`is_single_article` 也跟着变 `false`。

**修法**：命中后看标记**之前**最长一行——正文有要旨段（400 字），目录页只有刊头/期号短行。
以 250 字为界（全库 16 篇真目录页实测最长 189 字，次长 124）。

**结果**：`document_type = article`、`is_single_article = true` ✅（新增为 golden 第 15 篇）

---

## 缺陷 3 · 机构上标前缀的 LaTeX 读数残留

`01241_trol_7_3_7_132` 的 `affiliations` 变成 `$ ^{2} $Evonik RohMax USA, Inc.`。
`front.py` 收录脚注机构时只去 `^{2}` 形态，补上 `$ ^{2} $` 包装。

**结果**：`Evonik RohMax USA, Inc.` / `Powertrib Ltd.` ✅

---

## 库内回刷（47 篇）

判据：现有 `metadata.json` 的作者里含**旧**回退名（说明回退确实入过库）。
逐篇备份 `coordination/backups/T-20261126-META-LATIN-NAME/`（含 `manifest.json` 的 sha256、
`after_report.json` 的逐字段前后值、`*.metadata.postrefresh.json` 的二次修前版本）。

| 指标 | 回刷前 | 回刷后 |
|---|---|---|
| QC 红单（47 篇内） | 41 | **39** |
| 作者条目（63 篇有差异的文档内合计） | 399 | 322 |

- 改善 12 篇，主要是 `journal` 由 `journal_en_fallback` 补上（`00025`/`00486` 直接转绿）。
- 恶化 1 篇：`50_supplement2` 关键词 4→5 项缺——旧值是英文虚词的片假名转写
  （メソッド/オブ/アンド/ディス/フォー），现行代码判垃圾清空，属**真阴性**，红单如实保留。
- 全库作者回退对比（只算回退路径，不改库）：63 篇有变化，**无一条真人名丢失**，
  减项全是机构碎片（`Sciences`/`Engineering`/`Hospital`/`NOF CORPORATION`）。

## 遗留

1. **文档类型漂移未处理**：现行代码下另有 4 篇会由 `article` 判成 `toc`
   （`00846_jscswabun` / `01233_worksrev` / `05_`,`06_漢文學會々報_1935`），
   本次没有回刷它们，也没改判定——需要单独看是不是真目录页。
2. `01241_trol` 的 `affiliations` 第 4 条是整段要旨（旧版就有，非本次引入），
   脚注区把 Abstract 段当机构行收进来了。
3. 回刷只写了 `metadata.json` / `metadata_normalized.json` / `metadata_audit.json`
   的 quality 段，未跑 `viewer`/`index`——HTML 呈现与 CSV 导出下次重跑前是旧的。
