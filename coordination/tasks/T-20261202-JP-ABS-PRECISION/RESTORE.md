# ABS-PRECISION 还原手册（二轮）

## 1. out/（576 篇 abstract 清空）

```bash
python coordination/tasks/T-20261202-JP-ABS-PRECISION/backfill_abs.py --restore
```
- 按 `coordination/backups/T-20261202-JP-ABS-PRECISION/MANIFEST.json` 逐文件盖回（三件套），
  应打印 **576 篇** 对应的文件数（约 1668 个）。
- 校验：`out/00034_pscjspe_2007S_0_2007S_0_187/metadata.json` 的 `abstract.value` 应恢复成
  正文首段（这正是被判定「不是摘要」的那段），`quality_flags` 里不再有 `abstract_missing`。

## 2. 代码 + golden

```bash
git revert <本任务 feat 提交 sha>
```
回滚点：`metapy/abs.py`（abstract_gate / _collect_jp_headingless）、
`metapy/doc_quality.py`（abstract_missing / abstract_en_only）、`golden/main/`（4 篇快照）、
`test_pipeline.py`（AbsGateTest）。

## 3. 注意

- 先把 out/ 盖回再回滚代码：否则新代码的 flag 与旧快照会不一致。
- 旧一轮的备份清单是 `MANIFEST_round1.json`（2325 篇，含已被覆盖的备份），**不要**用它还原。
