# 恢复指引 — T-20261202-JP-VALUE-NORM（值形态回刷）

**备份目录**：`coordination/backups/T-20261202-JP-VALUE-NORM/`
**MANIFEST**：`MANIFEST.json`（`count=574`，A/B 分区；每篇 `metadata.json` +
`metadata_normalized.json` + `metadata_audit.json` 三件套，共 1722 个文件）

## 1. 备份了什么

每篇在**第一次被本任务改写前**的三件套（脚本 `if not os.path.isfile(bp)` 只备一次，
后续规则迭代不会覆盖最早快照）。`files[].sha256` 是备份副本的哈希。

篇数口径：**574 是「曾命中过清洗规则」的篇数**（含规则迭代后被判定应保留原样的篇），
最终一次落盘实际改动 **442 篇**（affiliations 423 / keywords 23；authors、references 0）。

## 2. 恢复

```bash
"C:/Users/zj/AppData/Local/Programs/Python/Python311/python.exe" \
  coordination/tasks/T-20261202-JP-VALUE-NORM/backfill_values.py --restore
```

按 MANIFEST 逐文件 `shutil.copy2` 盖回（打印恢复文件数，≤1722）。幂等。

单篇手工：

```bash
cp -r coordination/backups/T-20261202-JP-VALUE-NORM/A/<doc>/metadata*.json out/<doc>/
cp -r coordination/backups/T-20261202-JP-VALUE-NORM/B/<doc>/metadata*.json zones/zone_b/out/<doc>/
```

## 3. 恢复后要重跑什么

- **回退代码**（撤掉 `metapy/valuenorm.py` 与 `normalize_doc` 里的 `apply_values`）→
  恢复完即可；不要再跑 `normalize`（新代码会把清洗重新做一遍）。
- **只回滚数据、代码保留** → 恢复后**不需要**重跑任何抽取阶段；若想重新应用清洗，
  直接 `backfill_values.py --apply`（幂等，从当前值再算一遍）。
  注意：`normalize` 阶段（流水线/GUI 重跑）也会自动应用清洗，结果与 backfill 一致。

本任务只动四个字段的写法，**不涉及抽取值**，所以不存在「必须重跑 abs/entity/issue」的要求。

## 4. 恢复后校验

```bash
"C:/Users/zj/AppData/Local/Programs/Python/Python311/python.exe" golden.py run --ws main      # 15/15
"C:/Users/zj/AppData/Local/Programs/Python/Python311/python.exe" coordination/eval/eval_16class.py --out <tmp>.json --md <tmp>.md
```

恢复到回刷前基线：机构 value-strict 28.6%（当前产物口径）/ 21.6%（报告基线）。
