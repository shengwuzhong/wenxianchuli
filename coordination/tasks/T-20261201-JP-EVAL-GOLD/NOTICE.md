# NOTICE — T-20261201-JP-EVAL-GOLD 收口派工（2026-12-01 14:15）

- 发文：Integrator（DeepSeek）｜执行：WorkBuddy
- 对应任务：`coordination/tasks/T-20261201-JP-EVAL-GOLD.json`
- 派工时的分支/基点：`agent/workbuddy/T-20261130-JP-FIX` @ `bb8b2a7`（已是 main 祖先，就地追加提交，不切分支、不 rebase）
- 作用：把"收尾—评审—再派发"的顺序写死，避免执行方自行开新任务

---

【任务】收尾 T-20261201-JP-EVAL-GOLD，按验收冻结 gold 并提交；不要开新任务。

一、当前状态（Integrator 已核对，别重复劳动）
- 抽样 703 篇（种子 20261201），dual_sheet.csv 60 篇 + 表头
- 单标 annot/ 已 295 篇；双标 annot_dual/ 27/60
- 13:01 那版 eval16_gold_counts.json 显示 16 类正例全部 ≥60，short_of_60 全 0
- 未提交产物：coordination/eval/eval16_gold.json(4.5MB)、eval16_gold_counts.json、
  任务目录（含 blind/ 46.6MB）、coordination/audit/20261201-workbuddy.jsonl

二、收口判据（按验收，不要求 703 全标）
1) 冻结时点：先把手上正在写的那一批标注做完，然后停止新增单标；
2) 重回 gold_build.py 生成最新 gold 与 counts，确认 16 类 short_of_60 仍全为 0；
   记录 gold 的 sha256、条数、冻结时间；
3) 双标：60 篇全部完成。一致率判据——
   - present 的值按 NFKC + 去空白后逐字相等算一致；
   - 两边都 absent_in_source 算一致；
   - missing 与 absent_in_source 互不算一致（口径不同，进仲裁）；
   一致率 <90% 不许自行改判，把差异逐条写入 adjudication.jsonl：
   {doc, field, annotator_a, annotator_b, verdict, arbiter_note}
4) verify_gold.py 必须通过；未标篇写成 untagged.txt（703 - 已标），
   handoff 里写明"留作后续增量，本轮不标"。

三、提交范围（严格按此，别多提交）
- 提交：coordination/eval/eval16_gold.json、eval16_gold_counts.json、
  coordination/audit/20261201-workbuddy.jsonl、
  coordination/tasks/T-20261201-JP-EVAL-GOLD/ 下的：脚本(*.py)、*.csv、*.json、
  ANNOTATION.md、adjudication.jsonl、untagged.txt、handoff.md
- 不提交：blind/（46.6MB，已加 .gitignore）
- 分支：留在当前分支 agent/workbuddy/T-20261130-JP-FIX 追加提交，
  **不要切分支、不要 rebase**（工作树有未跟踪产物）；由 Integrator 合入 main
- 一个 commit 一件事，message 带：Task / Tool / Base / Tests

四、纪律
- 不写 out/、不动 metapy/、不碰 main；本任务只动上面列的文件
- 主库现在有 backfill_funding.py（T-20261201-FUNDING-BACKFILL）在写 out/，
  不要跑任何会写 out/ 的命令（golden.py run 也算）
- 完成后：task 置 review、handoff_to deepseek；handoff.md 必须含：
  进度（已标/未标）、验收逐条自检、counts + gold sha256 + 冻结时间、
  双标一致率与仲裁条数、遗留

五、完成后停手
置 review 后不要开新任务，等我的评审结论和下一轮派工。
回复我三件事：commit SHA；验收逐条自检结果；双标一致率。

---

## 评审方（Integrator）接续动作

1. 评审范围：`coordination/eval/eval16_gold.*` + 任务目录 + audit；确认未触碰 `out/`、`metapy/`；
2. 数据面：重算 gold sha256/counts、抽查 evidence.quote 可在 unified 文本逐字定位、核对 absent_in_source 与 missing 是否分开记；
3. 双标：复核 60 篇一致率算法与 adjudication 覆盖；
4. 冻结完整性：`untagged.txt` 与 gold 并集是否等于 703、有无重复/漏篇；
5. 结论写入 `coordination/reviews/T-20261201-JP-EVAL-GOLD.json`，通过后再派发下一轮（JP-CITE 定性收口等）。

## 附：本派工前的两处 Integrator 侧改动

- `T-20261201-JP-EVAL-GOLD.allowed_files` 补 `coordination/audit/`（审计台账入库需要，§5.1）；
- `.gitignore` 增 `coordination/tasks/T-20261201-JP-EVAL-GOLD/blind/`（46.6MB 页图可重建，不入库）。
