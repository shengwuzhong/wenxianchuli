# JOURNAL-FP 还原手册（T-20261202-JP-JOURNAL-FP）

## 1. out/（503 篇 metadata + sidecar）

```bash
python coordination/tasks/T-20261202-JP-JOURNAL-FP/backfill_journal.py --restore
```

- 按 `coordination/backups/T-20261202-JP-JOURNAL-FP/MANIFEST.json` 逐文件盖回（三件套：
  `metadata.json` / `metadata_normalized.json` / `metadata_audit.json`），条目数应打印 **503 篇**。
- 只回滚本任务动过的篇；期间新增的篇目不在 MANIFEST 里，不会被盖。
- 校验：任取 `out/00011_jacc_51_0_51_0_133/metadata.json`，`journal.value` 应恢复成
  `自動制御連合講演会講演論文集`，`quality_flags` 里不应再有 `journal_proceedings`。

## 2. gold（37 篇标注 + 两个 eval 文件）

```bash
cd <主工作区>
git revert <本任务 feat 提交 sha>          # 一次回掉 annot/ + eval16_gold*.json + ANNOTATION.md
```

- 回滚后必须重跑 `verify_gold.py` 与 `eval_16class.py`，确认期刊回到 255 正例、P=86.8%。
- 如果只想回滚 gold 不想回滚代码：`git checkout <本任务父提交> -- coordination/tasks/T-20261201-JP-EVAL-GOLD/ANNOTATION.md coordination/tasks/T-20261201-JP-EVAL-GOLD/annot coordination/eval/eval16_gold.json coordination/eval/eval16_gold_counts.json`
  —— 但此时抽取侧闸门仍在，期刊会掉到 P≈73%、R≈73%，**两边必须一起回**。

## 3. 代码

```bash
git revert <本任务 feat 提交 sha>
```
回滚点：`metapy/doc_quality.py`（PROCEEDINGS_* / 闸门 / _record_journal_blocked）、
`tools/jstage_backfill.py`（scan 跳过 + 双保险）、`test_jstage_backfill.py`（ProceedingsGateTest）。

## 4. 已知不可逆项

无。备份是逐字节副本（`shutil.copy2`），MANIFEST 记了 sha256；gold 侧全部在 git 里。
