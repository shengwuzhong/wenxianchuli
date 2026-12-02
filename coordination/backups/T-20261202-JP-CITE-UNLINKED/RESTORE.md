# RESTORE — T-20261202-JP-CITE-UNLINKED（未链接标记回刷）

回刷范围：`out/` 与 `zones/zone_b/out/` 下 eval16 gold 的 **238 篇**（其中 106 篇产出了
`citation_markers_unlinked`）。只改 `metadata.json` 的 `citation_spans` /
`citation_markers_unlinked` 与 `metadata_audit.json` 的 `cspan` 段。

`v11/`：定稿快照，476 个文件（238 篇 × `metadata.json` + `metadata_audit.json`），MANIFEST 带 sha256。

## 恢复（仓库根执行）

```bash
python coordination/tasks/T-20261202-JP-CITE-UNLINKED/rerun_cspan.py --restore --suffix v11
```

## 恢复后需重跑的阶段

`normalize`（cspan 只改 `citation_spans` 与其审计段，但 `metadata_normalized.json` 里的
引文相关派生若有则需重算；与 CITE-SPAN 卡同口径）。

## 连带影响

回刷期间 GUI 有「重试缺失」批次在写 `out/`，且 10 篇 gold 文档被归档（见 handoff §5）。
恢复只覆盖 MANIFEST 列出的 238 篇；若某篇在回刷后被归档或重跑过，恢复会把它的
`citation_spans` 退回本卡回刷前的状态 —— 恢复前先确认该篇仍在 `out/`（或 `zones/zone_b/out/`）下。
