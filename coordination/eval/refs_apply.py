# -*- coding: utf-8 -*-
"""refs 定点回刷：把新增的「(1)(2)(3) 带括号编号」等规则应用到存量文档。

规则：默认 dry-run；--apply 才写。写前断言「除 references 外无字段变化」，
违例整篇放弃。备份落主工作区 coordination/backups/<TASK>/<zone>/<doc>/，
含 MANIFEST.json(逐文件 sha256) 与 RESTORE.md；前后各一条审计。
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
from metapy import refs as R  # noqa: E402

TASK = "T-20261207-REF-NUMPAREN"
BACKUP = os.path.join(ROOT, "coordination", "backups", TASK)
AUDIT = os.path.join(ROOT, "coordination", "audit", "20261207-deepseek.jsonl")
ROOTS = (("A", os.path.join(ROOT, "out")), ("B", os.path.join(ROOT, "zones", "zone_b", "out")))


def sha(fp):
    return hashlib.sha256(io.open(fp, "rb").read()).hexdigest()


def val(meta, key):
    v = (meta or {}).get(key)
    return v.get("value") if isinstance(v, dict) else v


def candidates():
    out = []
    for zone, root in ROOTS:
        if not os.path.isdir(root):
            continue
        for doc in sorted(os.listdir(root)):
            dd = os.path.join(root, doc)
            mp = os.path.join(dd, "metadata.json")
            if not os.path.isfile(mp) or not os.path.isdir(os.path.join(dd, "unified")):
                continue
            out.append((zone, doc, dd))
    return out


def rerun(dd, doc):
    """在临时根重跑 refs，返回 (old_refs, new_refs, new_meta)。"""
    old = json.load(io.open(os.path.join(dd, "metadata.json"), encoding="utf-8"))
    tmp = tempfile.mkdtemp(prefix="refs_apply_")
    try:
        dst = os.path.join(tmp, doc)
        os.makedirs(dst, exist_ok=True)
        shutil.copy2(os.path.join(dd, "metadata.json"), os.path.join(dst, "metadata.json"))
        for sub in ("unified", "merged", "pages"):
            s = os.path.join(dd, sub)
            if os.path.isdir(s):
                os.system('cmd /c mklink /J "%s" "%s" >nul 2>nul'
                          % (os.path.join(dst, sub), s))
        R.refs_doc(doc, tmp)
        new = json.load(io.open(os.path.join(dst, "metadata.json"), encoding="utf-8"))
        return val(old, "references") or [], val(new, "references") or [], old, new
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--count-only", action="store_true",
                    help="只回刷条目数发生变化的篇（内容等长变化不动）")
    ap.add_argument("--gate-grow", action="store_true",
                    help="只写「条目数不减少」的篇（防止覆盖掉已有条目）")
    a = ap.parse_args()
    todo = []
    for zone, doc, dd in candidates():
        try:
            o, n, oldm, newm = rerun(dd, doc)
        except Exception as ex:
            print("  ! %s 失败: %s" % (doc, str(ex)[:60]))
            continue
        if o == n:
            continue
        if a.count_only and len(o) == len(n):
            continue
        if a.gate_grow and len(n) < len(o):
            continue
        # 断言: 只有 references 变（generated 是运行时间戳，不作为内容变化）
        diff = set(k for k in set(oldm) | set(newm) if oldm.get(k) != newm.get(k)) - {"generated"}
        if diff - {"references"}:
            print("  ! %s 其它字段也变了(%s), 跳过" % (doc, ",".join(sorted(diff - {"references"}))))
            continue
        todo.append((zone, doc, dd, len(o), len(n)))
    print("候选 %d 篇 references 会变（空->有 %d）"
          % (len(todo), sum(1 for x in todo if x[3] == 0)))
    for z, d, _, o, n in todo[:12]:
        print("  %-46s %d -> %d 条" % (d[:46], o, n))
    if not a.apply:
        print("(dry-run，加 --apply 才写)")
        return
    man = {"task": TASK, "created": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "docs": []}
    done = 0
    for zone, doc, dd, o, n in todo[:a.limit] if a.limit else todo:
        bdir = os.path.join(BACKUP, zone, doc)
        os.makedirs(bdir, exist_ok=True)
        for name in ("metadata.json",):
            src = os.path.join(dd, name)
            with io.open(src, "rb") as fi, io.open(os.path.join(bdir, name), "wb") as fo:
                fo.write(fi.read())
        man["docs"].append({"doc": doc, "zone": zone, "old": o, "new": n,
                            "sha256": sha(os.path.join(bdir, "metadata.json"))})
        _, _, _oldm, newm = rerun(dd, doc)
        tmp = os.path.join(dd, "metadata.json.tmp")
        with io.open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(newm, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, os.path.join(dd, "metadata.json"))
        done += 1
    os.makedirs(BACKUP, exist_ok=True)
    with io.open(os.path.join(BACKUP, "MANIFEST.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(man, fh, ensure_ascii=False, indent=1, sort_keys=True)
    with io.open(os.path.join(BACKUP, "RESTORE.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# 恢复 %s\n\n把 `<zone>/<doc>/metadata.json` 复制回对应 out 目录即可。\n"
                 "只回刷 references 字段；恢复后如需同步引文句，重跑 cspan 阶段。\n" % TASK)
    ev = {"ts": datetime.now().astimezone().isoformat(timespec="seconds"), "task": TASK,
          "action": "refs 定点回刷(编号式带括号等规则)", "counts": {"applied": done},
          "backup": BACKUP,
          "rollback": "cp -p %s/<zone>/<doc>/metadata.json 回对应 out 目录" % BACKUP}
    with io.open(AUDIT, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(ev, ensure_ascii=False) + "\n")
    print("APPLY: %d 篇; 备份 %s" % (done, BACKUP))


if __name__ == "__main__":
    main()
