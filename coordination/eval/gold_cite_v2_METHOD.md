# 引文 gold v2（`citation_spans`）—— 方法与口径

日期：2026-12-11 ｜ 任务：`T-20261211-GOLD-CITE-V2`

## 1. 为什么要重做

`coordination/eval/eval16_gold.json` 的 `citation_spans` 是**抽样标注**：
早期归因（`coordination/PLAN-20261207-DIRECT-ACC-V2.md` §0）已确认
「786 条被我们判为多余的上标里 93.2% 是真引文」，抽样 90 条里 66 条漏收。

后果是「引文句」这一类的两个数字都不可信：

- **严格全等 15.8%** —— 我们把真引文抽出来，反而因为 gold 没标而被判"多余"，把整篇判错；
- **召回 62.6%** —— 分母是抽样集合，漏掉的引文不在分母里，召回被高估。

## 2. 取证方法（不参考抽取结果）

1. **规则兜底扫描**（`build_candidates.py`）：5 种上标形态 → 950 个候选。
   **结论：精度不够**，混入公式号 `(12)`、小数 `t(19.32)`、型号 `Mode3`、表值等，因此**不采用**。
2. **LLM 取证**（`llm_cite_gold.py`）：
   - 输入：该篇正文全文（截 14k 字符）；
   - 要求：只列**文内引用标记**（上标编号 / 方括号 / 作者-年），每条必须给 `mark` + `quote`；
   - `quote` 必须是**原文逐字连续片段**（15–60 字，含标记本身）；
   - 程序校验：`quote` 能在全文里找到；`mark` 里的每个数字必须出现在 `quote` 里（`mark_not_in_quote` 则丢）；
   - 未通过的记录进 `rejected`（含原因），**不写入 gold**。
3. **优先序**：按「我们抽到、gold 没有的标记数」降序处理——gold 缺得最多的篇先做，单位成本收益最高。
4. **产物**：`coordination/eval/gold_cite_v2/<doc>.json`（每篇：`gold` / `accepted` / `rejected` / `model`），
   可复核、可断点续跑（已存在的篇跳过）。

## 3. 合成与口径

`build_gold_v2.py`：

- 生成 `coordination/eval/eval16_gold_cite_v2.json`：**只把 `citation_spans` 扩成并集**，其余字段原样；
- 生成 `coordination/eval/gold_cite_v2_report.json`：逐篇对比「旧 gold / 新 gold」下的
  `recall_old/new`、`extra_old/new`、`added`。

**默认口径保持不变**（`direct_accuracy.py` 仍读 `eval16_gold.json`）。
切换口径的时机：取证覆盖到足够篇数（建议 ≥150/238），并且逐篇复核抽样通过后，
再把默认 `--gold` 指向 v2 并同步更新 STATUS 里的引文指标。

## 4. 已知边界

- LLM 也可能漏（长文只截 14k 字符，文末引用可能不在窗口里）；
- 作者-年型标记（`(Tanaka 2004)`）只做字符串级校验，不做年份语义校验；
- 因此 v2 是「**gv 下界更准、仍然不是完整 ground truth**」，报告里必须写清覆盖篇数。

## 5. 复现

```powershell
# 逐批取证（跳已完成篇）
.venv\Scripts\python.exe coordination\tasks\T-20261211-GOLD-CITE-V2\llm_cite_gold.py --limit 40
# 合成 v2 + 对比报告
.venv\Scripts\python.exe coordination\tasks\T-20261211-GOLD-CITE-V2\build_gold_v2.py --write
```
