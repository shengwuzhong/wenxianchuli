# -*- coding: utf-8 -*-
"""参考文献「编号粘进首作者」**原地**修补（T-20261209-REFS-ENTRYNUM-INPLACE）。

与 apply_refs.py 的差别：**不重跑 refs 阶段**，只对已有 entries 的作者字符串做剥前缀。
重跑会把此前定点回刷的条目文本冲掉（实测直接重跑 625 篇后，16 类参考文献**值级**
0.436 → 0.391），所以改成原地改字符串。

默认 dry-run；--apply 才写。只动 references[*].authors 的首个元素，
其它字段/其它作者一概不碰。
"""
import argparse
import hashlib
import io
import json
import os
import re
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
sys.path.insert(0, ROOT)
from metapy.refs import _strip_entry_num  # noqa: E402

TASK = "T-20261209-REFS-ENTRYNUM"
BACKUP = os.path.join(ROOT, "coordination", "backups", TASK + "-INPLACE")
AUDIT = os.path.join(ROOT, "coordination", "audit", "20261209-refs-entrynum-inplace.jsonl")
ROOTS = (("A", os.path.join(ROOT, "out")), ("B", os.path.join(ROOT, "zones", "zone_b", "out")))
NUMHEAD = re.compile(u"^[\\[［(（]?\\s*\\d{1,3}\\s*[\\]］)）\\.．、]")


def sha(fp):
    with io.open(fp, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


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
            refs = val(meta, "references")
            if not isinstance(refs, list) or not refs:
                continue
            hit = 0
            for e in refs:
                if not isinstance(e, dict):
                    continue
                ans = e.get("authors")
                if isinstance(ans, list) and ans and isinstance(ans[0], str) \
                        and NUMHEAD.match(ans[0]):
                    hit += 1
            if hit:
                todo.append((zone, doc, dd, hit, len(refs)))
    print("候选 %d 篇 / 粘编号条目 %d 条" % (len(todo), sum(x[3] for x in todo)))
    for z, d, _, h, n in todo[:10]:
        print("  %-50s %d/%d 条" % (d[:50], h, n))
    if not a.apply:
        print("(dry-run，加 --apply 才写)")
        return
    man = {"task": TASK, "created": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "docs": []}
    done = ent = 0
    for zone, doc, dd, hit, n in todo:
        fp = os.path.join(dd, "metadata.json")
        bdir = os.path.join(BACKUP, zone, doc)
        os.makedirs(bdir, exist_ok=True)
        with io.open(fp, "rb") as fi:
            raw = fi.read()
        with io.open(os.path.join(bdir, "metadata.json"), "wb") as fo:
            fo.write(raw)
        meta = json.loads(raw.decode("utf-8"))
        saved = 0
        for e in val(meta, "references") or []:
            if not isinstance(e, dict):
                continue
            ans = e.get("authors")
            if isinstance(ans, list) and ans and isinstance(ans[0], str) and NUMHEAD.match(ans[0]):
                clean = _strip_entry_num(ans[0])
                if clean and clean != ans[0]:
                    ans[0] = clean
                    saved += 1
        if not saved:
            continue
        tmp = fp + ".tmp"
        with io.open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(meta, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, fp)
        man["docs"].append({"doc": doc, "zone": zone, "fixed": saved,
                            "sha256": hashlib.sha256(raw).hexdigest()})
        done += 1
        ent += saved
    with io.open(os.path.join(BACKUP, "MANIFEST.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(man, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")
    with io.open(os.path.join(BACKUP, "RESTORE.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# 恢复 %s\n\n只把 references[*].authors[0] 的前导编号剥掉。\n\n"
                 "把 `coordination/backups/%s/<zone>/<doc>/metadata.json` 复制回对应 out 目录即可。\n"
                 % (TASK, TASK))
    os.makedirs(os.path.dirname(AUDIT), exist_ok=True)
    with io.open(AUDIT, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps({"ts": datetime.now().astimezone().isoformat(timespec="seconds"),
                             "task": TASK, "action": "references 首作者原地剥编号前缀",
                             "docs": done, "entries": ent,
                             "backup": os.path.relpath(BACKUP, ROOT)}, ensure_ascii=False) + "\n")
    print("APPLY %d 篇 / %d 条; 备份 %s" % (done, ent, BACKUP))


if __name__ == "__main__":
    main()
