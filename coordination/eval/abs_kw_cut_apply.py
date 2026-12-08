# -*- coding: utf-8 -*-
"""摘要尾部关键词段切除回刷（只切尾，不改前文）。默认 dry-run。"""
import argparse
import hashlib
import io
import json
import os
import re
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TASK = "T-20261208-ABS-KW-CUT"
BACKUP = os.path.join(ROOT, "coordination", "backups", TASK)
AUDIT = os.path.join(ROOT, "coordination", "audit", "20261208-deepseek.jsonl")
ROOTS = (("A", os.path.join(ROOT, "out")), ("B", os.path.join(ROOT, "zones", "zone_b", "out")))
_CUT = re.compile(u"(?:キーワード|キ－ワード|Keywords?|KEY\\s*WORDS?)\\s*[:：]?", re.I)


def sha(fp):
    return hashlib.sha256(io.open(fp, "rb").read()).hexdigest()


def val(meta, key):
    v = (meta or {}).get(key)
    return v.get("value") if isinstance(v, dict) else v


def cut(t):
    s = str(t or "")
    m = _CUT.search(s)
    if m and m.start() >= 80:
        return s[:m.start()].rstrip(u" 　,，、.;；")
    return s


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
            cur = val(meta, "abstract")
            if not isinstance(cur, str) or not cur.strip():
                continue
            new = cut(cur)
            if new != cur:
                todo.append((zone, doc, dd, len(cur), len(new)))
    print("会切 %d 篇摘要尾部" % len(todo))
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
        fp = os.path.join(dd, "metadata.json")
        with io.open(fp, "rb") as fi, io.open(os.path.join(bdir, "metadata.json"), "wb") as fo:
            fo.write(fi.read())
        man["docs"].append({"doc": doc, "zone": zone, "old_len": o, "new_len": n,
                            "sha256": sha(os.path.join(bdir, "metadata.json"))})
        meta = json.load(io.open(fp, encoding="utf-8"))
        new_meta = json.loads(json.dumps(meta))
        if isinstance(new_meta.get("abstract"), dict):
            new_meta["abstract"]["value"] = cut(val(meta, "abstract"))
        else:
            new_meta["abstract"] = cut(val(meta, "abstract"))
        diff = set(k for k in set(meta) | set(new_meta) if meta.get(k) != new_meta.get(k))
        if diff - {"abstract"}:
            continue
        tmp = os.path.join(dd, "metadata.json.tmp")
        with io.open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(new_meta, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, fp)
        done += 1
    os.makedirs(BACKUP, exist_ok=True)
    with io.open(os.path.join(BACKUP, "MANIFEST.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(man, fh, ensure_ascii=False, indent=1, sort_keys=True)
    with io.open(os.path.join(BACKUP, "RESTORE.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# 恢复 %s\n\n把 `<zone>/<doc>/metadata.json` 复制回对应 out 目录。只切 abstract 尾部。\n" % TASK)
    ev = {"ts": datetime.now().astimezone().isoformat(timespec="seconds"), "task": TASK,
          "action": "摘要尾部关键词段切除", "counts": {"applied": done}, "backup": BACKUP,
          "rollback": "cp -p %s/<zone>/<doc>/metadata.json 回对应目录" % BACKUP}
    with io.open(AUDIT, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(ev, ensure_ascii=False) + "\n")
    print("APPLY: %d 篇; 备份 %s" % (done, BACKUP))


if __name__ == "__main__":
    main()
