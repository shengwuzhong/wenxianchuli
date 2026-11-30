# T-20261130-NER-COVERAGE 回滚说明

本目录是**逐篇写前快照**，不是 diff。用途只有一个：把某一篇的
`ner_lite.json` / `ner_lite_audit.json` / `_audit.html` / `metadata.json` /
`metadata_audit.json` 恢复到补跑之前。

- 目录结构：`<区>/<doc>/<文件名>`，区 ∈ `A`（→ `out/`）、`B`（→ `zones/zone_b/out/`）
- 体积：1864 篇，约 174 MB。**不进 git**（`coordination/backups/` 在 .gitignore 内，
  只有本文件与 `MANIFEST.json` 用 `git add -f` 强制纳入）。
- 备份时机：`backfill_ner.py` 在调用 `entity_doc()` **之前**复制，若该篇已有备份目录则
  跳过（保证拿到的是最早的写前状态，可断点续跑后不被覆盖成中间态）。
- 备份内 `ner_lite_audit.json` 的 `llm_completed` 全为 false / `model` 全为 null ——
  这是 `before_after.py` 重建「补跑前」基线的依据。

## 恢复单篇

```bash
# A 区
cp coordination/backups/T-20261130-NER-COVERAGE/A/<doc>/metadata.json \
   out/<doc>/metadata.json
cp coordination/backups/T-20261130-NER-COVERAGE/A/<doc>/metadata_audit.json \
   out/<doc>/metadata_audit.json
cp coordination/backups/T-20261130-NER-COVERAGE/A/<doc>/ner_lite.json \
   out_llm_trial/fds_extract/ner_lite/<doc>/ner_lite.json
cp coordination/backups/T-20261130-NER-COVERAGE/A/<doc>/ner_lite_audit.json \
   out_llm_trial/fds_extract/ner_lite/<doc>/ner_lite_audit.json

# B 区：把 out/ 换成 zones/zone_b/out/，产物根是 zones/zone_b/out_llm_trial/fds_extract/ner_lite/
```

## 恢复整批

```bash
python - <<'PY'
import os, shutil
ROOT = "D:/处理工具/2/multidoc-ocr-compare-main"
WT   = os.path.join(ROOT, ".worktrees", "workbuddy")
BK   = os.path.join(WT, "coordination", "backups", "T-20261130-NER-COVERAGE")
ZR   = (("A", "out"), ("B", os.path.join("zones", "zone_b", "out")))
for z, rel in ZR:
    base = os.path.join(ROOT, rel)
    nerd = os.path.join(os.path.dirname(base), "out_llm_trial", "fds_extract", "ner_lite")
    for doc in os.listdir(os.path.join(BK, z)):
        src = os.path.join(BK, z, doc)
        for fn in os.listdir(src):
            dst = (os.path.join(nerd, doc, fn) if fn.startswith(("ner_lite", "_audit"))
                   else os.path.join(base, doc, fn))
            if os.path.isdir(os.path.dirname(dst)):
                shutil.copy2(os.path.join(src, fn), dst)
                print("restored", dst)
PY
```

> 注意：**不要用 `git checkout` 回退 metadata**。`out/` 是 junction 到主库，
> 且工作区常驻他人未提交改动；逐字节 `cp` 覆盖是唯一安全的路径。
