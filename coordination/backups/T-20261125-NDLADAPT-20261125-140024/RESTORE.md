# 回退说明 · T-20261125-NDLADAPT

**目的**：把 NDLOCR-Lite 作为第 4 渠道接入本工具，使产出的产物树与现有截图一致（多一栏 `ndl`），
且**不改冻结文件 `unify.py`**、**不重算已有 502 篇 `unified/`**。

**存档时间**：2026-11-25 14:00:24
**Git 状态**：`HEAD = f16544da2e`，分支 `agent/deepseek/T-20261124-CHANNEL-CANARY`
**存档目录**：`coordination/backups/T-20261125-NDLADAPT-20261125-140024/`

---

## 一、这次动了哪些文件

| 文件 | owner | 本次改动 |
| --- | --- | --- |
| `merge_out.py` | DeepSeek | 新增 `ch_render()` / `adapt_channel` 的 `ndl` 分支；跨页作证与空块回填**限制在 `CH` 三元组内** |
| `pipeline_io.py` | WorkBuddy | `scan_inbox` 识别 `__ndl` 后缀 |
| `pipeline.py` | DeepSeek | `jobs` 表追加 `ndl` 行（无输入时跳过） |
| `viewer.py` | Trae CN | 对照查看器白名单加 `ndl` |
| `unify.py` | WorkBuddy（**冻结**） | **未改动** —— 这就是 unified 不重算的原因 |

改动清单以 `CHANGES.md`（本目录内）为准，含每处 diff 与其依据。

## 二、回退怎么做

**不要用 `git checkout`。** 原因：工作区在这次改动之前就已经脏了（`gui.py`、`qc.py`、
`test_pipeline.py`、`viewer.py` 四个文件有**他人未提交的改动**），`git checkout` 会把那些
改动一并抹掉，回退范围会超出本次操作。存档里的副本是「本次动手前一刻的磁盘内容」，
逐字节恢复即可。

```bash
cd D:/处理工具/2/multidoc-ocr-compare-main
BAK=coordination/backups/T-20261125-NDLADAPT-20261125-140024

# 1) 先校验备份本身没坏（sha256 应全部 MATCH）
python - <<'PY'
import json, io, hashlib, os
BAK = "coordination/backups/T-20261125-NDLADAPT-20261125-140024"
m = json.load(io.open(os.path.join(BAK, "MANIFEST.json"), encoding="utf-8"))
for it in m["items"]:
    if not it["exists"]:
        continue
    h = hashlib.sha256(open(os.path.join(BAK, it["backup"]), "rb").read()).hexdigest()
    print(("MATCH  " if h == it["sha256"] else "BROKEN ") + it["path"], h[:16])
PY

# 2) 逐文件覆盖回动手前
for f in pipeline_io.py merge_out.py pipeline.py viewer.py unify.py channels.json; do
  cp -p "$BAK/$f" "$f"
done

# 3) 复核：与 MANIFEST 记录的 sha256 一致
python - <<'PY'
import json, io, hashlib, os
BAK = "coordination/backups/T-20261125-NDLADAPT-20261125-140024"
m = json.load(io.open(os.path.join(BAK, "MANIFEST.json"), encoding="utf-8"))
bad = 0
for it in m["items"]:
    if not it["exists"]:
        continue
    h = hashlib.sha256(open(it["path"], "rb").read()).hexdigest()
    ok = (h == it["sha256"])
    bad += 0 if ok else 1
    print(("RESTORED " if ok else "MISMATCH ") + it["path"])
print("不一致文件数:", bad)
PY
```

回退后还需清掉本次新建的运行产物（不进 `out/`，都在临时区）：

```bash
rm -rf out_agent/deepseek/ndl_verify   # 本次 A/B 验证的隔离输出目录(含 raw 副本, 14MB)
```

`coordination/shadow/`、`tools/ndl_shadow.py` 是上一轮（影子对照）的产物，不属于本次改动，
保留即可；如需一并回退，删掉即可，不影响主流程。

## 三、这次改动为什么是「可证明安全」的

关键设计：**NDLOCR 的块进入 `merged/`，但不进入 `unify.py` 的视野。**

- `unify.py` 只按自己的 `CH = ("mineru","dots","paddle")` 取块（`unify.py:207`），
  `merged/page_N.json` 里多出的 `"ch": "ndl"` 块会被它**直接忽略**；
- 跨页作证（`mark_crosspage_merge`）与空块回填（`backfill_empty_blocks`）原本会遍历
  所有传入渠道，若让 `ndl` 参与，就可能产生新的 `xmerge` 标记并改变 `unified`。因此
  `merge_doc` 里这两步**只传 `CH` 三元组**，`ndl` 不作证。
- 结论：`unified/` 的输出应与改动前**逐字节相同**。验证方式见 `CHANGES.md` 的「验证」节。

## 四、已知边界

- `merged/`、`merged.json`、`merged.md`、`viewer_ndl.html`、`viewer_compare.html`
  会因多一栏而**内容变化**，这是本次改动的目的，不是回归。
- `metadata*.json` 读 `unified/`，**不受影响**。
- `_accuracy_checklist.md` 若按 `unified` 统计，同样不受影响；若按渠道统计，会多出 `ndl`。
