# 回刷备份与恢复（T-20261202-JP-KW-RECALL）

- 备份根（**主工作区**，不是 worktree）：`coordination/backups/T-20261202-JP-KW-RECALL/`
- 形态：`<区 A|B>/<doc>/{metadata.json, metadata_audit.json, metadata_normalized.json}` 逐字节副本
- 清单：`MANIFEST.json`（704 篇 · 逐文件 sha256 · `path` 为「区/doc」相对路径）
- 大小：约 120 MB
- 覆盖范围：2270 篇里 `keywords` 为空（含 `keywords_source=="auto"`）且本次能重算出词条的 **704 篇**

## 一、恢复（一条命令，幂等）

```bash
python coordination/tasks/T-20261202-JP-KW-RECALL/backfill_kw.py --restore
```

它按 MANIFEST 把三件套盖回 `out/` 与 `zones/zone_b/out/`（共 704×3 个文件），只覆盖这些文件，不删任何东西。

## 二、只回退某几篇

```bash
python - <<'EOF'
import json, io, os, shutil
ROOT = "."
BK = "coordination/backups/T-20261202-JP-KW-RECALL"
docs = {"00047_seikatsukeizaigaku_32_0_32_KJ00006771014"}   # 改成要回退的 doc
man = json.load(io.open(os.path.join(BK, "MANIFEST.json"), encoding="utf-8"))
zr = {"A": "out", "B": os.path.join("zones", "zone_b", "out")}
for x in man["files"]:
    if x["doc"] not in docs:
        continue
    for f in x["files"]:
        shutil.copy2(os.path.join(BK, x["zone"], x["doc"], f["name"]),
                     os.path.join(zr[x["zone"]], x["doc"], f["name"]))
        print("restored", x["zone"], x["doc"], f["name"])
EOF
```

## 三、恢复之后的连带影响（必须知道）

1. 回刷之后如果又跑过 `golden.py run`、`issue_doc`、`normalize_doc`、`entity`，这些阶段可能已经改过同一篇的 `generated` / `keywords_*` / `datasets` / `software`。用备份盖回会**连带抹掉后写内容**；恢复后需要重跑对应阶段：
   - 只丢了关键词 → 重跑本脚本（`--apply` 或 `--docs`）；
   - 丢了实体/软件/数据集 → 重跑 `entity`（注意会读 `out_llm_trial` 里的 `ner_lite.json`）。
2. `metadata_normalized.json` 的 `fields.keywords` 与本脚本是同一口径写进去的；若之后跑过 `normalize`，它已被重算，盖回会退回旧值，重跑 `normalize` 即可。
3. 15 篇 golden 样本另有 `_metadata_pre_golden.json`（`golden.py run` 自建）。本任务收尾时已把它们还原到「回刷后」状态；**不要**再用 `_metadata_pre_golden.json` 盖回，那是更早的中间态。

## 四、代码回退

```bash
git revert <本任务的 commit>
```

`metapy/issue.py` 的改动是纯增量守卫 + `scan_keywords` 末尾一个回填分支，revert 不会牵连其它阶段。
