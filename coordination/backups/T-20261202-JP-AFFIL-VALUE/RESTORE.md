# RESTORE — T-20261202-JP-AFFIL-VALUE（机构值级回刷）

## 一句话

对 163 篇的 `affiliations` / `metadata_normalized.fields.affiliations` 做了两步收敛：
① 日文机构后面粘着的**同义英译**砍掉（`東京農工大学 Tokyo University of …` → `東京農工大学`）；
② 剔掉**明显不是机构**的条（纯标点、纯人名行、「論文別刷請求先」、长正文句）。
另剥掉条目前面的「人名/职称 + 逗号」（`Atsushi Yoshida, 南山大学…` → `南山大学…`）。

## 备份

- 位置：`coordination/backups/T-20261202-JP-AFFIL-VALUE/{A,B}/<doc>/`
- 内容：`metadata.json`、`metadata_normalized.json`（逐文件 sha256 见 `MANIFEST.json`）
- 规模：163 篇 / 326 个文件。**只在主工作区**，不在任何 worktree 内。

## 恢复

```bash
python coordination/tasks/T-20261202-JP-AFFIL-VALUE/backfill_affil.py --restore
```

逐字节覆盖（`shutil.copy2`），不走 `git checkout`（工作区常驻他人未提交改动）。

## 恢复的连带影响

1. `metadata_normalized.json` 的 `fields.affiliations` 是按回刷后的 `affiliations` 用
   `metapy.normalize_meta._norm_authors` 重算的；恢复备份后两者同源回到旧值。
   注意存量 normalized 的 affiliations 有「dict 条目」和「纯字符串」两种历史形态，
   重算统一成 dict 形态（与当前 normalize 产物一致）。
2. 本次**没有**重跑 front / normalize / 其它阶段，只改机构列。
   若恢复之前又跑过任何元数据阶段，`--restore` 会抹掉后写内容，此时应改用 `git revert` 并按需重跑。
3. 备份不含 `metadata_audit.json`（本任务不写该文件）。

## 复算口径

```bash
python coordination/eval/eval_16class.py
python coordination/tasks/T-20261202-JP-AFFIL-VALUE/measure_final.py
python coordination/tasks/T-20261202-JP-AFFIL-VALUE/bucket_report.py   # 分桶 + 上限
```
