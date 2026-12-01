# RESTORE — T-20261130-JP-AUDIT 定点回刷回滚

本目录是 `refresh_vol.py --apply` 写入前的**逐字节**副本，覆盖 181 篇（A 区 + B 区），
每篇三个文件：`metadata.json`、`metadata_normalized.json`、`metadata_audit.json`。
逐文件 sha256 与字节数见 `MANIFEST.json`。

## 回滚单篇

```bash
DOC=<doc>; Z=A                       # 或 B
cp -p coordination/backups/T-20261130-JP-AUDIT/$Z/$DOC/metadata.json           out/$DOC/metadata.json
cp -p coordination/backups/T-20261130-JP-AUDIT/$Z/$DOC/metadata_normalized.json out/$DOC/metadata_normalized.json
cp -p coordination/backups/T-20261130-JP-AUDIT/$Z/$DOC/metadata_audit.json     out/$DOC/metadata_audit.json
# B 区把 out/ 换成 zones/zone_b/out/
```

## 回滚全部（脚本化）

```bash
python - <<'PY'
import io, json, os, shutil
BK = "coordination/backups/T-20261130-JP-AUDIT"
man = json.load(io.open(os.path.join(BK, "MANIFEST.json"), encoding="utf-8"))
ZR = {"A": "out", "B": os.path.join("zones", "zone_b", "out")}
for d in man["docs"]:
    dst = os.path.join(ZR[d["zone"]], d["doc"])
    for fn in d["files"]:
        shutil.copy2(os.path.join(BK, d["zone"], d["doc"], fn), os.path.join(dst, fn))
print("restored", len(man["docs"]))
PY
```

## 校验回滚是否生效

```bash
python - <<'PY'
import hashlib, io, json, os
BK = "coordination/backups/T-20261130-JP-AUDIT"
man = json.load(io.open(os.path.join(BK, "MANIFEST.json"), encoding="utf-8"))
bad = 0
for d in man["docs"]:
    for fn, meta in d["files"].items():
        p = os.path.join(BK, d["zone"], d["doc"], fn)
        if hashlib.sha256(io.open(p, "rb").read()).hexdigest() != meta["sha256"]:
            bad += 1
print("备份自身校验: %d 文件不一致" % bad)
PY
```

> 注意：`coordination/backups/*/A/` 与 `*/B/` 在 `.gitignore` 里（第 49–51 行），
> 所以副本不随提交进入仓库，`MANIFEST.json` 会进仓库。异地保存请自行拷走。
