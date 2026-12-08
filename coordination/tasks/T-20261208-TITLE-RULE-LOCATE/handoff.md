# T-20261208-TITLE-RULE-LOCATE 交付说明

- 任务：标题「可规则修」子集 34 篇逐篇定位单
- 基线：`2d8e6ee`；分支 `agent/workbuddy/T-20261208-TITLE-RULE-LOCATE`
- 输入：`coordination/eval/tasks_inputs/title_rule_targets.csv`（34 行，全部来自 WB 自己的 `title_wrong_59_review.csv` 中 `fixability=规则`）
- 本卡只定位、不改代码：`metapy/front.py`、`metapy/issue.py`、`metapy/common.py` 等均在 forbidden 列表

## 0. 一句话结论

**这 34 篇没有一篇该改 `metapy/issue.py`。** 标题值错全部发生在 front-matter 取题名这一段，
落点只有五个文件：`metapy/front.py`（`_pick_title` / `jp_lead` / `front_doc`）、`metapy/common.py`（`TITLE_ZONE` / `_ADDR_LINE`）、
`metapy/front_vertical.py`（`title_candidates`）、`metapy/vertical_meta.py`（`_bad_title`）、`metapy/doc_quality.py`（`clean_title_text` / `repair_metadata`）。
`issue.py` 管的是刊名/卷/期/页，与题名取值无调用关系。

## 1. 按错因汇总（卡片口径 6 类）

| 错因 | 篇数 | 说明 |
|---|---|---|
| 栏目标题 | 6 | 主题标签行/专栏名/短栏目名被当成题名（今月のテーマ、◆企画、学会記事、新刊 Book reviews、産業機械、第26回…地方会） |
| 英文题名误取 | 10 | 日文题名本可命中，却因 `jp_lead`/`jr`/长度闸/页眉排除/跨页等原因没进入打分，最后靠 `title_en` 兜底 |
| 其它 | 10 | 竖排 running 行顶替 3、题名只在页眉 2、OCR/LaTeX 残留 2、TITLE_ZONE 越界 2、参考文献条目 1 |
| 截断残行 | 5 | 题名与講演番号/作者/所属/正文同块（超长被丢）或正文段因长度奖励胜出 |
| 副标题误取 | 2 | 编号小节「1.1 …」「4) …」被当选 |
| 会议信息 | 1 | 「（テーマ）／（報告者）」行（00793，整页是各部会案内，无正规题名） |

## 2. 按机制汇总（集成侧请按这张表排优先级）

| 机制 | 篇数 | 代码位置 | 一句话 |
|---|---|---|---|
| **M1** | **5** | `front.py:578` `jp_lead` | `jp_lead` 用「仮名/(仮名+谚文+拉丁) ≥ 0.05」判日文稿；拉丁多一点的日文论文被判非日文 → 日文题名按**韩文题**分支（要求谚文 ≥0.3）必全拒 → `title` 空 → `title_en` 兜底 |
| **M3a** | **5** | `front.py:335-340` | 长度闸 10–220 按**块内首行**判：跨行题名（首行 6–8 字）、短栏目名（4–9 字）被整块丢 |
| M3b | 3 | `front.py` 长度闸 | 题名与講演番号/作者/所属/正文同块，整块 fold > 220 被丢；缺「块内截断出题名」 |
| M8 | 3 | `vertical_meta.py:_bad_title` + `front_vertical.py:82` | `_bad_title` 把 **len>60** 的正确英文题名判坏，再用竖排候选（第 8/10 页页眉 running 行、页脚）顶替 |
| M4 | 3 | `common.py:341` `TITLE_ZONE` | 硬边界 0.06/0.52：y1=0.04–0.05 或 0.53 的真题名被排除（只差 0.01） |
| M6 | 3 | `front.py:_pick_title` | 栏目标签/主题行/小节编号与题名同为 Section-header，因更长更宽而胜出 |
| M7 | 3 | `front.py:379` running 复写 / Page-header 排除 | 题名只在 Page-header；或 Section-header 与页眉完全同文被判 running 复写 |
| M2 | 2 | `front.py:346-352` | `want_japanese` 要求仮名 ≥0.1，纯汉字题名（含「漢字+拉丁」）被拒 |
| M5 | 2 | `front.py` score 段 | `min(1.5, len/80)` 对长块有奖励 → 正文首段/摘要段压过真题名 |
| M12 | 2 | `doc_quality.py:300` | 归一化层无 de-LaTeX / 无 OCR 混淆修正 |
| M9 | 1 | `common.py:446` `_ADDR_LINE` | 行末国名分支 `(?i:Japan)\s*$` 把以 Japan 结尾的**英文题名**判成地址行 |
| M10 | 1 | `front.py:front_doc` | 只读 `page_0`；首页是英文 Extended Summary 时日文题（在 p2）取不到 |
| M11 | 1 | `doc_quality.py:806` + `abs.py:861` | 短栏目名被判坏后，用**尾页 tail_matter** 的 `title_en` 兜底 |

合计 34。

## 3. 三条最值得先做的单点改动

### 3.1 `jp_lead`（5 篇，一行判据）

`front.py:578`：`jp_lead = _japanese_ratio(_fold(首页全文)) >= 0.05`。
`_japanese_ratio` 的分母是「仮名+谚文+拉丁」，**汉字不计**，所以汉字多、英文摘要长的日文论文会被判成非日文。
被判非日文后 `_pick_title(j0, True, want_japanese=False)` 走的是**韩文题**分支（`hr >= 0.3`），日文题名 100% 落选。

实测证据（`diag.py` 复刻打分循环，把 `want_japanese` 强开）：

| doc | jp_lead | 强开 want_japanese 选出的块 | 是否 = gold |
|---|---|---|---|
| 00063 | False | u0_2 score 6.02 | 是 |
| 00600 | False | u0_2 score 6.33 | 是 |
| 01568 | False | u0_1 score 5.64 | 是 |
| 00734 | False | u0_3 score 6.87 | 是（日英题同块，取首行日文） |
| 02046 | False | u0_2 score 6.98 | 是 |

即**这 5 篇的日文题名一直都在，只是没被允许参与打分**。

### 3.2 长度闸按「首行」判（8 篇：M3a 5 + M3b 3）

`_pick_title` 里 `t = t.split("\n")[0]` 之后才判 `10 <= len(fold) <= 220`：

- 首行过短：`01096` 的题名块是 `'# 学術ランキング\n—S・F・XとOpenURL—'`，首行 fold=8 → 整块丢（合并后 23 字）；
  `01177` 首行只有「顎関節内障と」(fold=6)，第二行才是「ICP-RCP ディスクレパンシーの関連性」；
  `00844`「学会記事」4 字、`02163`「産業機械」4 字、`00165`「外国文献紹介」6 字、`00793`「12·1月部会案内」9 字。
- 整块过长：`00837`/`01675`/`02311` 的题名块把講演番号、作者、所属、本文都装进去了，fold 远超 220。

建议：**多行先合并再判长度**；对首页 Section-header 把下限放到 4；超长块按「講演番号/作者行/首个句号」截出题名，而不是整块丢弃。

### 3.3 `_ADDR_LINE` 的行末国名（1 篇，但误伤面可能更大）

`common.py:446` 的分支 `(?i:\b(?:Japan|JAPAN)\b\.?\s*$)` 让
`Transition and Distribution of Dental Hygienists and Nurses in Japan`（59 字、得分 7.53，本页最高）
被 `is_address_line` 判为地址行整块丢弃，最终题名落到 `Article History`（4.82）。
建议加约束：行内同时出现机构/地址特征（大学|Institute|Dept|〒|邮编）或词数 ≤6 才判地址行。
**这一类不限于本卡 34 篇**，全库凡以 Japan 结尾的英文题名都会中招，建议顺手扫一遍。

## 4. 建议合并处理的边界

- **M8（3 篇：00057/01207/01281）属于竖排链路**，与「版面卡」相邻：`_bad_title` 的 `len>60` 是硬伤，
  但要连带看 `front_vertical.title_candidates` 为什么给 Page-footer 打 7.45 分。建议并入版面/竖排卡，不要塞进标题卡。
- **M10（1 篇：126_3）需要跨页取题名**，属结构性改动（`front_doc` 只读 page_0），建议单独评估。
- **M12 的 01258（動く→動＜）不建议规则修**：那是 OCR 把「く」认成「＜」，只能靠混淆表，风险高于收益。
  同类的 01564（`\mathbf { Y B a }` 拆字）可以做，因为 de-LaTeX 是确定性变换。

## 5. 校验方式

`annotate.py` 写盘前三条硬断言，任一不过 `SystemExit(1)` 且不写文件：

1. `block_uid` 在该篇 unified 里存在，且页码与 `page` 一致 —— **34/34 通过**；
2. `offending` 经 `_fold` 后是**该块原文的子串**（不是我的转写）—— **34/34 通过**；
3. 行数 34、列数 13（原 11 列 + `cause` + `mech`），`doc` 与输入逐一对应。

辅助证据：
- `probe.py` → `review.txt`（765 行）：逐篇给 gold/pred 命中块 + 首页前 12 块、次页前 4 块原文；
- `diag.py` → `diag.txt`（300 行）：复刻 `_pick_title` 打分循环，逐篇输出
  `_pick_title(JA)` / `_pick_title(EN)` 选中块与分数、gold 块分数、以及**该块被跳过的第一个原因**。

## 6. 输入缺陷（第 3 次出现，建议修生成侧）

`title_rule_targets.csv` **表头 11 列、数据每行 12 列**（多出一个空字段），`csv.DictReader` 因此出现 `None` 键。
本次已按表头宽度截断后重写（仍是 11 列原字段 + 2 个新列）。前两次同类问题：
`author_affil_rule_targets.csv` 的 `pred` 列被截到 120 字；`abs_rule_miss_targets.csv` 34 行里 9 行 `doc` 列是正文片段。

## 7. 未做 / 风险

- 未改任何代码、未跑 `golden.py`/`unittest`（本卡只读 `out/`，只改输入 CSV 与任务目录）。
- 本卡 34 篇是「规则可修」子集；`title_wrong_59_review.csv` 里另有 14 篇版面类、4 篇归一、3 篇 gold 订正、4 篇 OCR 缺字，不在本卡。
- 修完预期：这 34 篇可全部对齐 gold（01258 除外，属 OCR 误字）。**是否能兑现要看整链重跑** ——
  与前一张作者卡同样的坑：front 阶段单独重跑复现不了存量值（存量含 `mineru_h1` / `tail_matter` / 竖排 / 官方回填的多路来源）。
