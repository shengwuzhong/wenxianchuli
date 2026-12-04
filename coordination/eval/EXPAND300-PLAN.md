# 扩标计划：新增 300 篇盲标（12-04 新批）

- 出单：Integrator（DeepSeek）｜2026-12-04
- 目的：gold 从 **295 篇** 扩到 **595 篇**，补上最大盲区（12-04 新批当前只有 3 篇有标注 = 0.3%）
- 与回填的关系：**可并行**。盲标只读 `unified/` 文本，回填只写 `metadata.json`，两条路径不相交。

## 一、抽样（已完成，可直接用）

| 项 | 值 |
|---|---|
| 人群 | `corpus_direct_audit.csv`（11:00 只读快照）中 id 在 **03309..05411** 的 article 文档 = **1,250 篇** |
| 样本 | **300 篇**，种子 `20261204` |
| 分层 | 刊代码 top15 / other × （volume, keywords, funding 三个位）= **15 层** |
| 产物 | `coordination/eval/expand300/sample.csv`（300 行）、`manifest.json`、`blind/<doc>.json`（300 个） |
| 抽样后稀有类覆盖 | volume 147 篇、keywords 142 篇、funding 48 篇（funding 偏少，标注后可再定向补） |

复跑：`python coordination/eval/expand300.py`（幂等，同种子同结果）

## 二、标注流程（沿用 ANNOTATION.md v2）

1. **只读** `coordination/eval/expand300/blind/<doc>.json`（页文本）与 `pages/page_N.jpg`（页图）
2. **禁止**读 `metadata.json`、`metadata_audit.json`、`out_llm_trial/`（有预测值，会锚定）
3. 16 类逐类判四态：`present` / `absent_in_source` / `missing` / `unknown`
4. 每条证据写 `{page, uid, quote}`；`absent_in_source` 必须写反证（查了哪、依据什么结构）
5. 双标：从 300 篇里抽 **60 篇**（种子 `20261205`）做第二遍，一致率 ≥90% 才继续；不一致进 `adjudication.jsonl`

## 三、工作量与产出

| 项 | 量 | 耗时（机器辅助 2 分钟/篇） |
|---|---|---|
| 单标 300 篇 | 300 | **10 小时** |
| 双标 60 篇 | 60 | 2 小时 |
| 仲裁（按 25% 分歧率估） | ~240 条 | 5 小时 |
| **合计** | — | **约 2 人天** |

产出：
- `coordination/eval/eval16_gold_v2.json` = 旧 295 篇（**原样不动，sha 不变**）+ 新 300 篇
- 新 300 篇的 counts（每类正例数、absent、unknown）
- gold v2 的 sha256 冻结记录

**不要覆盖 `eval16_gold.json`**（已冻结，sha256 有档）；用 v2 分文件，评测脚本加 `--gold` 参数即可。

## 四、验收

1. 300 篇全部有 `presence`，16 类无空值
2. 新样本内每类正例 ≥60（funding/datasets 若不足，报区间并说明）
3. 双标一致率 ≥90%
4. 每条 `present` 都有 `page+uid` 证据，且通过 anchor 校验（逐字命中）
5. 旧 295 篇零改动（sha256 比对）

## 五、记账修复（已完成）

`coordination/eval/gold_exclusions.json`：登记旧 gold 里 **12 篇缺 metadata** 的文档及原因，
评测分母从此显式 = `annotated - excluded`，不再静默丢样本。

## 六、后续顺序

1. 完成 300 篇标注 → 出 v2 counts
2. 回填上线（WB `T-20261204-JP-OFFICIAL-FILL`）并给出 apply 清单
3. 用**同一份 gold v2** 跑「回填前 vs 回填后」，量化作者/机构/页码各自收益
4. 再补 300 篇（稀有类 + 长尾刊 + 疑难形态），把整体 CI 收到 ±3pp
