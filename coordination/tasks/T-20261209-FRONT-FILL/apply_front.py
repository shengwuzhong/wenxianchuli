# -*- coding: utf-8 -*-
"""作者/机构「空 → 有」定点回填（T-20261209-FRONT-FILL）。

只处理当前 authors（或 affiliations）为空的篇：临时根重跑 front，把新值填进去。
写回时只赋原本为空的字段，其它字段一律保留现值（front 重跑会顺带改 title 等，不能整体覆盖）。

默认 dry-run；--apply 才写。备份 coordination/backups/T-20261209-FRONT-FILL/<zone>/<doc>/。
"""
import argparse
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
from metapy import front as F  # noqa: E402
import direct_accuracy as da  # noqa: E402

TASK = "T-20261209-FRONT-FILL"
BACKUP = os.path.join(ROOT, "coordination", "backups", TASK)
AUDIT = os.path.join(ROOT, "coordination", "audit", "20261209-front-fill.jsonl")
ROOTS = (("A", os.path.join(ROOT, "out")), ("B", os.path.join(ROOT, "zones", "zone_b", "out")))


def val(meta, key):
    v = (meta or {}).get(key)
    return v.get("value") if isinstance(v, dict) else v


def has_star_line(dd):
    """首页是否存在『★ 姓名 (所属) …』式作者行——本批回填的结构前提。
    没有这个结构的篇（会告/目次/正文页）不填，避免把「化学プラントの安全対策」这类当作者。"""
    fp = os.path.join(dd, "unified", "page_0.json")
    if not os.path.isfile(fp):
        return False
    try:
        j = json.load(io.open(fp, encoding="utf-8"))
    except Exception:
        return False
    for u in j.get("unified") or []:
        for ln in (u.get("main_text") or "").split("\n"):
            if F._STAR_MARK.match(ln.strip()) and len(F.parse_star_affil_line(ln.strip())) >= 1:
                return True
    return False


def sha(fp):
    with io.open(fp, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def rerun(dd, doc):
    tmp = tempfile.mkdtemp(prefix="frontfill_")
    try:
        dst = os.path.join(tmp, doc)
        os.makedirs(dst, exist_ok=True)
        shutil.copy2(os.path.join(dd, "metadata.json"), os.path.join(dst, "metadata.json"))
        for sub in ("unified", "merged", "pages", "raw"):
            s = os.path.join(dd, sub)
            if os.path.isdir(s):
                subprocess.run(["cmd", "/c", "mklink", "/J", os.path.join(dst, sub), s],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        F.front_doc(doc, tmp)
        return json.load(io.open(os.path.join(dst, "metadata.json"), encoding="utf-8"))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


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
            if not (os.path.isfile(os.path.join(dd, "metadata.json"))
                    and os.path.isdir(os.path.join(dd, "unified"))):
                continue
            old = json.load(io.open(os.path.join(dd, "metadata.json"), encoding="utf-8"))
            lack_au = not da.els(val(old, "authors"))
            lack_af = not da.els(val(old, "affiliations"))
            if not (lack_au or lack_af):
                continue
            if not has_star_line(dd):
                continue
            try:
                new = rerun(dd, doc)
            except Exception:
                continue
            au = da.els(val(new, "authors")) if lack_au else []
            af = da.els(val(new, "affiliations")) if lack_af else []
            if not au and not af:
                continue
            todo.append((zone, doc, dd, lack_au and bool(au), lack_af and bool(af), au[:2], af[:2]))
    print("候选 %d 篇" % len(todo))
    for z, d, _, au, af, sa, sf in todo[:20]:
        print("  %-46s 作者%s 机构%s | %s %s" % (d[:46], "+" if au else "-", "+" if af else "-",
                                             str(sa)[:26], str(sf)[:26]))
    if not a.apply:
        print("(dry-run，加 --apply 才写)")
        return
    man = {"task": TASK, "created": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "docs": []}
    done = 0
    for zone, doc, dd, au, af, _a, _b in todo:
        src = os.path.join(dd, "metadata.json")
        bdir = os.path.join(BACKUP, zone, doc)
        os.makedirs(bdir, exist_ok=True)
        shutil.copy2(src, os.path.join(bdir, "metadata.json"))
        man["docs"].append({"doc": doc, "zone": zone, "authors": au, "affiliations": af,
                            "sha256": sha(os.path.join(bdir, "metadata.json"))})
        new = rerun(dd, doc)
        cur = json.load(io.open(src, encoding="utf-8"))
        if au and not da.els(val(cur, "authors")):
            cur["authors"] = new.get("authors")
        if af and not da.els(val(cur, "affiliations")):
            cur["affiliations"] = new.get("affiliations")
        tmp = src + ".tmp"
        with io.open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(cur, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, src)
        done += 1
    with io.open(os.path.join(BACKUP, "MANIFEST.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(man, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")
    with io.open(os.path.join(BACKUP, "RESTORE.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# 恢复 %s\n\n只填了原本为空的 authors/affiliations。\n\n"
                 "把 `coordination/backups/%s/<zone>/<doc>/metadata.json` 复制回对应 out 目录即可。\n"
                 % (TASK, TASK))
    os.makedirs(os.path.dirname(AUDIT), exist_ok=True)
    with io.open(AUDIT, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps({"ts": datetime.now().astimezone().isoformat(timespec="seconds"),
                             "task": TASK, "applied": done,
                             "backup": os.path.relpath(BACKUP, ROOT)}, ensure_ascii=False) + "\n")
    print("APPLY %d 篇; 备份 %s" % (done, BACKUP))


if __name__ == "__main__":
    main()
