# -*- coding: utf-8 -*-
"""卷号定点补全回刷：只在 issue 为空时补。默认 dry-run。"""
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
import volume_refill_eval as VR  # noqa: E402

TASK = "T-20261208-VOLUME-REFILL"
BACKUP = os.path.join(ROOT, "coordination", "backups", TASK)
AUDIT = os.path.join(ROOT, "coordination", "audit", "20261208-deepseek.jsonl")
ROOTS = (("A", os.path.join(ROOT, "out")), ("B", os.path.join(ROOT, "zones", "zone_b", "out")))


def sha(fp):
    return hashlib.sha256(io.open(fp, "rb").read()).hexdigest()


def val(meta, key):
    v = (meta or {}).get(key)
    return v.get("value") if isinstance(v, dict) else v


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    todo = []
    for zone, root in ROOTS:
        if not os.path.isdir(root):
            continue
        for doc in sorted(os.listdir(root)):
            dd = os.path.join(root, doc)
            fp = os.path.join(dd, "metadata.json")
            if not os.path.isfile(fp):
                continue
            meta = json.load(io.open(fp, encoding="utf-8"))
            if str(val(meta, "volume") or "").strip():
                continue
            v = VR.candidate_volume(dd)
            if v:
                todo.append((zone, doc, dd, v))
    print("会补卷号 %d 篇" % len(todo))
    for z, d, _, v in todo[:8]:
        print("  %-46s -> %s" % (d[:46], v))
    if not a.apply:
        print("(dry-run)")
        return
    man = {"task": TASK, "created": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "docs": []}
    done = 0
    for zone, doc, dd, v in todo:
        bdir = os.path.join(BACKUP, zone, doc)
        os.makedirs(bdir, exist_ok=True)
        fp = os.path.join(dd, "metadata.json")
        with io.open(fp, "rb") as fi, io.open(os.path.join(bdir, "metadata.json"), "wb") as fo:
            fo.write(fi.read())
        man["docs"].append({"doc": doc, "zone": zone, "volume": v,
                            "sha256": sha(os.path.join(bdir, "metadata.json"))})
        meta = json.load(io.open(fp, encoding="utf-8"))
        new = json.loads(json.dumps(meta))
        if isinstance(new.get("volume"), dict):
            new["volume"]["value"] = v
        else:
            new["volume"] = v
        diff = set(k for k in set(meta) | set(new) if meta.get(k) != new.get(k))
        if diff - {"volume"}:
            continue
        tmp = os.path.join(dd, "metadata.json.tmp")
        with io.open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(new, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, fp)
        done += 1
    os.makedirs(BACKUP, exist_ok=True)
    with io.open(os.path.join(BACKUP, "MANIFEST.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(man, fh, ensure_ascii=False, indent=1, sort_keys=True)
    with io.open(os.path.join(BACKUP, "RESTORE.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# 恢复 %s\n\n把 `<zone>/<doc>/metadata.json` 复制回对应 out 目录。只补 volume。\n" % TASK)
    ev = {"ts": datetime.now().astimezone().isoformat(timespec="seconds"), "task": TASK,
          "action": "卷号定点补全", "counts": {"applied": done}, "backup": BACKUP,
          "rollback": "cp -p %s/<zone>/<doc>/metadata.json 回对应目录" % BACKUP}
    with io.open(AUDIT, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(ev, ensure_ascii=False) + "\n")
    print("APPLY: %d 篇; 备份 %s" % (done, BACKUP))


if __name__ == "__main__":
    main()
