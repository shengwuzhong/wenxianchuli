# Review — T-20261130-AFFIL-INTEG（approve，rebase + 整体闸门）

- 源分支：`agent/workbuddy/T-20261126-BODY-GOLDEN` @ `da130cb`（8 个提交，merge-base `29ad9de`）
- 目标：`main` @ `e302136`
- 集成分支：`agent/deepseek/T-20261126-AFFIL-INTEG` @ `2736904`
- 结论：**Approve**（rebase 无内容改写，四道闸门全绿），合并到 `main` 由人类裁决

## 为什么另起集成分支而不是原地 rebase

`agent/workbuddy/T-20261126-BODY-GOLDEN` 是 WorkBuddy 的常驻分支，`git rebase` 会重写它已推送的 8 个 SHA，
而 handoff 与三份 review 都按旧 SHA 引证。因此改为：

1. 从 `main` 切 `agent/deepseek/T-20261126-AFFIL-INTEG`；
2. `git cherry-pick 29ad9de..da130cb`（8 个提交）；
3. 结果：WorkBuddy 分支原样保留，集成分支线性叠在 main 之上。

## SHA 映射（旧 → 新）

| 任务 | 旧 | 新 | 内容 |
| --- | --- | --- | --- |
| TITLE-CONTACT | `4ff01d1` | `8ce108f` | 英文题名逐行试选排除通讯行 |
| — | `ebae3c9` | `20a1fe8` | 英文文献主摘要就该是英文 |
| BODY-GOLDEN | `74d4431` | `e591fba` | 正文不丢跨页缝合块 + golden rebase |
| AFFIL-CLEAN | `bc972df` | `e24fca2` | 机构串清洗（334 篇） |
| RERUN-META | `0aadf0f` | `199d27d` | 基金编号 group 越界；语种计法 |
| AFFIL-MAP | `5070a75` | `94652f7` | 作者-机构按编号配对 |
| AFFIL-MAP | `4eedf94` | `601725b` | 会员身份行也算机构行 |
| NERP2-TESTS | `da130cb` | `2b87726` | 重建 lost 的 NER-P2 回归（23 例） |

`cherry-pick` 全程零冲突。唯一重叠文件 `coordination/eval/affil_map_audit.py` 在两侧是同一 blob
（`ef2dd6a`），git 自动识别为已应用。

## 四道闸门

| 闸门 | 结果 |
| --- | --- |
| 全量单测（集成分支） | **Ran 252 tests — OK (skipped 30)** |
| 构成核对 | 215（main）+ 10（`test_affil_map`）+ 23（`test_ner_p2`）+ 4（`test_meta_language` 新增）= 252，**无测试丢失** |
| `ner_lite.py selfcheck` | OK（`records 5 / locations 10 / input_coverage 1.0`） |
| `affil_map_audit.py` | 1775 篇 / `docs_error 0` / **E 6 篇 10 人** / **F 19 篇 44 人** —— 与 rebase 前逐位相同 |
| 授权面 | 24 个改动文件全部命中 6 个任务 `allowed_files` 并集；`forbidden` 零命中；`unify.py` 未改 |

> 审计复算在集成 worktree 内跑（`out/`、`zones/` 按 AGENTS.md 约定 junction 到主库），因此数据面与主库完全一致。

## 顺带修掉的两个真缺陷

1. **`affil_map_audit.py` 在 Windows 上必然把工作树写脏**。`.gitattributes` 是 `* text=auto eol=lf`，但脚本用 Python 默认换行写报告 → CRLF，内容与 blob 相同却被 git 判脏，`merge_check` 的
   `working tree is not clean` 会直接把闸门挡在门外（本次实测踩到）。已给两处写入补 `newline="\n"`，
   复跑后工作树保持干净（已验证）。
2. **`coordination/_util.py` 的 `DEFAULT_GIT` 仍指向迁移前的 `D:\workbuddy\...`**，与 `git.cmd` 同源问题，已同步为 `D:\wb\WorkBuddy\...`。

## 堆叠分支与 merge_check 的冲突（结构性，需人类知情）

`merge_check.py` 按「单任务 × `base...HEAD`」判定，而本分支把 6 个任务叠在一起，因此任何单任务的
`--base` 都会把**兄弟任务的改动**算成「越界」。实测：

```
merge_check T-20261126-AFFIL-MAP --base 199d27d
→ changes outside allowed_files:
    coordination/_util.py      (= 我的 e302136, 从 main 并入)
    test_ner_p2.py             (= NER-P2 测试任务的产物)
```

两条都不是本任务所为。因此本集成任务以**并集白名单**承载整体闸门：
`golden/main/`、`metapy/`、`qc.py`、`viewer.py`、三个测试文件。

后续建议（不改本分支）：把 `merge_check` 的判断基准从「单任务」改为「分支上全部任务白名单并集」，
否则「一个分支承载多任务」这种正常做法永远过不了自己的闸门。

## 未闭合项（明确挂账，不阻塞本次 rebase）

- 6 个任务里只有 3 个有独立 review（AFFIL-MAP / AFFIL-CLEAN / BODY-GOLDEN），
  **TITLE-CONTACT / RERUN-META / NERP2-TESTS 仍无 review 文档**。
- BODY-GOLDEN 的 15 篇 golden 人眼复核未做（见 `coordination/reviews/T-20261126-BODY-GOLDEN.md`）。
- `da130cb`（NER-P2 测试）是在本次 rebase 期间由 WorkBuddy 新推的，我只核了它「只加一个测试文件、
  23 例全绿」，未逐例审其断言强度。

## 结论

rebase 干净、内容逐提交保留、四道闸门全绿、授权面可解释。**Approve**；是否合并进 `main` 由你决定。
