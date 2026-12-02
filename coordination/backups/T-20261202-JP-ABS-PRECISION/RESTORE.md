# 恢复指引 — T-20261202-JP-ABS-PRECISION（out/ 摘要清空）

**备份目录**：`coordination/backups/T-20261202-JP-ABS-PRECISION/`
**MANIFEST**：`MANIFEST.json`（`count=576`，A 区 331 / B 区 245；每篇 3 个文件，共 1728 个）

## 1. 备份了什么

`<区>/<doc>/` 是**清空摘要前**的三件套（`metadata.json` / `metadata_normalized.json` /
`metadata_audit.json`），`metadata.json` 里保留 `abstract` / `abstract_en` 原值。

篇数口径：

| 文件 | 篇数 | 用途 |
|---|---|---|
| `MANIFEST.json` | **576** | 第二轮 surgical clear 实际清空篇数，**这是唯一用于还原的清单** |
| `MANIFEST_round1.json` | 2363 | 第一轮全量扫描记录（绝大多数 `files: []`，且备份已被二轮覆盖）——**不要用它还原** |

## 2. 恢复

```bash
"C:/Users/zj/AppData/Local/Programs/Python/Python311/python.exe" \
  coordination/tasks/T-20261202-JP-ABS-PRECISION/backfill_abs.py --restore
```

按 MANIFEST 的 `files[].sha256` 逐文件盖回，打印恢复文件数（上限 1728）。幂等。

单篇手工：

```bash
cp -r coordination/backups/T-20261202-JP-ABS-PRECISION/A/<doc>/metadata*.json out/<doc>/
cp -r coordination/backups/T-20261202-JP-ABS-PRECISION/B/<doc>/metadata*.json zones/zone_b/out/<doc>/
```

## 3. 恢复后要重跑什么

- **回退代码**（`metapy/abs.py` 的 `abstract_gate` / `_collect_jp_headingless` 等撤掉）→
  恢复完即可，别再跑 `abs`（旧代码会把摘要重新抽成旧形态）。
- **只回滚数据、代码仍是现行 gate** → 必须重跑，否则 576 篇会回到「无依据抓正文首段」的状态：

```bash
# A 区
"C:/Users/zj/AppData/Local/Programs/Python/Python311/python.exe" \
  coordination/tasks/T-20261202-JP-HYGIENE/rerun_stage.py --stage abs --zone A \
  --from-manifest coordination/backups/T-20261202-JP-ABS-PRECISION/MANIFEST.json --apply
# B 区
"C:/Users/zj/AppData/Local/Programs/Python/Python311/python.exe" \
  coordination/tasks/T-20261202-JP-HYGIENE/rerun_stage.py --stage abs --zone B \
  --from-manifest coordination/backups/T-20261202-JP-ABS-PRECISION/MANIFEST.json --apply
```

`--stage abs` = `metapy.abs.abstract_doc` + `normalize`（摘要/关键词 → 规范化与 `abstract_missing`
打标），不改其它字段。重跑失败就再 `--restore` 盖回，原始快照不受影响。

## 4. 恢复后校验

```bash
"C:/Users/zj/AppData/Local/Programs/Python/Python311/python.exe" golden.py run --ws main   # 15/15
"C:/Users/zj/AppData/Local/Programs/Python/Python311/python.exe" coordination/eval/eval_16class.py --out <tmp>.json --md <tmp>.md
```

摘要类期望回到 P 73.5 / R 67.4（回刷前基线，见 `coordination/eval/eval16_report.md` 旧版）。
