# 备份/回滚：T-20261202-JP-CITE-SPAN

- 目录：`coordination/backups/T-20261202-JP-CITE-SPAN/`
- MANIFEST：**238 篇**（`eval16_gold.json` 里 引文句=present 的全部篇；A 208 / B 30），
  每篇 2 个文件（`metadata.json` / `metadata_audit.json`），均记 sha256，并记 `n_before`/`n_after` 的 span 数
- 变更：107 篇 span 数变化，总量 5479 → 2995（去掉的主要是作者行/机构清单里的序号）

## 回滚

```bash
PY="C:/Users/zj/AppData/Local/Programs/Python/Python311/python.exe"
$PY coordination/tasks/T-20261202-JP-CITE-SPAN/rerun_cspan.py --restore
```

只还原 metadata 与 audit；`citation_spans` 与 `audit.cspan` 一起回到本轮前状态。

## 回滚后要重跑什么

1. **cspan 阶段**（`cspan_doc`）——本轮只动这两个文件；
2. 若同时回退 `metapy/cspan.py`：`git checkout -- metapy/cspan.py` 后再跑 cspan，
   否则代码与产物口径不一致；
3. 回归闸门：`KCI_NER_LLM_FALLBACK=0 python golden.py run --ws main`（本轮有 12 篇 golden 因 span
   增量重冻，回退代码时这些快照要一起回退，见 `git revert`）；
4. 复核覆盖率：`python coordination/tasks/T-20261202-JP-CITE-SPAN/measure_cov.py`
   （应回到 63.0% / 72 篇）。

## 注意

- `citation_resolve` 字段会随 span 变化（同一 metadata 里），回滚时一并覆盖。
- 本轮没有动 `out_llm_trial` 产物；cspan 不写产物目录。
