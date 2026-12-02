# RESTORE — T-20261202-JP-VOL-RECALL（卷/期召回回刷）

回刷范围：`out/` 与 `zones/zone_b/out/` 下 eval16 gold 的 **30 篇**（只补空，不动已有值）。
只写 `volume` / `issue` 两个字段 + `metadata_audit.json` 的 `issue` 段（证据键），其余字节不动；
`metadata_normalized.json` 里对应的 volume/issue 同步更新。

`v8/`：定稿快照，299 个文件（30 篇 × `metadata*.json` 三件套），MANIFEST 带 sha256 与逐篇 before/after。

## 恢复（仓库根执行）

```bash
python coordination/tasks/T-20261202-JP-VOL-RECALL/rerun_issue.py --restore --suffix v8
```

## 恢复后需重跑的阶段

`normalize`（回刷同时改了 `metadata_normalized.json` 的 volume/issue，恢复后该 sidecar 与
metadata 一致，但 golden 链路里的 normalize 会再算一遍；若只按 metadata 判读，可跳过）。

## 连带影响

回刷之后若有人工修过这些篇的卷/期或重跑过 issue 阶段，恢复 v8 会一并抹掉。
恢复前看 `coordination/backups/T-20261202-JP-VOL-RECALL/v8/MANIFEST.json` 里该篇的
`before` / `after`，确认要退的是哪一侧。
