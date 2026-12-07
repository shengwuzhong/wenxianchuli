# -*- coding: utf-8 -*-
"""abs 定点回刷：只把「存量 abstract 为空、重跑后有值」的篇补齐。

默认 dry-run；--apply 才写。**只替换 abstract 一个键**（其余字段包括 abstract_en 原样保留），
写前断言除 abstract 外无字段差异。备份 + MANIFEST(sha256) + RESTORE + 审计。
"""
import argparse
import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from metapy import abs as A  # noqa: E402

TASK = "T-20261207-ABS-FILL"
BACKUP = os.path.join(ROOT, "coordination", "backups", TASK)
AUDIT = os.path.join(ROOT, "coordination", "audit", "20261207-deepseek.jsonl")
ROOTS = (("A", os.path.join(ROOT, "out")), ("B", os.path.join(ROOT, "zones", "zone_b", "out")))


def sha(fp):
    return hashlib.sha256(io.open(fp, "rb").read()).hexdigest()


def val(meta, key):
    v = (meta or {}).get(key)
    return v.get("value") if isinstance(v, dict) else v


def docs():
    for zone, root in ROOTS:
        if not os.path.isdir(root):
            continue
        for doc in sorted(os.listdir(root)):
            dd = os.path.join(root, doc)
            if os.path.isfile(os.path.join(dd, "metadata.json")) and os.path.isdir(os.path.join(dd, "unified")):
                yield zone, doc, dd


def rerun(doc, dd):
    old = json.load(io.open(os.path.join(dd, "metadata.json"), encoding="utf-8"))
    tmp = tempfile.mkdtemp(prefix="abs_fill_")
    try:
        dst = os.path.join(tmp, doc)
        os.makedirs(dst, exist_ok=True)
        shutil.copy2(os.path.join(dd, "metadata.json"), os.path.join(dst, "metadata.json"))
        for sub in ("unified", "merged", "pages"):
            s = os.path.join(dd, sub)
            if os.path.isdir(s):
                os.system('cmd /c mklink /J "%s" "%s" >nul 2>nul' % (os.path.join(dst, sub), s))
        A.abstract_doc(doc, tmp)
        new = json.load(io.open(os.path.join(dst, "metadata.json"), encoding="utf-8"))
        return val(old, "abstract"), val(new, "abstract"), old, new
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    todo = []
    for zone, doc, dd in docs():
        old_ab = val(json.load(io.open(os.path.join(dd, "metadata.json"), encoding="utf-8")), "abstract")
        if old_ab:
            continue            # 只补空值
        try:
            _o, new_ab, oldm, newm = rerun(doc, dd)
        except Exception:
            continue
        if not new_ab:
            continue
        merged = json.loads(json.dumps(oldm))
        merged["abstract"] = newm.get("abstract")
        diff = set(k for k in set(oldm) | set(merged) if oldm.get(k) != merged.get(k))
        if diff - {"abstract"}:
            continue
        todo.append((zone, doc, dd, len(str(new_ab))))
    print("会补 %d 篇（存量空、重跑有值）" % len(todo))
    for z, d, _, n in todo[:10]:
        print("  %-46s 新摘要 %d 字" % (d[:46], n))
    if not a.apply:
        print("(dry-run)")
        return
    man = {"task": TASK, "created": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "docs": []}
    done = 0
    for zone, doc, dd, n in (todo[:a.limit] if a.limit else todo):
        bdir = os.path.join(BACKUP, zone, doc)
        os.makedirs(bdir, exist_ok=True)
        src = os.path.join(dd, "metadata.json")
        with io.open(src, "rb") as fi, io.open(os.path.join(bdir, "metadata.json"), "wb") as fo:
            fo.write(fi.read())
        man["docs"].append({"doc": doc, "zone": zone, "new_len": n,
                            "sha256": sha(os.path.join(bdir, "metadata.json"))})
        _o, _n, oldm, newm = rerun(doc, dd)
        merged = json.loads(json.dumps(oldm))
        merged["abstract"] = newm.get("abstract")
        tmp = os.path.join(dd, "metadata.json.tmp")
        with io.open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(merged, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, os.path.join(dd, "metadata.json"))
        done += 1
    os.makedirs(BACKUP, exist_ok=True)
    with io.open(os.path.join(BACKUP, "MANIFEST.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(man, fh, ensure_ascii=False, indent=1, sort_keys=True)
    with io.open(os.path.join(BACKUP, "RESTORE.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# 恢复 %s\n\n把 `<zone>/<doc>/metadata.json` 复制回对应 out 目录。\n"
                 "本次只补 abstract（存量空 → 新值），其余字段未动。\n" % TASK)
    ev = {"ts": datetime.now().astimezone().isoformat(timespec="seconds"), "task": TASK,
          "action": "abs 只补空摘要", "counts": {"applied": done}, "backup": BACKUP,
          "rollback": "cp -p %s/<zone>/<doc>/metadata.json 回对应 out 目录" % BACKUP}
    with io.open(AUDIT, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(ev, ensure_ascii=False) + "\n")
    print("APPLY: %d 篇; 备份 %s" % (done, BACKUP))


if __name__ == "__main__":
    main()
