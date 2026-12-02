# 恢复指引 — T-20261202-JP-DATASET-RECALL（out/ datasets 补抽）

**备份目录**：`coordination/backups/T-20261202-JP-DATASET-RECALL/`
**MANIFEST**：`MANIFEST.json`（`count=94`，A 区 54 / B 区 40；**每篇只备份 `metadata.json` 一个文件**）

## 1. 备份了什么

`<区>/<doc>/metadata.json` = 补抽**前**的整份元数据；MANIFEST 里每条是
`{"zone", "doc", "sha256"}`（sha256 对应备份副本，便于事后核对是否被改动）。

篇数口径：

| 数字 | 含义 |
|---|---|
| **60** | 第一轮回刷的篇数（只补空的 `datasets`） |
| **49** | 第二轮的候选篇数（强弱后缀 + 表格块 + 名字清洗） |
| **94** | MANIFEST 实际条目 = 一轮 60 ∪ 二轮 49（重叠 15） |

所以 `94` 不是「二轮 94 篇」，`--restore` 会**连一轮的 60 篇一起盖回**。只想回滚二轮，
按 `handoff2.md` §四的 49 篇名单手工挑，不要整批 `--restore`。

## 2. 恢复

```bash
"C:/Users/zj/AppData/Local/Programs/Python/Python311/python.exe" \
  coordination/tasks/T-20261202-JP-DATASET-RECALL/backfill_ds2.py --restore
```

打印「已恢复 N 篇」（N ≤ 94）。幂等。

单篇手工：

```bash
cp coordination/backups/T-20261202-JP-DATASET-RECALL/A/<doc>/metadata.json out/<doc>/metadata.json
cp coordination/backups/T-20261202-JP-DATASET-RECALL/B/<doc>/metadata.json zones/zone_b/out/<doc>/metadata.json
```

> **注意**：这里只还原 `metadata.json`，**不还原** `metadata_normalized.json` /
> `metadata_audit.json`。恢复后三件套会不一致 —— 必须按 §3 重跑，让 entity+normalize
> 把三件套重新写成同一状态。

## 3. 恢复后要重跑什么

- **回退代码**（`metapy/entity.py` 的强弱后缀/表格块/名字清洗撤掉）→ 恢复完即可，
  别再跑 `entity`，否则旧规则不会再补出这些项。
- **只回滚数据、代码仍是现规则** → 必须重跑（否则 normalized/audit 与 metadata 不一致）：

```bash
# A 区
"C:/Users/zj/AppData/Local/Programs/Python/Python311/python.exe" \
  coordination/tasks/T-20261202-JP-HYGIENE/rerun_stage.py --stage entity --zone A \
  --from-manifest coordination/backups/T-20261202-JP-DATASET-RECALL/MANIFEST.json --apply
# B 区
"C:/Users/zj/AppData/Local/Programs/Python/Python311/python.exe" \
  coordination/tasks/T-20261202-JP-HYGIENE/rerun_stage.py --stage entity --zone B \
  --from-manifest coordination/backups/T-20261202-JP-DATASET-RECALL/MANIFEST.json --apply
```

`--stage entity` = `metapy.entity.entity_doc` + `normalize`（正文/规则实体 → 规范化），
会同时刷新 `metadata_normalized.json` 与 `metadata_audit.json` 的 entity 段。**只跑 entity 一项**，
不需要重跑 abs / issue。

## 4. 恢复后校验

```bash
"C:/Users/zj/AppData/Local/Programs/Python/Python311/python.exe" golden.py run --ws main   # 15/15
```

数据集存在性期望回到 P 80.4 / R 64.3（二轮前基线）。
