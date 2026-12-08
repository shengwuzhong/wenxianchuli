# -*- coding: utf-8 -*-
"""机构定点清洗回刷：按 affil_postfix_eval 的规则清洗存量 affiliations。

默认 dry-run；--apply 才写。只改 affiliations 一个键，断言其余字段不变。
备份 + MANIFEST(sha256) + RESTORE + 审计。
"""
import argparse
import hashlib
import io
import json
import os
import shutil
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
import affil_postfix_eval as AP  # noqa: E402

TASK = "T-20261208-AFFIL-CLEAN"
BACKUP = os.path.join(ROOT, "coordination", "backups", TASK)
AUDIT = os.path.join(ROOT, "coordination", "audit", "20261208-deepseek.jsonl")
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
            if os.path.isfile(os.path.join(dd, "metadata.json")):
                yield zone, doc, dd


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    todo = []
    for zone, doc, dd in docs():
        meta = json.load(io.open(os.path.join(dd, "metadata.json"), encoding="utf-8"))
        old = val(meta, "affiliations")
        if not old:
            continue
        new = AP.clean_list(old)
        if new == old:
            continue
        todo.append((zone, doc, dd, len(old), len(new)))
    print("会清洗 %d 篇（条目数变化 %d 篇）"
          % (len(todo), sum(1 for x in todo if x[3] != x[4])))
    for z, d, _, o, n in todo[:8]:
        print("  %-46s %d -> %d" % (d[:46], o, n))
    if not a.apply:
        print("(dry-run)")
        return
    man = {"task": TASK, "created": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "docs": []}
    done = 0
    for zone, doc, dd, o, n in todo:
        bdir = os.path.join(BACKUP, zone, doc)
        os.makedirs(bdir, exist_ok=True)
        src = os.path.join(dd, "metadata.json")
        with io.open(src, "rb") as fi, io.open(os.path.join(bdir, "metadata.json"), "wb") as fo:
            fo.write(fi.read())
        man["docs"].append({"doc": doc, "zone": zone, "old": o, "new": n,
                            "sha256": sha(os.path.join(bdir, "metadata.json"))})
        meta = json.load(io.open(src, encoding="utf-8"))
        new_meta = json.loads(json.dumps(meta))
        cleaned = AP.clean_list(val(meta, "affiliations"))
        if isinstance(new_meta.get("affiliations"), dict):
            new_meta["affiliations"]["value"] = cleaned
        else:
            new_meta["affiliations"] = cleaned
        diff = set(k for k in set(meta) | set(new_meta) if meta.get(k) != new_meta.get(k))
        if diff - {"affiliations"}:
            continue
        tmp = os.path.join(dd, "metadata.json.tmp")
        with io.open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(new_meta, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, src)
        done += 1
    os.makedirs(BACKUP, exist_ok=True)
    with io.open(os.path.join(BACKUP, "MANIFEST.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(man, fh, ensure_ascii=False, indent=1, sort_keys=True)
    with io.open(os.path.join(BACKUP, "RESTORE.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# 恢复 %s\n\n把 `<zone>/<doc>/metadata.json` 复制回对应 out 目录。\n"
                 "本次只清洗 affiliations（去英文对照前缀/上标序号/邮箱尾）。\n" % TASK)
    ev = {"ts": datetime.now().astimezone().isoformat(timespec="seconds"), "task": TASK,
          "action": "机构确定性清洗(不动内容)", "counts": {"applied": done}, "backup": BACKUP,
          "rollback": "cp -p %s/<zone>/<doc>/metadata.json 回对应 out 目录" % BACKUP}
    os.makedirs(os.path.dirname(AUDIT), exist_ok=True)
    with io.open(AUDIT, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(ev, ensure_ascii=False) + "\n")
    print("APPLY: %d 篇; 备份 %s" % (done, BACKUP))


if __name__ == "__main__":
    main()
