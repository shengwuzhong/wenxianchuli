# -*- coding: utf-8 -*-
"""参考文献「条目编号粘进首作者」定点回刷（T-20261209-REFS-ENTRYNUM）。

缺陷：`1) 半谷高久…` 的 `1)` 留在首作者里 → key 变成 `1半谷高久`，与 gold 对不上。
全库 63 篇 / 301 条。修法：`refs._strip_entry_num()`（切分时剥 `[n]`/`(n)`/`n)`/`n.`）。

只回刷**确有该缺陷的篇**，且逐篇硬闸：
  1. 除 references 外无字段差异（generated 除外）；
  2. 旧条目 key 集合必须是新 key 集合的子集（不许丢条目）；
  3. 新条目数 >= 旧条目数。

默认 dry-run；--apply 才写。备份 coordination/backups/T-20261209-REFS-ENTRYNUM/<zone>/<doc>/。
"""
import argparse
import hashlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
from metapy import refs as R  # noqa: E402
import direct_accuracy as da  # noqa: E402

TASK = "T-20261209-REFS-ENTRYNUM"
BACKUP = os.path.join(ROOT, "coordination", "backups", TASK)
AUDIT = os.path.join(ROOT, "coordination", "audit", "20261209-refs-entrynum.jsonl")
ROOTS = (("A", os.path.join(ROOT, "out")), ("B", os.path.join(ROOT, "zones", "zone_b", "out")))
NUMHEAD = re.compile(u"^[\\[［(（]?\\s*\\d{1,3}\\s*[\\]］)）\\.．、]")


def sha(fp):
    with io.open(fp, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def val(meta, key):
    v = (meta or {}).get(key)
    return v.get("value") if isinstance(v, dict) else v


def keys(refs):
    """条目 key（年+首作者+页）。首作者先剥编号前缀——否则「修复前 vs 修复后」的 key
    永远不相等, 闸门 2（不许丢条目）会把所有候选取消（本轮实测 1035 篇误杀）。"""
    out = set()
    for e in refs or []:
        if not isinstance(e, dict):
            out.add((da.fold(str(e)), "", ""))
            continue
        au = R._strip_entry_num((da.els(e.get("authors")) or [""])[0])
        out.add((str(e.get("year") or ""), da.fold(au)[:12],
                 da.fold(str(e.get("pages") or ""))))
    return out


def rerun(dd, doc):
    old = json.load(io.open(os.path.join(dd, "metadata.json"), encoding="utf-8"))
    tmp = tempfile.mkdtemp(prefix="refsn_")
    try:
        dst = os.path.join(tmp, doc)
        os.makedirs(dst, exist_ok=True)
        shutil.copy2(os.path.join(dd, "metadata.json"), os.path.join(dst, "metadata.json"))
        for sub in ("unified", "merged", "pages"):
            s = os.path.join(dd, sub)
            if os.path.isdir(s):
                os.system('cmd /c mklink /J "%s" "%s" >nul 2>nul' % (os.path.join(dst, sub), s))
        import contextlib
        with contextlib.redirect_stdout(io.StringIO()):
            R.refs_doc(doc, tmp)
        new = json.load(io.open(os.path.join(dst, "metadata.json"), encoding="utf-8"))
        return old, new
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    todo, skipped = [], {}
    for zone, root in ROOTS:
        if not os.path.isdir(root):
            continue
        for doc in sorted(os.listdir(root)):
            dd = os.path.join(root, doc)
            if not (os.path.isfile(os.path.join(dd, "metadata.json"))
                    and os.path.isdir(os.path.join(dd, "unified"))):
                continue
            old = json.load(io.open(os.path.join(dd, "metadata.json"), encoding="utf-8"))
            refs = val(old, "references") or []
            bad = 0
            for e in refs:
                if isinstance(e, dict):
                    for au in da.els(e.get("authors"))[:1]:
                        if NUMHEAD.match(au or ""):
                            bad += 1
            if not bad:
                continue
            try:
                o_meta, n_meta = rerun(dd, doc)
            except Exception as ex:
                skipped["rerun 失败"] = skipped.get("rerun 失败", 0) + 1
                continue
            diff = set(k for k in set(o_meta) | set(n_meta) if o_meta.get(k) != n_meta.get(k)) - {"generated"}
            if diff - {"references"}:
                skipped["其它字段变化"] = skipped.get("其它字段变化", 0) + 1
                continue
            o_refs, n_refs = val(o_meta, "references") or [], val(n_meta, "references") or []
            if len(n_refs) < len(o_refs):
                skipped["条目变少"] = skipped.get("条目变少", 0) + 1
                continue
            ko, kn = keys(o_refs), keys(n_refs)
            if not ko.issubset(kn):
                skipped["旧条目丢失"] = skipped.get("旧条目丢失", 0) + 1
                continue
            if o_refs == n_refs:
                skipped["无变化"] = skipped.get("无变化", 0) + 1
                continue
            todo.append((zone, doc, dd, bad, len(o_refs), len(n_refs)))
    print("候选 %d 篇（当前仍有编号粘作者）; 跳过: %s"
          % (len(todo), json.dumps(skipped, ensure_ascii=False, sort_keys=True)))
    for z, d, _, bad, o, n in todo[:15]:
        print("  %-48s 粘编号 %2d 条  refs %d -> %d" % (d[:48], bad, o, n))
    if not a.apply:
        print("(dry-run，加 --apply 才写)")
        return
    man = {"task": TASK, "created": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "docs": []}
    done = 0
    for zone, doc, dd, bad, o, n in (todo[:a.limit] if a.limit else todo):
        bdir = os.path.join(BACKUP, zone, doc)
        os.makedirs(bdir, exist_ok=True)
        src = os.path.join(dd, "metadata.json")
        shutil.copy2(src, os.path.join(bdir, "metadata.json"))
        man["docs"].append({"doc": doc, "zone": zone, "numhead": bad, "old": o, "new": n,
                            "sha256": sha(os.path.join(bdir, "metadata.json"))})
        _, n_meta = rerun(dd, doc)
        tmp = src + ".tmp"
        with io.open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(n_meta, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, src)
        done += 1
    with io.open(os.path.join(BACKUP, "MANIFEST.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(man, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")
    with io.open(os.path.join(BACKUP, "RESTORE.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# 恢复 %s\n\n只改了 metadata.json 的 references 字段（剥条目编号前缀）。\n\n"
                 "把 `coordination/backups/%s/<zone>/<doc>/metadata.json` 复制回对应 out 目录即可；\n"
                 "恢复后重跑 cspan（引文句）以同步。\n" % (TASK, TASK))
    os.makedirs(os.path.dirname(AUDIT), exist_ok=True)
    with io.open(AUDIT, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps({"ts": datetime.now().astimezone().isoformat(timespec="seconds"),
                             "task": TASK, "cmd": " ".join(sys.argv), "applied": done,
                             "backup": os.path.relpath(BACKUP, ROOT),
                             "rollback": "见 %s/RESTORE.md" % os.path.relpath(BACKUP, ROOT)},
                            ensure_ascii=False) + "\n")
    print("APPLY %d 篇; 备份 %s" % (done, BACKUP))


if __name__ == "__main__":
    main()
