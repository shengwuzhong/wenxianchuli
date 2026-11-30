# T-20261126-RERUN-META · handoff

## 一句话

全库 1694 篇元数据用新代码重跑完毕（失败 0），并把 1701 篇查看器页面重建。
`body` 从"1622 篇里 1456 篇根本没有"变成几乎全有；关键词推定词、英文顶替摘要、
title_en 作者行、机构 LaTeX/假机构一并落地。

## 做了什么

| 步骤 | 范围 | 结果 |
|---|---|---|
| 全库 metadata 备份 | A 877 + B 750 | 4870 文件 / 128 MB → `coordination/backups/T-20261126-RERUN-META/` |
| 元数据链重跑 | A 945 + B 747 | ok 1692 / fail 0（A 区含 1 篇缺 raw 跳过） |
| 查看器重建 | A 956 + B 748 | ok 1704 / fail 0 |
| golden 闸门 | 15 篇 | ✓15 ≠0 ✗0（重跑与样本一致，说明链路幂等） |
| 单测 | 15 模块 | 212 OK / 30 skipped / 0 failed |

链：`m3,refs,frefs,front,abs,issue,cspan,entity,vertical,normalize`（与 golden 同一条，
`golden._meta_ids()` 取）。

## 重跑前后（1624 篇可对比）

| 指标 | 篇数 |
|---|---|
| body 从无到有 | **1456** |
| 旧 keywords 是 Sudachi 推定词 | 1100 |
| 其中主项已清空（推定词收回） | 1064 |
| 摘要主项清空（英文顶替） | 310 |
| title_en 作者行被修正 | 36 |
| 机构串 LaTeX/历程尾巴清洗完成 | 205 |
| 假机构（摘要/引文冒充机构）剔除 | 230 |

等级（qc 三档，含四态口径）：**pass 139 / bad 1458 / nonregular 104 / 合计 1701**。

绿标从重跑前的 80 涨到 139。没涨更多不是"退步"，是**判定变诚实**：关键词 1138 篇、
摘要 172 篇现在标 `原文献无`（不计分母），而期刊 844 / 卷 942 / 期 1098 / 机构 644
是真抽取缺口，以前混在"非空即过"里看不见。

## 过程中修掉的 4 个真 bug

1. **`entity._extract_funding` group 越界**：`_FUNDING_NO` 没有捕获组却取 `group(1)`
   → `IndexError: no such group`，00009 首篇即炸。改成"有组取组、组未匹配回落 group(0)"。
2. **英文文献的题名/关键词被判"未抽到"**：`title_en_fallback` 一律记 missing，
   但原文就是英文的文献，英文题名就是原文题名。加语种分支后 title missing 413→101、
   keywords missing 328→102。
3. **`cross_page.role="tail"` 被当碎片丢掉**（见 T-20261126-BODY-GOLDEN）：2025_1 丢
   21 段/9607 字正文。
4. **机构串脏值**（见 T-20261126-AFFIL-CLEAN）：334 篇。

## 一次失败与回滚（必须记录）

第一次用 `stages.run_batch`（multiprocessing spawn，6 workers）跑 A 区，
**47 ok / 826 fail**，全部 `子进程异常退出(exitcode=1)`；抽查 40 篇发现
`authors 3 项 → 0 项`（front 重跑覆盖作者、缺 raw 兜底失效）。

处置：
1. 立即从备份全量回滚 4870 个文件（77s），抽检 200 篇与备份逐字节一致；
2. 改单进程顺序执行（`rerun_meta2.py`），每篇 try/except + 失败即用备份恢复该篇；
3. 重跑，A 945 + B 747 全成功。

结论：**Windows 下不要用 spawn 批量重跑元数据链**，单进程 0.6s/篇比 spawn 更快也更稳。

## 产物与回滚

- manifest：`coordination/tasks/T-20261126-RERUN-META/manifest_{A,B}.jsonl`
  （每篇一行 doc/ok/err/sec），`rerender_{A,B}.jsonl` 同理；`manifest_A_v1_runbatch_FAILED.jsonl`
  保留了第一次失败的全量记录。
- 回滚整库：把 `coordination/backups/T-20261126-RERUN-META/{A,B}/<doc>/metadata*.json`
  盖回 `out/` 或 `zones/zone_b/out/`。
- 单篇回滚：`rerun_meta2.py` 的 `restore()` 同款逻辑。

## 遗留

1. **机构错配未修**（00256 实证：3 位作者中 2 位本属 JAEA 大洗/敦贺，被统一挂到
   第 3 作者的东京工业大学）。这是"机构-作者上标关联"的抽取问题，与本次清洗无关。
2. **期刊/卷/期 命中率仍是 50%/44%/35%**，是抽取缺口，需另做（ISSUE-VOLUME 方案 A）。
3. **A 区仍有 19 篇新文档**（21xxx 系列等）在两次统计之间出现，已随第二轮 `--resume`
   补齐；若后续还有新文档进来，用 `--resume` 再跑一次即可。
4. `viewer_compare.html` 是生成物、不入库；要恢复旧页面只能重跑（7+6 分钟）。

## 审计信息

- 模型：**未调用任何模型**（`mode=rules_only`，纯规则链）。
  生产对应模型 `zjlab-maas / DeepSeek-V4.1-Flash`（仅记录）。
- 工具：WorkBuddy（agent）；Python 3.11.9
  （`C:\Users\zj\AppData\Local\Programs\Python\Python311\python.exe`）
- 分支：`agent/workbuddy/T-20261126-BODY-GOLDEN`，HEAD `0aadf0f`
- 未改 `pipeline.py` / `ner_lite.py` / `AGENTS.md` / coordination 脚本；
  `out/` 只被重跑的 metadata 与重建的 html 覆盖（有备份）。
