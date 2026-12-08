# -*- coding: utf-8 -*-
"""标题定点回刷：对 title_rule_targets.csv 的 34 篇重跑 front 阶段，只合并 title 一个键。

默认 dry-run；--apply 才写。断言除 title 外无字段变化。备份 + MANIFEST + RESTORE + 审计。
"""
import argparse
import csv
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
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
from metapy import front as F  # noqa: E402

TASK = "T-20261208-TITLE-ZONE"
BACKUP = os.path.join(ROOT, "coordination", "backups", TASK)
AUDIT = os.path.join(ROOT, "coordination", "audit", "20261208-deepseek.jsonl")
ROOTS = {"A": os.path.join(ROOT, "out"), "B": os.path.join(ROOT, "zones", "zone_b", "out")}
ALLOWED = {"title", "generated", "quality_flags", "quality"}


def sha(fp):
    return hashlib.sha256(io.open(fp, "rb").read()).hexdigest()


def val(meta, key):
    v = (meta or {}).get(key)
    return v.get("value") if isinstance(v, dict) else v


def targets():
    p = os.path.join(ROOT, "coordination", "eval", "tasks_inputs", "title_rule_targets.csv")
    return [(r["doc"], r.get("zone", "A")) for r in csv.DictReader(io.open(p, encoding="utf-8-sig"))]


def rerun(doc, src):
    tmp = tempfile.mkdtemp(prefix="title_apply_")
    try:
        dst = os.path.join(tmp, doc)
        os.makedirs(dst, exist_ok=True)
        shutil.copy2(os.path.join(src, "metadata.json"), os.path.join(dst, "metadata.json"))
        for sub in ("unified", "merged", "pages"):
            s = os.path.join(src, sub)
            if os.path.isdir(s):
                os.system('cmd /c mklink /J "%s" "%s" >nul 2>nul' % (os.path.join(dst, sub), s))
        F.front_doc(doc, tmp)
        return json.load(io.open(os.path.join(dst, "metadata.json"), encoding="utf-8"))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    todo = []
    for doc, zone in targets():
        src = os.path.join(ROOTS[zone], doc)
        fp = os.path.join(src, "metadata.json")
        if not os.path.isfile(fp):
            continue
        old = json.load(io.open(fp, encoding="utf-8"))
        try:
            new = rerun(doc, src)
        except Exception:
            continue
        if val(old, "title") == val(new, "title"):
            continue
        cand = json.loads(json.dumps(old))
        if isinstance(cand.get("title"), dict):
            cand["title"]["value"] = val(new, "title")
        else:
            cand["title"] = val(new, "title")
        diff = set(k for k in set(old) | set(cand) if old.get(k) != cand.get(k))
        if diff - {"title"}:
            continue
        todo.append((zone, doc, src, str(val(old, "title"))[:34], str(val(new, "title"))[:34]))
    print("会改 %d 篇标题" % len(todo))
    for z, d, _, o, n in todo[:10]:
        print("  %-40s %s -> %s" % (d[:40], o, n))
    if not a.apply:
        print("(dry-run)")
        return
    man = {"task": TASK, "created": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "docs": []}
    done = 0
    for zone, doc, src, _o, _n in todo:
        bdir = os.path.join(BACKUP, zone, doc)
        os.makedirs(bdir, exist_ok=True)
        mfp = os.path.join(src, "metadata.json")
        with io.open(mfp, "rb") as fi, io.open(os.path.join(bdir, "metadata.json"), "wb") as fo:
            fo.write(fi.read())
        man["docs"].append({"doc": doc, "zone": zone,
                            "sha256": sha(os.path.join(bdir, "metadata.json"))})
        old = json.load(io.open(mfp, encoding="utf-8"))
        new = rerun(doc, src)
        merged = json.loads(json.dumps(old))
        if isinstance(merged.get("title"), dict):
            merged["title"]["value"] = val(new, "title")
        else:
            merged["title"] = val(new, "title")
        tmp = os.path.join(src, "metadata.json.tmp")
        with io.open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(merged, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, mfp)
        done += 1
    os.makedirs(BACKUP, exist_ok=True)
    with io.open(os.path.join(BACKUP, "MANIFEST.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(man, fh, ensure_ascii=False, indent=1, sort_keys=True)
    with io.open(os.path.join(BACKUP, "RESTORE.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# 恢复 %s\n\n把 `<zone>/<doc>/metadata.json` 复制回对应 out 目录。\n"
                 "本次只改 title。\n" % TASK)
    ev = {"ts": datetime.now().astimezone().isoformat(timespec="seconds"), "task": TASK,
          "action": "标题定点回刷(TITLE_ZONE/长度闸放宽后)", "counts": {"applied": done},
          "backup": BACKUP, "rollback": "cp -p %s/<zone>/<doc>/metadata.json 回对应目录" % BACKUP}
    with io.open(AUDIT, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(ev, ensure_ascii=False) + "\n")
    print("APPLY: %d 篇; 备份 %s" % (done, BACKUP))


if __name__ == "__main__":
    main()
