# T-20261202-JP-BODYSTART 回刷备份 · 恢复说明

本目录是 **body/摘要边界定点回刷** 的写前备份（AGENTS §5.1.2）。
备份对象是 24 篇（全部在 A 区 `out/`）的 `metadata.json` + `metadata_normalized.json`
+ `metadata_audit.json`（存在才备）。备份内容是**回刷前**状态：24 篇 `body` 全为空。

## 目录结构

```
T-20261202-JP-BODYSTART/
├── MANIFEST.json          # 24 条：path / sha_after / body_before→body_after / changed
├── A/<doc>/metadata.json  # 写前副本（+ 两个 sidecar）
└── RESTORE.md             # 本文件
```

校验事实（2026-12-01 生成时实测）：24 个备份目录全部存在；备份里 `body` 全为空（24/24），
与「回刷前 body=0」一致。本轮 24 篇全在 A 区，无 B 区目录。

## 一键恢复

工作目录：`D:\处理工具\2\multidoc-ocr-compare-main\.worktrees\workbuddy`

```bash
PY="C:/Users/zj/AppData/Local/Programs/Python/Python311/python.exe"
"$PY" coordination/tasks/T-20261202-JP-BODYSTART/backfill_body.py --restore
```

`--restore` 按 MANIFEST 把三个文件盖回 `out/<doc>/`；备份里没有的 sidecar 会被删掉（回到"不存在"）。

### worktree 已删时（备份在主工作区）

```bash
cd "D:/处理工具/2/multidoc-ocr-compare-main"
PY="C:/Users/zj/AppData/Local/Programs/Python/Python311/python.exe"
"$PY" - <<'EOF'
import io, json, os, shutil
BK = "coordination/backups/T-20261202-JP-BODYSTART"
FILES = ("metadata.json", "metadata_normalized.json", "metadata_audit.json")
m = json.load(io.open(os.path.join(BK, "MANIFEST.json"), encoding="utf-8"))
n = 0
for x in m["files"]:
    root = "out" if x["zone"] == "A" else os.path.join("zones", "zone_b", "out")
    for fn in FILES:
        src = os.path.join(BK, x["zone"], x["doc"], fn)
        dst = os.path.join(root, x["doc"], fn)
        if os.path.isfile(src):
            shutil.copy(src, dst); n += 1
print("restored", n)
EOF
```

## 恢复后需要重跑什么

`metadata_normalized.json` / `metadata_audit.json` 已随 `metadata.json` 一起盖回，
所以**不需要**再跑 normalize。若要复核指标：

```bash
"$PY" coordination/eval/jp_metrics_snapshot.py --label post-restore
```

预期：`引文+脚注双空 946 / 2270 = 41.67%`（本任务不改引文，双空率不受影响）、
`body 非空 2146 / 2270`（回刷前基线）。

## 回滚边界与已知影响

- 本轮只写 `body / abstract / abstract_en / document_type / keywords / lang / generated`
  七个字段（字段级合并，其余字段构造上不可能被改）；normalize 之后再把这些目标字段强制写回，
  并把 `journal / title / year` 等非目标字段逐篇钉回原值（20 篇触发）。
- `document_type` 只改 1 篇：`A/2005_0_2005_222_2` → `multi_abstract`
  （一页并列 P-29 / P-30 两篇講演要旨，各有独立題名/著者/文献）。恢复备份即回到 `article`。
- `out/<doc>/ner_lite.json` 与 `_audit.html` 由 entity 阶段重算（记录取自 unified 块，与 body 无关），
  未纳入备份；如需完全回到旧产物，重跑 entity 即可复现。
