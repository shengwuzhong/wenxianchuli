# 恢复指引 · T-20261202-JP-ENT-VALUE（二轮）

备份目录：`coordination/backups/T-20261202-JP-ENT-VALUE/r2/`
覆盖范围：**283 篇**（A 区 225 + B 区 58，两区各 `out/` 与 `zones/zone_b/out/`），每篇 3 个文件：
`metadata.json` / `metadata_normalized.json` / `metadata_audit.json`。
`r2/MANIFEST.json` 记录逐篇 sha256 与字段级前后值（本轮改动 **67 篇**：`funding` 41、`datasets` 28）。

## 一、恢复（回到本卡动手前）

```bash
python coordination/tasks/T-20261202-JP-ENT-VALUE/rerun_entity.py --restore --suffix r2
```

`--restore` 按 MANIFEST 逐篇把 3 个文件盖回，并校验 sha256；B 区自动走 `zones/zone_b/out/`。

## 二、恢复后必须做的一步（否则会丢 LLM 记录）

```bash
python coordination/tasks/T-20261202-JP-ENT-VALUE/rerun_entity.py --repair-products
```

原因：`out_llm_trial/.../ner_lite/<doc>/ner_lite.json` 里的 `records` 是合并后的列表，
`extraction_mode` 与 `input_sha256` 会随 metadata 变化；不重建的话，下一次 entity 重跑会把
「rule+llm 合并记录」当纯 LLM 记录回用，或把 `rules+llm` 静默降级成 `rules_only`。

## 三、恢复后需要重跑的阶段

| 阶段 | 命令（单篇 / 批量） | 说明 |
|---|---|---|
| entity | `python -m metapy.entity <doc> out` | 重算 funding/software/datasets 记录与 `raw` |
| normalize | `python -m metapy.normalize_meta <doc> out` | 回填 `metadata_normalized` / `metadata_audit` |

GUI 侧等价操作：选中该篇 → 勾 `entity`、`normalize` → 执行选中阶段（不要用「快速重跑」，它不含 entity）。

## 四、验证恢复是否彻底

```bash
python coordination/eval/eval_16class.py          # 基金 29.2% / 数据集 25.0% 应回到 15.4% / 25.0%
python golden.py run --ws main                    # 应 15/15
```

恢复后基金值级应回到 **15.4%**（软件 46.2、数据集 25.0 不变）。若仍偏高，说明有篇没被盖回
（看 `--restore` 输出的 sha256 失败行）。
