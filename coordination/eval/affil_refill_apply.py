# -*- coding: utf-8 -*-
"""机构定点补全回刷：只补缺失的同族姓名，不换已有值。默认 dry-run。"""
import argparse
import hashlib
import io
import json
import os
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
import affil_refill_eval as AR  # noqa: E402

TASK = "T-20261208-AFFIL-REFILL"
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
        new = AR.refill(old, AR.candidates(dd))
        if new == old:
            continue
        todo.append((zone, doc, dd, len(old), len(new)))
    print("会补 %d 篇" % len(todo))
    for z, d, _, o, n in todo[:10]:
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
        filled = AR.refill(val(meta, "affiliations"), AR.candidates(dd))
        if isinstance(new_meta.get("authors"), dict):
            new_meta["affiliations"]["value"] = filled
        else:
            new_meta["affiliations"] = filled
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
                 "本次只补 authors（原有姓名不动，新增名字带 source=refill）。\n" % TASK)
    ev = {"ts": datetime.now().astimezone().isoformat(timespec="seconds"), "task": TASK,
          "action": "机构定点补全(只补不换)", "counts": {"applied": done}, "backup": BACKUP,
          "rollback": "cp -p %s/<zone>/<doc>/metadata.json 回对应 out 目录" % BACKUP}
    with io.open(AUDIT, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(ev, ensure_ascii=False) + "\n")
    print("APPLY: %d 篇; 备份 %s" % (done, BACKUP))


if __name__ == "__main__":
    main()
