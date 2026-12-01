# 回刷备份与恢复（T-20261202-JP-AFFIL-RECALL）

- 备份根：`coordination/backups/T-20261202-JP-AFFIL-RECALL/`（主工作区）
- 形态：`<区 A|B>/<doc>/{metadata.json, metadata_audit.json, metadata_normalized.json}` 字节副本
- 清单：`MANIFEST.json`（996 篇 · 逐文件 sha256）
- 覆盖：`affiliations` 有变化的 996 篇（只加不减 + 32 篇作者行形态清理）

## 一、恢复

```bash
python coordination/tasks/T-20261202-JP-AFFIL-RECALL/backfill_affil.py --restore
```

## 二、恢复的连带影响

1. 回刷只改 `affiliations` / `authors[].affiliation` / 归一列 / `generated`；之后若跑过 `normlize`/`entity`，盖回会丢掉它们后写的内容 —— 恢复后按需重跑 `normalize`（或 `entity`）。
2. 若只回退个别篇：从 `MANIFEST.json` 里取该 doc 的 `files`，把 `coordination/backups/.../<区>/<doc>/` 下的同名文件拷回 `out/<doc>/` 或 `zones/zone_b/out/<doc>/`。
3. 15 篇 golden 样本另有 `_metadata_pre_golden.json`（golden 自建）；本任务收尾已还原到「回刷后」状态，**不要**再用它盖回。

## 三、代码回退

```bash
git revert <本任务 commit>
```
`metapy/front.py` 的改动是新增守卫 + 首页扫描，`metapy/common.py` 只扩了 `JP_AFFIL_HEAD` 的候选词表，不会牵连别的阶段。
