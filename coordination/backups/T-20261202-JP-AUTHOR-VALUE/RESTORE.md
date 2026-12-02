# RESTORE — T-20261202-JP-AUTHOR-VALUE（作者值级回刷）

## 一句话

把 429 篇的 `authors` / `metadata_normalized.fields.authors` 按「作者条目闸门」收敛过，
删除 595 条关键词/机构/地名/小节词/正文碎片，并剥掉 `非/正/学/院長` 角色前缀。
除这两个字段 + `generated` 外没有任何字段变化（脚本内断言，违例整篇放弃）。

## 备份

- 位置：`coordination/backups/T-20261202-JP-AUTHOR-VALUE/{A,B}/<doc>/`
- 内容：`metadata.json`、`metadata_normalized.json`（逐文件 sha256 见 `MANIFEST.json`）
- 规模：429 篇 / 858 个文件
- **备份只在主工作区**（`D:\处理工具\2\multidoc-ocr-compare-main`），不在任何 worktree 内。

## 恢复

```bash
python coordination/tasks/T-20261202-JP-AUTHOR-VALUE/backfill_author.py --restore
# 已恢复 858 个文件
```

恢复是逐字节覆盖（`shutil.copy2`），不走 `git checkout`（工作区常驻他人未提交改动）。

## 恢复的连带影响

1. `metadata_normalized.json` 的 `fields.authors` 是按回刷后的 `authors` 重算的
   （`metapy.normalize_meta._norm_authors`，空 glossary 与存量逐字节一致，已抽验）。
   恢复备份后两者同源回到旧值，无需另跑。
2. 本次回刷**没有**重跑 front / abs / issue / cspan / entity，只改作者列。
   若恢复之后又跑过任何元数据阶段（front 及以上），恢复备份会抹掉那些后写内容 ——
   此时不要用 `--restore`，改用 `git revert` 回退代码并按需重跑该阶段。
3. 备份不含 `metadata_audit.json`（本任务不写该文件）。

## 复算口径

```bash
python coordination/eval/eval_16class.py            # 作者栏 value-strict
python coordination/tasks/T-20261202-JP-AUTHOR-VALUE/measure_final.py   # 只算作者，带前后对比
```
