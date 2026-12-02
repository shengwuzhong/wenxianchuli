# 恢复指引 — T-20261202-JP-JOURNAL-FP（out/ 定点回刷）

**备份目录**：`coordination/backups/T-20261202-JP-JOURNAL-FP/`
**MANIFEST**：`MANIFEST.json`（`count=503`，A 区 256 / B 区 247；每篇 3 个文件，共 1509 个）

## 1. 备份了什么

`<区>/<doc>/` 下是回刷**前**的三件套：

| 文件 | 内容 |
|---|---|
| `metadata.json` | 含被清空前的 `journal` / `journal_en` 原值 |
| `metadata_normalized.json` | 规范化侧车（`fields.journal*`） |
| `metadata_audit.json` | 不含本次 `journal_proceedings` 记录（那是回刷后写的） |

篇数口径：**503 是实际命中并清空的篇数**，不是全库（全库 2501 篇）。每篇登记
`{"name": ..., "sha256": ...}`，`--restore` 按 sha256 逐文件盖回。

## 2. 恢复

```bash
"C:/Users/zj/AppData/Local/Programs/Python/Python311/python.exe" \
  coordination/tasks/T-20261202-JP-JOURNAL-FP/backfill_journal.py --restore
```

脚本读 `MANIFEST.json`，把每个文件从备份目录 `cp` 回 `out/` 或 `zones/zone_b/out/`
（`shutil.copy2`，保留时间戳），打印恢复文件数（上限 1509）。幂等，可重复执行。

只想手工盖单篇：

```bash
cp -r coordination/backups/T-20261202-JP-JOURNAL-FP/A/<doc>/metadata*.json out/<doc>/
cp -r coordination/backups/T-20261202-JP-JOURNAL-FP/B/<doc>/metadata*.json zones/zone_b/out/<doc>/
```

## 3. 恢复后要重跑什么

**先判断你为什么恢复：**

- **回退代码**（`metapy/doc_quality.py` 的 `PROCEEDINGS_*` 闸门撤掉）→ 恢复完即可，
  旧代码不会再把会议录名当刊名写回；**不要再跑 `issue`/`normalize`**，否则新代码又会清一遍。
- **只回滚数据、代码仍是现行闸门** → 恢复后必须重跑，否则 503 篇会重新带会议录名（FP）：

```bash
# 1) 从 MANIFEST 生成清单（A/B 两区一次跑完，脚本自己按目录定位）
"C:/Users/zj/AppData/Local/Programs/Python/Python311/python.exe" -c "
import json,io
m=json.load(io.open('coordination/backups/T-20261202-JP-JOURNAL-FP/MANIFEST.json',encoding='utf-8'))
open('docs_journal.txt','w',encoding='utf-8').write('\n'.join(x['doc'] for x in m['files']))
"

# 2) 重跑 issue + normalize
"C:/Users/zj/AppData/Local/Programs/Python/Python311/python.exe" \
  tools/jname_rerun.py --root . --docs-file docs_journal.txt --apply
```

`jname_rerun.py` 跑 **issue + normalize** 两个阶段，且只允许 `journal/journal_en/quality*`
变化（其它字段一律从备份换回），适合这种「只改刊名」的回刷。它自己备份到
`coordination/backups/T-JNAME-RERUN/`，**不会**覆盖本任务的 MANIFEST。

## 4. 恢复后校验

```bash
# 会议录名残留（gold absent 篇应为 0）
"C:/Users/zj/AppData/Local/Programs/Python/Python311/python.exe" \
  coordination/tasks/T-20261202-JP-HYGIENE/scan_journal_residue.py
```

期望 `gold_absent_residue 0`。再跑 `golden.py run --ws main`（15/15）。
