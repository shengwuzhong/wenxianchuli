# T-20261201-JP-CITE 回刷备份 · 恢复说明

本目录是 **T-20261130-JP-CITE 阶段2 引文回刷** 的定点备份（AGENTS §5.1.2）。
备份对象是 `out/<doc>/metadata.json`（A 区）与 `zones/zone_b/out/<doc>/metadata.json`（B 区），
备份时机是**写入前**，因此内容是「双空前」状态（`citation_spans` 与 `footnote_refs` 均为空）。

## 目录结构

```
T-20261201-JP-CITE/
├── MANIFEST.json      # 权威清单：本轮实际写入的 52 篇 + sha_before + 三轮台账 + 孤儿说明
├── A/<doc>/metadata.json   # A 区（主库 out/）写入前副本
├── B/<doc>/metadata.json   # B 区（zones/zone_b/out/）写入前副本
└── RESTORE.md         # 本文件
```

- `MANIFEST.json` 里 `files`（52 条）才是 `--restore` 会覆盖的集合；`orphans`（17 条）是前两轮
  （69 篇 / 61 篇版本）遗留的 pre-state 副本，**不被 `--restore` 引用**，内容同为双空前状态，保留仅作审计。
- 校验事实（2026-12-01 生成时实测）：52 个备份文件全部 `citation_spans` 为空；
  `sha_before` 与备份文件字节一致率 52/52；备份与当前库字节一致 0/52（说明确实都覆盖了）。

## 一键恢复（可执行）

工作目录：`D:\处理工具\2\multidoc-ocr-compare-main\.worktrees\workbuddy`

```bash
PY="C:/Users/zj/AppData/Local/Programs/Python/Python311/python.exe"
"$PY" coordination/tasks/T-20261130-JP-CITE/backfill_cite.py --restore
```

`--restore` 会按 MANIFEST 把 52 篇备份盖回 out/ 与 zones/zone_b/out/，**只写 metadata.json 一个文件**。

### 如果 worktree 已删（本目录仍在主工作区）

备份已刻意放在**主工作区** `coordination/backups/`（不是 worktree），worktree 清理后仍可用：

```bash
cd "D:/处理工具/2/multidoc-ocr-compare-main"
PY="C:/Users/zj/AppData/Local/Programs/Python/Python311/python.exe"
"$PY" - <<'EOF'
import io, json, os, shutil
BK = "coordination/backups/T-20261201-JP-CITE"
ZR = {"A": "out", "B": os.path.join("zones", "zone_b", "out")}
m = json.load(io.open(os.path.join(BK, "MANIFEST.json"), encoding="utf-8"))
n = 0
for x in m["files"]:
    src = os.path.join(BK, x["zone"], x["doc"], "metadata.json")
    dst = os.path.join(ZR[x["zone"]], x["doc"], "metadata.json")
    if os.path.isfile(src) and os.path.isfile(dst):
        shutil.copy(src, dst); n += 1
print("restored", n)
EOF
```

## 恢复后必须重跑的阶段

`metadata.json` 被盖回后，下面这些**派生文件**会与 metadata 不一致，需要重跑对应阶段
（不重跑不影响 `citation_spans` 的空值语义，但会让审计口径错位）：

| 派生文件 | 产生阶段 | 重跑命令 |
|---|---|---|
| `metadata_normalized.json` | normalize | `python pipeline.py --stage normalize --doc <doc>`（A 区）/ `--zone b` |
| `metadata_audit.json` 的 `quality` 段 | qc | `python pipeline.py --stage qc --doc <doc>` |
| `eval16_gold.json`（若该篇在 gold 内） | gold_build | `python coordination/tasks/T-20261201-JP-EVAL-GOLD/gold_build.py` |
| 指标快照 | jp_metrics_snapshot | `python coordination/eval/jp_metrics_snapshot.py --label post-restore` |

一次性重跑全部 52 篇（只跑 normalize + qc，不碰 OCR）：

```bash
"$PY" - <<'EOF'
import io, json, os, subprocess
BK = "coordination/backups/T-20261201-JP-CITE"
m = json.load(io.open(os.path.join(BK, "MANIFEST.json"), encoding="utf-8"))
for x in m["files"]:
    args = ["python", "pipeline.py", "--stage", "normalize,qc", "--doc", x["doc"]]
    if x["zone"] == "B":
        args += ["--zone", "b"]
    subprocess.run(args)
EOF
```

## 恢复后应看到的结果

- `python coordination/eval/jp_metrics_snapshot.py` → `引文+脚注双空 999 / 2270 = 44.01%`
  （注意：若此时 golden 已用新代码重跑过 `00074_jslis_71_1_71_18`，该篇有 42 条 span，
   会显示 998/2270 = 43.96%；用 `out/00074_jslis_71_1_71_18/_metadata_pre_golden.json`
   盖回即回到 999。）
- `references` 非空 1379 不变（回刷只改 `citation_spans`，此数不受影响）。

## 回滚边界

- 早期两轮（69 篇 / 61 篇）已在 2026-12-01 整体恢复过，对应 MANIFEST 条目已被后续轮次覆盖；
  现 MANIFEST 只描述**第三轮（52 篇，最终版）**。
- 本轮写入前有逐字段断言：除 `citation_spans` / `footnote_refs` / `generated` 外任何字段变化、
  或出现新增字段，整篇放弃（实测违例 0）。
