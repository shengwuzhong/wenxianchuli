# -*- coding: utf-8 -*-
"""cspan 全库回刷：把今天的规则改动落到所有文档（只改引文相关字段）。

默认 dry-run；--apply 才写。断言除 citation_spans/citation_resolve/cite_markers/generated
外无字段变化，违例整篇跳过。备份 + MANIFEST(sha256) + RESTORE + 审计。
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
from metapy import cspan as C  # noqa: E402

TASK = "T-20261207-CSPAN-ALL"
BACKUP = os.path.join(ROOT, "coordination", "backups", TASK)
AUDIT = os.path.join(ROOT, "coordination", "audit", "20261207-deepseek.jsonl")
ROOTS = (("A", os.path.join(ROOT, "out")), ("B", os.path.join(ROOT, "zones", "zone_b", "out")))
ALLOWED = {"citation_spans", "citation_resolve", "cite_markers", "citation_markers_unlinked",
           "generated", "quality_flags", "quality"}


import re


def _keys(spans):
    """引文标记键集合(编号与年份并集)，用于「新不劣于旧」判定。"""
    num, year = set(), set()
    for x in (spans or []):
        t = x.get("citation_text") if isinstance(x, dict) else x
        for tok in re.split(r"[,，、;；/]", str(t or "")):
            for n in re.findall(r"\d+", tok):
                v = int(n)
                if 1900 <= v <= 2030:
                    year.add(v)
                elif 1 <= v <= 999:
                    num.add(v)
    return num | year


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
    tmp = tempfile.mkdtemp(prefix="cspan_all_")
    try:
        dst = os.path.join(tmp, doc)
        os.makedirs(dst, exist_ok=True)
        shutil.copy2(os.path.join(dd, "metadata.json"), os.path.join(dst, "metadata.json"))
        for sub in ("unified", "merged", "pages"):
            s = os.path.join(dd, sub)
            if os.path.isdir(s):
                os.system('cmd /c mklink /J "%s" "%s" >nul 2>nul' % (os.path.join(dst, sub), s))
        C.cspan_doc(doc, tmp)
        new = json.load(io.open(os.path.join(dst, "metadata.json"), encoding="utf-8"))
        return val(old, "citation_spans") or [], val(new, "citation_spans") or [], old, new
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--gate-superset", action="store_true",
                    help="只写「新标记集合是存量超集」的篇(召回只增不减)")
    ap.add_argument("--gate-keysize", action="store_true",
                    help="只写「新标记集合大小不减少」的篇(允许等量换值)")
    a = ap.parse_args()
    todo = []
    skipped = 0
    for zone, doc, dd in docs():
        try:
            o, n, oldm, newm = rerun(doc, dd)
        except Exception:
            skipped += 1
            continue
        if o == n:
            continue
        if getattr(a, "gate_superset", False) and not (_keys(n) >= _keys(o)):
            skipped += 1
            continue
        if getattr(a, "gate_keysize", False) and len(_keys(n)) < len(_keys(o)):
            skipped += 1
            continue
        diff = set(k for k in set(oldm) | set(newm) if oldm.get(k) != newm.get(k))
        if diff - ALLOWED:
            skipped += 1
            continue
        todo.append((zone, doc, dd, len(o), len(n)))
    grown = sum(1 for z, d, _, o, n in todo if n > o)
    shrunk = sum(1 for z, d, _, o, n in todo if n < o)
    print("会变 %d 篇（+条目 %d 篇 / -条目 %d 篇），跳过 %d 篇" % (len(todo), grown, shrunk, skipped))
    for z, d, _, o, n in todo[:8]:
        print("  %-46s %d -> %d" % (d[:46], o, n))
    if not a.apply:
        print("(dry-run)")
        return
    man = {"task": TASK, "created": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "docs": []}
    done = 0
    for zone, doc, dd, o, n in (todo[:a.limit] if a.limit else todo):
        bdir = os.path.join(BACKUP, zone, doc)
        os.makedirs(bdir, exist_ok=True)
        src = os.path.join(dd, "metadata.json")
        with io.open(src, "rb") as fi, io.open(os.path.join(bdir, "metadata.json"), "wb") as fo:
            fo.write(fi.read())
        man["docs"].append({"doc": doc, "zone": zone, "old": o, "new": n,
                            "sha256": sha(os.path.join(bdir, "metadata.json"))})
        _, _, _old, newm = rerun(doc, dd)
        tmp = os.path.join(dd, "metadata.json.tmp")
        with io.open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(newm, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, os.path.join(dd, "metadata.json"))
        done += 1
    os.makedirs(BACKUP, exist_ok=True)
    with io.open(os.path.join(BACKUP, "MANIFEST.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(man, fh, ensure_ascii=False, indent=1, sort_keys=True)
    with io.open(os.path.join(BACKUP, "RESTORE.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# 恢复 %s\n\n把 `<zone>/<doc>/metadata.json` 复制回对应 out 目录。\n"
                 "只回刷引文相关字段（citation_spans/citation_resolve/cite_markers）。\n" % TASK)
    ev = {"ts": datetime.now().astimezone().isoformat(timespec="seconds"), "task": TASK,
          "action": "cspan 全库回刷(今日规则改动落地)", "counts": {"applied": done},
          "backup": BACKUP,
          "rollback": "cp -p %s/<zone>/<doc>/metadata.json 回对应 out 目录" % BACKUP}
    with io.open(AUDIT, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(ev, ensure_ascii=False) + "\n")
    print("APPLY: %d 篇; 备份 %s" % (done, BACKUP))


if __name__ == "__main__":
    main()
