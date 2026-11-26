# T-20261126-META-LANG — 抽取层主项/补充分离

## 为什么做

用户 2026-11-26 定的两条口径：

1. **日文文献的主项必须是日文原文**，英文只能作为补充项，不能占主项位置。
2. **原文确实没有的字段要显式写「原文献无」**，并从准确率分母里剔除；
   「原文有但没抽到」才算失败。

展示层（`8351534`）已经做到「主项/补充」分层，但抽取层还在把英文写进主字段，
所以只要重跑或看存量产物，英文照样占着「日文摘要 · 要旨」的位置。

## 改了什么（4 处，248 行）

| 文件 | 改动 |
|---|---|
| `metapy/doc_quality.py` | 删掉英文摘要→`abstract` 的顶替；存量 `fallback=True` 的主项清空；存量 auto 关键词收回；`title_en` 是作者行时丢弃并记 `title_en_author_line` |
| `metapy/ja_keywords.py` | `ensure_keywords` 只写 `keywords_auto` + `keywords_source`，`keywords` 留空 |
| `metapy/front.py` | `_pick_title` 英文分支逐行选（块内前 3 行），拒作者行/地址/公式/参考文献行；选中第 2 行时返回单行版本并清空 `readings` |
| `metapy/abs.py` | `_is_en_abstract_start` 排除地址/通讯/作者行；收集阶段同样跳过地址/联系行；三处尾页 `title_en` 候选加守卫 |
| `metapy/common.py` | 新增 `looks_like_author_line` / `is_address_line` / `is_formula_line` / `is_reference_line` / `is_contact_line` |
| `qc.py` | `presence_of` 把 `title_en_fallback` 记为未抽到（英文兜底不算原文题名） |
| `viewer.py` | 题名兜底打「英文兜底·非原文语种」标；推定词行改读 `keywords_auto` |

## 判定为什么这么设计

作者行判据**不看单个上标**：正题名里也常带 LaTeX 上标，
`…analyzer “HM-JACKarc $ ^{®} $”`、`Li_{2}Pd_{3}B` 这类会被误杀（实测 4 篇）。
改用「姓名证据 + 上标/逗号列表结构」四条：

1. 「名 + 全大写姓」≥2 且覆盖行内字符 ≥45%
2. 姓前式 `HASEGAWA, M.` ≥2 处
3. 带上标时，「名 姓」≥3 且逗号 ≥2 且覆盖率（剥上标后）≥50%；或 ≥2 且 ≥62%
4. 逗号分隔的纯全大写单姓 2–6 个

全库命中 22(A) + 14(B) 篇，人工抽检无正题名误伤。

## 隔离区验证（11 篇，只跑 m3/refs/frefs/front/abs/issue/cspan/normalize）

| 文档 | 变化 |
|---|---|
| `00256_taesj` | title_en 作者行 → `Experimental Study of Sodium/Carbon Dioxide Reaction`；abstract 英文+地址 → 空(原文献无)；abstract_en 去掉两行地址；keywords auto → 空 |
| `00198_jhej` | title_en 作者行 → `Radical Scavenging Activity of Black Rice and Processed Black Rice` |
| `00405_jssfenfs` | abstract_en 首行从机构地址/`[Received…]` → `Ankle sprain are frequently encountered…` |
| `00621_ijat` | abstract_en 去掉地址与 Corresponding author 行；journal 由空补上 `Int. J. of Automation Technology` |
| `00890_japannctam` | abstract_en 去掉 `FAX: …` 行 |
| `01005_sss` | 作者从 6「M. Tanikawara/K. Ohba/Y. Kubo/Electronic/Engineering/Kusatsu City」→ 4（少两个机构词冒充） |

00256 重建后的清单：`✓标题 ○关键词 ○摘要 ✓正文 …`，摘要行写
「原文献无 · 原文仅提供英文摘要」，英文摘要在「摘要补充」组折叠，关键词补充里
推定词带「推定词·非原文」标。

## 旧产物的展示兜底（f7a80ab）

存量 metadata 还是旧值时，页面不能把作者行当"英文标题"摆着：查看器用同一份判据
（延迟导入 `metapy.common.looks_like_author_line`）识别，打「疑似作者行·待重抽」标。
00256 实测已生效。

## 测试

```
test_pipeline        109 OK (skip 30)
test_viewer_entity    25 OK
test_meta_language    11 OK   (新增)
test_doc_types         8 OK
test_field_audit       7 OK
test_ner_paths         5 OK
test_workbench_state  11 OK
test_stages_optional   2 OK
```

## 未做 / 风险

- **没有全库重跑**。存量 874+748 篇的 `metadata.json` 仍是旧值；要让新口径落到
  数据上，必须跑一次元数据链（`normalize` 就能清掉英文顶替与 auto 关键词，
  `front`/`abs` 才能修正 title_en 与摘要起点）。
- 重跑 `front` 会覆盖已有作者。实测中若 `raw/mineru_api/full.md` 缺失，
  `doc_quality.raw_author_names` 兜不回来（基线代码同样如此），全库重跑前要先确认
  `raw/` 完整。
- `affiliations` 里 `$ ^{3} $` 与 `(Received …)` 尾巴仍未清洗（属另一条已知缺陷）。
- 关键词英文行里的 OCR 垃圾（`supercritical c \pmb { O } _ { 2 }gas turbine`）未处理。
