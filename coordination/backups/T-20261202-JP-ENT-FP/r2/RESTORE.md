# 备份/回滚：T-20261202-JP-ENT-FP（第二轮 r2）

- 目录：`coordination/backups/T-20261202-JP-ENT-FP/r2/`
- MANIFEST：**295 篇**（A 245 / B 50），每篇 3 个文件（`metadata.json` / `metadata_normalized.json` /
  `metadata_audit.json`），共 885 个文件，均记 sha256
- 覆盖范围：`coordination/eval/eval16_gold.json` 的全部 295 篇（A 区 245、B 区 50）
- 字段：本轮只改 `funding` / `software` / `datasets`（`body` 由同一函数重算，值相同）
- 变更篇数：109（其余 186 篇逐字段相同，仅刷新 generated）

## 回滚

```bash
PY="C:/Users/zj/AppData/Local/Programs/Python/Python311/python.exe"
$PY coordination/tasks/T-20261202-JP-ENT-FP/rerun_entity.py --restore --suffix r2
```

只还原 metadata 三件套；**不还原** `out_llm_trial/.../ner_lite.json` 产物。
若产物已被守卫剪过，回滚后需再跑一次（顺序不能反）：

```bash
$PY coordination/tasks/T-20261202-JP-ENT-FP/restore_products.py
$PY coordination/tasks/T-20261202-JP-ENT-FP/rerun_entity.py --gold-only --apply --suffix r2
```

## 回滚后要重跑什么

1. **entity 阶段**（`entity_doc`，即 `rerun_entity.py --gold-only`）——本轮只动实体三字段；
2. `normalize`：`entity_doc` 已顺带写 `metadata_normalized.json` / `metadata_audit.json`；
3. 回归闸门：`KCI_NER_LLM_FALLBACK=0 python golden.py run --ws main`，再跑
   `coordination/eval/eval_16class.py` 复核基金/软件/数据集三行。

## 与上一轮的 MANIFEST 不要混用

`coordination/backups/T-20261202-JP-ENT-FP/MANIFEST.json`（无 r2）是第一轮试跑的 295 篇，
内容与本轮不同（第一轮已 `--restore` 还原）；本轮必须带 `--suffix r2`。
