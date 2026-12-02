# 恢复指引 — T-20261202-JP-HYGIENE（6 篇漏网会议录刊名清空）

**备份目录**：`coordination/backups/T-20261202-JP-HYGIENE/`
**MANIFEST**：`MANIFEST.json`（`count=6`，A 5 / B 1；每篇 3 个文件 = 18 个）

## 1. 备份了什么

`<区>/<doc>/` 是清空**前**的 `metadata.json` / `metadata_normalized.json` /
`metadata_audit.json`（audit 里还没有本次 `journal_proceedings.blocked` 条目）。

## 2. 恢复

```bash
"C:/Users/zj/AppData/Local/Programs/Python/Python311/python.exe" \
  coordination/tasks/T-20261202-JP-HYGIENE/fix_journal_hits.py --restore
```

打印「已恢复 N 个文件」（≤18），幂等。

单篇手工：

```bash
cp -r coordination/backups/T-20261202-JP-HYGIENE/A/<doc>/metadata*.json out/<doc>/
```

## 3. 恢复后要重跑什么

**不要指望 `issue`/`normalize` 兜住**：这 6 篇的形态（`講演要旨` 无「集」、`大会誌`、
`NCTAM papers … Congress`、`… Conference Proceedings`）不在现行 `PROCEEDINGS_JA/EN` 正则里，
重跑流水线会原样留下。

- 想回到「已清空」状态 → 直接再跑一次 `fix_journal_hits.py --apply`（按固定清单，幂等）。
- 想彻底靠代码兜住 → 需要单开一张规则卡扩 `PROCEEDINGS_JA/EN`（本卡纪律：不动抽取规则）。

## 4. 校验

```bash
"C:/Users/zj/AppData/Local/Programs/Python/Python311/python.exe" \
  coordination/tasks/T-20261202-JP-HYGIENE/scan_journal_residue.py
```

期望 `gold_absent_residue 0`。
