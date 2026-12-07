# -*- coding: utf-8 -*-
"""cspan 定点回刷：对 references 刚回刷过的文档重跑引文句阶段。

默认 dry-run；--apply 才写。写前断言「除 citation_spans 外无字段变化」，
违例整篇放弃。备份落主工作区 coordination/backups/<TASK>/<zone>/<doc>/。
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

TASK = "T-20261207-CSPAN-AFTER-REFS"
BACKUP = os.path.join(ROOT, "coordination", "backups", TASK)
AUDIT = os.path.join(ROOT, "coordination", "audit", "20261207-deepseek.jsonl")
REFS_BACKUP = os.path.join(ROOT, "coordination", "backups", "T-20261207-REF-NUMPAREN", "MANIFEST.json")
ROOTS = (("A", os.path.join(ROOT, "out")), ("B", os.path.join(ROOT, "zones", "zone_b", "out")))
ALLOWED_DIFF = {"citation_spans", "cite_markers", "generated"}


def sha(fp):
    return hashlib.sha256(io.open(fp, "rb").read()).hexdigest()


def val(meta, key):
    v = (meta or {}).get(key)
    return v.get("value") if isinstance(v, dict) else v


def targets():
    man = json.load(io.open(REFS_BACKUP, encoding="utf-8"))
    out = []
    roots = dict(ROOTS)
    for d in man.get("docs") or []:
        dd = os.path.join(roots[d["zone"]], d["doc"])
        if os.path.isfile(os.path.join(dd, "metadata.json")) and os.path.isdir(os.path.join(dd, "unified")):
            out.append((d["zone"], d["doc"], dd))
    return out


def rerun(doc, dd):
    old = json.load(io.open(os.path.join(dd, "metadata.json"), encoding="utf-8"))
    tmp = tempfile.mkdtemp(prefix="cspan_apply_")
    try:
        dst = os.path.join(tmp, doc)
        os.makedirs(dst, exist_ok=True)
        shutil.copy2(os.path.join(dd, "metadata.json"), os.path.join(dst, "metadata.json"))
        for sub in ("unified", "merged", "pages"):
            s = os.path.join(dd, sub)
            if os.path.isdir(s):
                os.system('cmd /c mklink /J "%s" "%s" >nul 2>nul'
                          % (os.path.join(dst, sub), s))
        C.cspan_doc(doc, tmp)
        new = json.load(io.open(os.path.join(dst, "metadata.json"), encoding="utf-8"))
        return val(old, "citation_spans") or [], val(new, "citation_spans") or [], old, new
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    todo = []
    for zone, doc, dd in targets():
        try:
            o, n, oldm, newm = rerun(doc, dd)
        except Exception as ex:
            print("  ! %s 失败: %s" % (doc, str(ex)[:60]))
            continue
        diff = set(k for k in set(oldm) | set(newm) if oldm.get(k) != newm.get(k))
        if diff - ALLOWED_DIFF:
            print("  ! %s 其它字段也变了(%s), 跳过" % (doc, ",".join(sorted(diff - ALLOWED_DIFF))))
            continue
        if o == n:
            continue
        todo.append((zone, doc, dd, len(o), len(n)))
    print("候选 %d 篇 citation_spans 会变（空->有 %d）"
          % (len(todo), sum(1 for x in todo if x[3] == 0)))
    for z, d, _, o, n in todo[:10]:
        print("  %-46s %d -> %d 条" % (d[:46], o, n))
    if not a.apply:
        print("(dry-run，加 --apply 才写)")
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
        _, _, _oldm, newm = rerun(doc, dd)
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
                 "只回刷 citation_spans；恢复后如需同步参考文献，先回退 REF-NUMPAREN 再重跑 refs。\n" % TASK)
    ev = {"ts": datetime.now().astimezone().isoformat(timespec="seconds"), "task": TASK,
          "action": "cspan 定点回刷(references 更新后)", "counts": {"applied": done},
          "backup": BACKUP,
          "rollback": "cp -p %s/<zone>/<doc>/metadata.json 回对应 out 目录" % BACKUP}
    with io.open(AUDIT, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(ev, ensure_ascii=False) + "\n")
    print("APPLY: %d 篇; 备份 %s" % (done, BACKUP))


if __name__ == "__main__":
    main()
