# T-20261126-BODY-GOLDEN — 正文不丢 tail 缝合块 + golden 闸门 rebase

> 本文件同时记录 **该分支（`agent/workbuddy/T-20261126-BODY-GOLDEN`）的整体收口状态**：
> 分支上累积了 4 个任务的 7 个提交，按单个任务的 `allowed_files` 跑 `merge_check.py` 会因
> "越界"失败，这是分支结构问题，不是改动越界。详见末节「合并形态」。

## 本篇改了什么

- `metapy/entity.py`：`body` 拼接补回跨页 tail 缝合块（此前 tail 块被当成页眉/重复块剔除），
  并剔除关键词行、刊头行，避免正文混入题录字段。
- `metapy/doc_quality.py`：英文文献的主摘要取英文，不再被"英文顶替"规则清空。
- `golden/main/`：样本 rebase 到新口径（`00580`/`00619`/`00170` 等）。
- `test_meta_language.py`：对应断言。

## 分支全部提交（main..HEAD）

| 提交 | 说明 | Task |
| --- | --- | --- |
| `4ff01d1` | 英文题名逐行试选排除通讯行，修 `title_en` 变 E-mail | TITLE-CONTACT |
| `ebae3c9` | 英文文献主摘要就该是英文 | BODY-GOLDEN |
| `74d4431` | 正文不丢跨页缝合块 + 剔关键词/刊头行，golden rebase | BODY-GOLDEN |
| `bc972df` | 机构串清洗（LaTeX 上标/投稿历程/假机构），全库 334 篇受益 | AFFIL-CLEAN |
| `0aadf0f` | 基金编号 group 越界；英文题名/关键词按原文语种计为有 | RERUN-META |
| `5070a75` | 作者-机构按编号配对，不再把第 1 作者单位发给所有人 | AFFIL-MAP |
| `4eedf94` | 会员身份行（`^{1} 正会員 工修 東京電力(株)…`）也算机构行 | AFFIL-MAP |

## 验收（2026-11-30，Python 3.11，worktree `.worktrees/workbuddy`）

```
python golden.py run --ws main
[golden] 墙钟 9.8s · ✓15 ≠0 ✗0 —— 全部通过

python -m unittest test_pipeline test_meta_language test_ner_p2 test_affil_map \
    test_field_audit test_stages_optional test_viewer_entity
Ran 191 tests in 4.312s
OK (skipped=30)
```

`merge_check.py`：

- `T-20261126-AFFIL-MAP`：**MERGE CHECK OK**（该任务 `allowed_files` 为空，不限范围）。
- `T-20261126-AFFIL-CLEAN` / `BODY-GOLDEN`：exit 4，`changes outside allowed_files`
  —— 命中的是本分支其它任务的提交与 `golden/main/`，非本任务越界。

## 合并形态（需人类/Integrator 决定）

四个任务共用一条分支、按顺序累加，因此**只能整条分支一次合并**，无法按任务单独过闸：

- 方案 A（建议）：整条分支合并，合并记录里一次登记 4 个任务；
- 方案 B：按提交 cherry-pick 逐个任务合并，需 Integrator 手工指定区间并分别跑闸门。

无论哪种，`merge_check` 的 `allowed_files` 判据都需按"任务提交区间"而非"分支 vs main"来算，
否则窄范围任务永远过不了闸（脚本属 `coordination/`，owner 是 Integrator）。

## 遗留

- golden 15 篇**未做人眼复核**（review 已挂账），只证明"与冻结样本一致"。
- 本分支未跑 `meta_diff`（RERUN-META 已另跑全库重跑并留 manifest）。
