# RESTORE — T-20261130-JP-AUTHORS 机构串回刷回滚

本目录是 `clean_affil.py --apply` 写入前的**逐字节**副本，覆盖 130 篇（A 区 + B 区；
首轮 59 篇 + 本扩展轮 87 篇，重叠 16 篇只保留首轮前的原件，故回滚一次即可回到初始态）。
每篇三个文件：`metadata.json`、`metadata_normalized.json`、`metadata_audit.json`。
逐文件 sha256 与字节数见 `MANIFEST.json`。

## 回滚单篇

```bash
DOC=<doc>; Z=A                       # 或 B
cp -p coordination/backups/T-20261130-JP-AUTHORS/$Z/$DOC/metadata.json            out/$DOC/metadata.json
cp -p coordination/backups/T-20261130-JP-AUTHORS/$Z/$DOC/metadata_normalized.json out/$DOC/metadata_normalized.json
cp -p coordination/backups/T-20261130-JP-AUTHORS/$Z/$DOC/metadata_audit.json      out/$DOC/metadata_audit.json
# B 区把 out/ 换成 zones/zone_b/out/
```

## 回滚全部（脚本化）

```bash
python - <<'PY'
import io, json, os, shutil
BK = "coordination/backups/T-20261130-JP-AUTHORS"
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
BK = "coordination/backups/T-20261130-JP-AUTHORS"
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

## 回刷的判定口径（回滚后如何复核）

```bash
python - <<'PY'
import io, json, os, sys
sys.path.insert(0, ".")
from metapy.common import has_jp_role_mark
n = 0
for rel in ("out", os.path.join("zones", "zone_b", "out")):
    for doc in os.listdir(rel):
        mp = os.path.join(rel, doc, "metadata.json")
        if os.path.isfile(mp):
            m = json.load(io.open(mp, encoding="utf-8-sig"))
            n += any(isinstance(a, str) and has_jp_role_mark(a)
                     for a in (m.get("affiliations") or []))
print("残留会员/学位标记篇数:", n)      # 回滚后应为 39；保持现状应为 0
PY
```

## 定点回滚（不想全撤）

只想撤某一类改动，按 `coordination/tasks/T-20261130-JP-AUTHORS/affil_flush.csv`
的 `reason` 列筛出该类的 `doc` 列表再逐篇 `cp` 即可。`reason` 取值：
`会员/学位标记` / `折叠去重` / `伪机构(整句)` / `<sub>残留` / `前导垃圾/空白折叠` / `其它`。

> 注意：`coordination/backups/*/A/` 与 `*/B/` 在 `.gitignore` 里，副本不随提交进入仓库，
> `MANIFEST.json` 会进仓库。异地保存请自行拷走（本批约 25 MB）。
