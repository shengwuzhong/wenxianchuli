# T-20261130-JP-CITE 交接（阶段 1 · v2 逐篇判读，2026-12-01）

- 分支：`agent/workbuddy/T-20261201-JP-CITE`；基点 `bb8b2a7`（`agent/workbuddy/T-20261130-JP-FIX` 的头部）
- 状态：**review（只交阶段 1 定性归因，未改一行抽取代码）**
- 关系：本文件 **v2 覆盖 v1**。v1（11-30，`diag_cite.py` 脚本正则扫描）的内容保留在 git 历史与本目录
  `diag_cite.py` / `sample60.md` 里，两版差异见 `attribution.md` §八。

## 一、一句话结论

60 篇逐篇读原文判读：**`numeric_footnote` 31（51.7%）、`rule_gap` 13（21.7%）、`no_citation` 9（15.0%）、
`paren_year` 7（11.7%）**。最要紧的不是这四个数，而是发现 **24/60（40%）篇的 `body` 本身就是 0 字，
且这 24 篇全部落在「`references` 非空」的 52 篇里**——文献表抽出来了、正文没抽出来，
这是比"正则不认某种形态"更前置的失败点。

## 二、基数核实（与你给的快照有差异，先说清）

| 项 | 你给的口径 | 本次实测 |
|---|---|---|
| 分母 | 1990 | **2270**（A 1221 + B 1049） |
| 引文句+脚注同空 | 944（47.4%） | **999（44.0%）** |
| citation_spans 非空 | 48.7% | 52.2% |
| footnote_refs 非空 | 8.9% | 8.5% |
| 同空且 references 非空 | — | **219 篇**（抽样主池） |

分母涨了 280（库在增长，另有 `T-20261201-FUNDING-BACKFILL` 在写 `out/`），两数不能直接比。

## 三、四类分布（`attribution.csv` 60 行可逐条核）

| category | 篇数 | 占比 | 说明 |
|---|---|---|---|
| `numeric_footnote` | **31** | **51.7%** | 正文有上标/方括号编号指向文末，本应抽到 `footnote_refs` 却没抽到 |
| `rule_gap` | **13** | **21.7%** | 有引证，但形态不在现有三条规则内 |
| `no_citation` | 9 | 15.0% | 正文确无引证标记 |
| `paren_year` | 7 | 11.7% | 作者+括号年份，本应抽到 `citation_spans` 却没抽到 |

抽样偏向：52/60 是 `references` 非空的篇（按"优先 references 非空"要求），
**四类占比不可直接外推到 999 篇**——全库 `no_citation` 应显著高于 15%。

## 四、关键发现：40% 是正文为空，不是规则问题

| `body` 长度 | 篇数 | 占比 |
|---|---|---|
| **0 字** | **24** | **40.0%** |
| >200 字 | 36 | 60.0% |

- `paren_year` 7 篇里 **6 篇 body=0**——`NARR` 能匹配 `内丸他(2013)`，是输入空导致抽不到。
- 这 24 篇**全部**在「`references` 非空」的 52 篇里（24/52 = 46%）：**文献表与正文是两条独立链**，
  前者成功不代表后者成功。v1 的 D 类只有 5 篇，未暴露这条。
- 口径说明：`metadata.json` 里**没有 `body_excerpt` 字段**（那是 gold 的标注字段，60 篇全空），
  正文长度只能看 `body`。

## 五、交付物

| 文件 | 内容 |
|---|---|
| `attribution.csv` | 60 行，`doc|zone|category|evidence|notes`；evidence 形如 `p1:u0_3「原文」`；24 行在 notes 里标了 `metadata.body=0 字` |
| `attribution.md` | 占比、每类 4 个原文例、**占比最高两类的可落地规则提案**（含具体正则）、边界声明、与 v1 的对比 |
| `sample.csv` | 60 篇抽样清单（zone/doc/document_type/references_nonempty/n_blocks） |
| `cite_blind/` | 60 篇纯文本视图（含 `[p页 uid]` 标号，可复核 evidence） |
| `cite_split/g1..g6.json` + `r1..r6.json` | 6 组任务单与判读结果（逐条带 evidence） |

## 六、占比最高两类的规则提案（摘要，完整正则见 `attribution.md` §五）

**提案 A — `numeric_footnote`（51.7%）：加"上标形态前置归一"，不动提取正则。**
现有 `SUP_LOOSE` 只认 `^{N}` / `$^{N}$`，实测漏 6 类变体：`<sup>1)</sup>`、`^{(1)}`、`$ ^{1,2} $`、
`^ { 3 ) }`、Unicode `¹`/`⁶）`/`⁽²⁾`、以及被公式吞掉的 `\mathrm{…^{1)}}`。
做法是在进 `SUP_LOOSE` 之前加 `norm_sup_text()` 把这六类统一归一成 `^{n}`，再用一条 `SUP_RANGE`
接住区间/连写。判据：编号 1~3 位 + 文末有 ≥3 条连续编号条目 + 排除 `km^{2}`/`10^{5}` 这类单位/幂次上标。

**提案 B — `rule_gap`（21.7%）：新增 `BARE_NUM` + 强制文末计数器。**
日文理工科大量用行内裸编号 `1)` `2)`，以及 `1, 2)`、`2～6）`、`[注22]`、`文献3)`、`文献(1)`。
正则用「前接汉字/假名/句读/右括号 + 1~2 位数字 + 后接 `)`/`）`」收窄；
**三条硬判据必须同时成立**：① 编号 1~2 位（排除年份）；② 前接字符非行首（排除 `1) 目的` 这类列举）；
③ **文末存在以 `1)` 起头、连续编号 ≥3 条的条目块**（这是压假阳性的关键，`手順 1) 2)` 没有文末编号块）。

另附一条口径建议：文末有 ≥5 条编号文献表但正文零标记的篇（`00149`/`01808`/`00543`），
建议标新状态 `citation_lost_in_ocr` 而不是 `absent_in_source`。

## 七、边界声明（本阶段不改代码）

1. `metapy/cspan.py`、`metapy/refs.py`、`test_pipeline.py`、`golden/` — **一行未改**，
   两个提案全部停留在文档里，未落任何代码。
2. **未写 `out/`**、未跑 `pipeline.py` / `webapp.py`、未调用 LLM。
   判读只读 `out/<doc>/unified/page_*.json` 的 `main_text` 与 `metadata.json` 的现有值。
3. `category` 为互斥单选（取正文出现次数最多的主导形态），混合形态写进 `notes`；合计 60 已校验。
4. 提案的"预期覆盖"是基于 60 篇样本的估计，**未在 999 篇上回测精确率**，落地前必须回测。

## 八、过程记录（一处自查）

首次生成 `cite_blind/` 时误用 `block["text"]` 取值（真实字段是 `main_text`），导致 60 个视图全是空壳。
6 名判读员发现后改从 `unified/` 原始块读文，判读结论有效；随后已修正生成脚本并**重建视图**，
现 60 篇全部非空（块数 min/median/max = 6/28/241），可据此复核任意一条 evidence。

## 九、遗留与下一步建议顺序

1. **先修「`references` 有、`body` 为空」**（24/52=46%）——纯收益，且是引证抽取的前置条件。
2. 再落提案 A（上标归一）：改动最小、覆盖最大类。
3. 再落提案 B（裸编号 + 文末计数器）：需跨页验证，落地前先在 999 篇回测精确率。
4. `paren_year` 的 6/7 是正文空导致，修完第 1 条后大概率自然消失，暂不动 `NARR`。
5. 全库推广前，需把抽样偏向（52/60 为 references 非空）补平，否则 `no_citation` 占比被低估。

## 十、复现

```bash
PY="C:/Users/zj/AppData/Local/Programs/Python/Python311/python.exe"
# 抽样与视图见 attribution.md §二；判读结果在 cite_split/r1..r6.json
"$PY" -c "import csv,io;rows=list(csv.DictReader(io.open('coordination/tasks/T-20261130-JP-CITE/attribution.csv',encoding='utf-8')));print(len(rows))"
```
只读，无副作用。
