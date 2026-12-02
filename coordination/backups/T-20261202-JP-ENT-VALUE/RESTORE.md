# RESTORE — T-20261202-JP-ENT-VALUE（实体值形态归一回刷）

回刷范围：`out/` 与 `zones/zone_b/out/` 下 eval16 gold 的 **295 篇**（160 篇有字段变化）。
只改了 `funding` / `software` / `datasets` 三个字段（v1 MANIFEST 字段分布：software 92、funding 77、datasets 59；
`body`/`citation_spans`/其它字段零差异，脚本已加越界断言 `ALLOWED`，违例整篇回滚）。

- `v1/`：**改前快照**（295 篇 × `metadata.json` / `metadata_normalized.json` / `metadata_audit.json`，885 个文件，MANIFEST 带 sha256）
- `v5/`：定稿快照（此后 `v6` 空跑 `changed=0`，证明 entity 阶段已幂等）

## 恢复（在仓库根执行）

```bash
python coordination/tasks/T-20261202-JP-ENT-VALUE/rerun_entity.py --restore --suffix v1
python coordination/tasks/T-20261202-JP-ENT-VALUE/rerun_entity.py --repair-products
```

第二条**必须跑**：`--restore` 只还 `metadata*` 三件套，`out_llm_trial/fds_extract/ner_lite/<doc>/ner_lite.json`
里仍是回刷后的记录；不重建的话，下次 entity 重跑会按产物回用记录，LLM 证据与 metadata 会对不上
（ENT-FP 卡踩过：2025_1 funding 2→1、5_55 datasets 4→3）。

## 恢复后需重跑的阶段

- `entity`（若还要保留本次代码）→ 产物与 metadata 重新对齐；
- `normalize`（entity 会写 `metadata.json`，归一化层产物需重算）。

恢复只影响这三类实体字段，不涉及 `body` / 引文 / 机构，故其它阶段无需重跑。

## 连带影响

回刷之后若又有别的阶段改过同文档（另开 NER/LLM 追加、人工修 metadata），恢复 v1 会把这些后写内容一并抹掉。
恢复前先看 `git status out/<doc>` 与该文档的 `metadata_audit.json` 里的 `entity.generated` 时间戳。
