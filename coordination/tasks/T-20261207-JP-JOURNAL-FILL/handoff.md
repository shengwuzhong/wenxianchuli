# T-20261207-JP-JOURNAL-FILL 交接单

- 执行人：deepseek（Integrator）
- 时间：2026-12-07 10:44–11:00
- 依据：`coordination/eval/upstream-20261207/PLAN.md` 附录「刊名为空」调查

## 一、根因（已定位）

**不是 12-03 全库刷新丢的**，证据链（`01273_geosoc` 为例）：

| 时点 | 快照 | journal |
| --- | --- | --- |
| 12-03 11:13 | `JP-REFRESH/A`（刷新前） | `None` |
| 12-03 11:37 | 刷新日志 `== issue 01273 == 期刊=地質学雑誌` | **有值** |
| 12-03 13:31 | `JP-REFRESH_post/A` | **有值** |
| 12-04（OFFICIAL-FILL 前） | `T-20261204-JP-OFFICIAL-FILL/A` | **None** |
| 12-07 10:35 | 当前 | `None` |

`metapy/issue.py` 自 12-02 15:24 后**零提交**，规则没变；变的是**各字段回刷任务「读旧快照、整份写回」**——
基底里 journal 是 `None` 时就把它写回去。12-02 的备份里同一篇的 journal 在
`ABS-PRECISION/RECALL/KW-RECALL`（有值）与 `AFFIL-VALUE/CITE-SPAN/ENT-FP/VALUE-NORM`（None）之间反复横跳，
可证这是系统性字段丢失。

## 二、做了什么

`backfill_journal.py`：只重跑 `issue`（临时工作区 + junction，不碰 OCR/其他阶段），
对候选做 6 条校验后按 §5.1 只写 `journal`。

校验：长度 2–50 / 无页码-受理-ISSN 噪声 / 非通用词 / 不以介词结尾 / 不等于题名 /
**候选前 6 字必须出现在 page_0..2 的正文里**（防编造）；另剥离尾部括号与孤立卷号。

## 三、结果

| 项 | 数值 |
| --- | --- |
| 扫描（journal 为空） | 562 篇 |
| 接受并回刷 | **100 篇**（18%） |
| 拒绝：issue 无值 | 455 |
| 拒绝：花括号残片 | 6 |
| 拒绝：介词结尾 | 1 |
| 回刷后全库空刊名 | 562 → **461**（27.6% → 22.7%） |
| 金标刊名命中 | 7/19 → **10/19** |
| 断言失败 | 0（6 篇抽验均「仅 journal 变化」） |

已修：2 篇尾部残留 ` [`（`05377_jsmempt`、`2020.3_0_2020.3_181`），修正记录在
`coordination/backups/T-20261207-JP-JOURNAL-FILL/fix1/`。

## 四、合规

- dry-run 默认，`--apply` 才写；
- 逐篇断言「除 journal 外无字段差异」，违例整篇放弃（本次 0 例）；
- 备份 `coordination/backups/T-20261207-JP-JOURNAL-FILL/{A,B}/<doc>/` 各 100 篇 + `MANIFEST.json`（sha256）+ `RESTORE.md` + `AUDIT.jsonl` 100 条；
- 执行期间 `golden.py` 仍在跑（30 篇金标），与本次 100 篇仅 1 篇重叠（`01700`，已复核为正确值）。

## 五、遗留与风险

1. **回刷不是永久解**：只要还有任务「整份写回旧基底」，字段随时会被清回。根治见下。
2. 剩余 461 篇空刊名：当前 `issue` 在随机抽样里只能补 18%，其余是原文确实没有刊名行或页眉形态未覆盖。
3. `01821_jvss` 的 `issue` 输出是坏值（`Annual Meeting of`），已被 `tail-particle` 校验拦下，未写入。

## 六、建议根治（下一步）

给所有字段回刷脚本加统一护栏：**read-modify-write 当前文件 + 断言「除目标字段外无差异」**
（`backfill_journal.py`、`backfill_funding.py`、`backfill_affil.py` 已是此模式）。
建议做成 `coordination/backfill_guard.py`，其他任务 import 使用，避免再出现「今天补、明天清」。
