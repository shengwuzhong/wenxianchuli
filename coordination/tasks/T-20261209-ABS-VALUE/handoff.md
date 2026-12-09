# T-20261209-ABS-VALUE 交接

## 目标

摘要（`abstract`）直取质量：52/100 → 提升。归因结论：42 篇值错的 doc 中 **22 篇是「日文摘要根本没抽到，
eval 用 `abstract_en` 英文顶包」**，16 篇里 16 篇日文摘要就在首页、且多数自带标签（あらまし／著者抄録）
或与作者行同块。

## 改了什么

`metapy/abs.py`

1. **不再「首页有英文 Abstract 头就放弃日文无头摘要」**（旧 `_collect_jp_headingless` 第 366 行早退）。
   日语期刊的和文要旨在英文 Abstract 之上，改为几何上界：候选块顶边必须高于英文摘要头/Keywords 行。
2. **块内逐行跳到摘要正文**：旧逻辑见块首是作者行/机构行就整块跳过，而这类文献的摘要与作者行同块。
   新增 `_front_line()` 判定（题名/署名/机构/邮箱/上标/LaTeX 上标），要求摘要起始行上方全是 front-matter 行。
3. 无标签候选补四道质量闸（`abstract_gate`）：目次行（`……`）、公告规程（応募規程/執筆要領/入会）、
   LaTeX 公式碎片、**上方任意距离存在正文节头（はじめに/1./緒言）且下方无第二节头 → 判为正文**。

`metapy/common.py`

4. 日文摘要标签词表补 **あらまし／著者抄録（和文抄録）／梗概／和文要旨／アブストラクト**，
   `JP_ABS_HEAD` / `JP_ABS_INLINE` 同步（「【あらまし】」方括号式也认）。

`coordination/eval/direct_accuracy.py`

5. 参考文献键集 `pk.sort()`：键来自 `set`，迭代序随 `PYTHONHASHSEED` 变，同一份数据评测会 101↔100 抖动。

`golden.py`

6. 归档样本（`archive/<doc>/out`）改用临时根跑：复制 metadata + 全部顶层文件 + junction
   unified/merged/pages/raw。此前英文归档把 `00170_arfe` 移出 `out/`，golden 直接失败。

## 验证

- `coordination/eval/abs_eval.py`（gold 100 篇有值）：摘要正确 **48 → 58**，由错变对 10，**由对变错 0**。
- golden `run --ws main`：**15/15**（`00170_arfe` 因 LLM 产物缺失、旧样本 datasets 无法复现，已按归档态重冻并写明 note）。
- 回刷后 `direct_accuracy`：摘要 **52.0% → 59.0%**（52 → 59 对，分母 100），其余 15 类未变。
- 回刷后 `eval_16class`：摘要 F1 **0.593 → 0.608**（P 0.783→0.768，R 0.477→0.503），
  值级 0.569 → 0.618；macro F1 0.9087 → **0.9099**；micro 值级 1512/2147 → **1519/2152（70.6%）**。

## 回刷（§5.1）

`coordination/tasks/T-20261209-ABS-VALUE/apply_abs.py`，默认 dry-run：

- 只写 `metadata.json.abstract` 一个键；其它键出现差异（允许 `generated/abstract_en/keywords_lines/title_en`
  这类重跑必抖的键但不写回）即整篇放弃。
- 准入分两类：
  - **填空**：旧值为空/英文主导 → 写日文值（212 篇）
  - **替换**：只在旧值可举证有缺陷时做 —— R5 旧值助词起句（16）、R4 旧值过长 >700 字（15）、
    R2 旧值极短 <60 且新值 3 倍长（14）、R2 旧值像署名行 ○/（…大学…）（3）、英文→日文（1）
  - 「日文→日文」的普通改写一律不做。
- 写回用计划阶段算出的值，不二次重跑（实测同篇两次重跑会选到不同候选块，u0_4 vs u0_8）。
- 备份：`coordination/backups/T-20261209-ABS-VALUE/<doc>/metadata.json` + `MANIFEST.json`（261 篇 sha256）
  + `RESTORE.md`；审计：`coordination/audit/20261209-abs-value.jsonl`。
- 实写 **261 篇**（out 111 + zone_b 150）。

## 遗留

- 摘要仍有 35 篇值错：三类 —— ①和文要旨位于**尾页**（参考文献之后，6 篇，需支持倒序检索）；
  ②旧值可举证缺陷以外的错位（00837/10/00420 等 3 篇 gold 可修但无「旧值必错」证据，不写）；
  ③OCR 质量（02156 「担癌葉」→「ப痞葉」）。
- 旧值「已是日文」而无法判定对错的 334 篇继续观察，不重写。
