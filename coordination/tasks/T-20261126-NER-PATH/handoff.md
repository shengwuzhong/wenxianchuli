# T-20261126-NER-PATH 交接

## 一句话

`ner_lite.json` 的路径原本在 4 个文件里各写一份，且**都只认嵌套布局**；统一到
`qc.ner_lite_file()` 后，嵌套/扁平两套布局都能命中。**没有迁移任何磁盘产物**。

## 根因

2026-11-20 `stages._st_ner` 把区根 `out_llm_trial` 传给了 `ner_lite.write_outputs(dst=...)`，
产物因此落在 `out_llm_trial/<doc>/ner_lite.json`（扁平）。写入侧已由 `ner_lite._leaf()` 修好，
但**读侧三处没改**：

| 位置 | 症状 |
| --- | --- |
| `qc.py:297`（机构第三源） | 扁平布局的 org 实体不算数 → 误报"缺机构" |
| `gui.py:189 _ner_done` | 显示 NER **"未跑"**，其实跑了 |
| `entview.py:83`（实体矩阵） | 机构/基金/软件/数据集四列**空白** |

规模：B 区 **196 篇**扁平（`out_llm_trial/<doc>/`），A 区 0 篇；两区合计无同篇双份冲突。

## 改了什么

`qc.py` 新增唯一实现（并进 `__all__`）：

- `ner_lite_file(doc, ner_root)` — 嵌套优先、扁平兜底，找不到返回 None
- `ner_lite_path(doc_dir, out_root)` — 从 `<zone>/out/<doc>` 推导（缺省 `<zone>/out_llm_trial`）
- `ner_lite_records(doc, ner_root)` / `ner_lite_records_at(doc_dir, out_root)` — 读 records，异常一律返回 `[]`

调用方改造：

- `qc.qc_of` 机构第三源 → `ner_lite_records`
- `gui._ner_done` → `qc.ner_lite_file(...) is not None`
- `entview.cells_for` → `qc.ner_lite_records`
- `viewer.ner_lite_path` → 委托 `qc.ner_lite_path`（解析规则只留一份；上一个提交里的本地实现已删）

## 验证

| 项 | 结果 |
| --- | --- |
| `test_pipeline.py` | 109 OK（skip 30） |
| `test_viewer_entity.py` | 13 OK（新增 3 条扁平布局用例） |
| `test_ner_paths.py` / `test_workbench_state.py` / `test_field_audit.py` | 5 / 9 / 5 OK |
| 00256 实测 | `_ner_done=True`（原"未跑"）；`qc_of` 仍 ✔；实体矩阵 `software=MALT for Windows；Mac Science YPRESS` |

## 为什么没跑 ner_migrate

`tools/ner_migrate.py --plan` 报 B 区 196 篇待迁、无冲突，可安全 `--apply`。
判断：**读侧兼容更稳**（还有别的脚本/归档副本可能是扁平结构），迁移是可选的美化，
真有需要再带 manifest 跑，不做也行。

## 遗留

1. `metapy/audit_value.py:169` 仍拼死嵌套路径（只在准确率自检里用，影响面小）。
2. `workbench_state.py:768`、`workbench_runner.py:257` 也各自拼路径，走的是"区对象"口径，
   逻辑上等价于嵌套，暂未动；如需彻底收口可改调 `qc.ner_lite_file`。
3. `qc.py` / `gui.py` / `viewer.py` 在 AGENTS §2 属 Integrator 可写范围，本次依人类当次指示直接改，
   请 Integrator review。
