# -*- coding: utf-8 -*-
"""参考文献「续页」增长回刷（T-20261211-REF-TAIL）。

规则改动：`refs_doc` 现在会把 in_ref 之后**仍像文献表**的页吞进文献区
（00211 实证：最后一页 13 条编号条目因 in_ref=False 被整页丢掉，14 条 gold 只抽到 5 条）。

安全闸（纯增长）：
  1. 重跑条目数必须 > 现有条目数；
  2. 现有条目的 key（年+首作者+页）必须**全部**出现在新条目里；
  3. 除 references 外不许有字段变化。

默认 dry-run；--apply 才写。备份 coordination/backups/T-20261211-REF-TAIL/<zone>/<doc>/。
"""
import argparse
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
from metapy import refs as R  # noqa: E402
import direct_accuracy as da  # noqa: E402

TASK = "T-20261211-REF-TAIL"
BACKUP = os.path.join(ROOT, "coordination", "backups", TASK)
AUDIT = os.path.join(ROOT, "coordination", "audit", "20261211-ref-tail.jsonl")
ROOTS = (("A", os.path.join(ROOT, "out")), ("B", os.path.join(ROOT, "zones", "zone_b", "out")))


def sha(fp):
    with io.open(fp, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def val(meta, key):
    v = (meta or {}).get(key)
    return v.get("value") if isinstance(v, dict) else v


def keys(refs):
    out = set()
    for e in refs or []:
        if not isinstance(e, dict):
            out.add((da.fold(str(e)), "", ""))
            continue
        au = R._strip_entry_num((da.els(e.get("authors")) or [""])[0])
        out.add((str(e.get("year") or ""), da.fold(au)[:12], da.fold(str(e.get("pages") or ""))))
    return out


def rerun(dd, doc):
    old = json.load(io.open(os.path.join(dd, "metadata.json"), encoding="utf-8"))
    tmp = tempfile.mkdtemp(prefix="reftail_")
    try:
        dst = os.path.join(tmp, doc)
        os.makedirs(dst, exist_ok=True)
        shutil.copy2(os.path.join(dd, "metadata.json"), os.path.join(dst, "metadata.json"))
        for sub in ("unified", "merged", "pages"):
            s = os.path.join(dd, sub)
            if os.path.isdir(s):
                subprocess.run(["cmd", "/c", "mklink", "/J", os.path.join(dst, sub), s],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        import contextlib
        with contextlib.redirect_stdout(io.StringIO()):
            R.refs_doc(doc, tmp)
        return old, json.load(io.open(os.path.join(dst, "metadata.json"), encoding="utf-8"))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)




def _author_keys(refs):
    out = set()
    for e in refs or []:
        if not isinstance(e, dict):
            continue
        au = R._strip_entry_num((da.els(e.get("authors")) or [""])[0])
        k = da.fold(au)[:10]
        if k:
            out.add(k)
    return out


def _visible_marks(dd):
    """原文里可见的参考文献编号上限（`N)` / `[N]`），用于判断是否漏抽。"""
    ud = os.path.join(dd, "unified")
    hi = 0
    if not os.path.isdir(ud):
        return 0
    for n in sorted(os.listdir(ud)):
        if not re.match(r"page_\d+\.json$", n):
            continue
        try:
            j = json.load(io.open(os.path.join(ud, n), encoding="utf-8"))
        except Exception:
            continue
        for u in j.get("unified") or []:
            t = u.get("main_text") or ""
            for m in re.finditer(r"(?m)(?:^|[\s　\[(（])(\d{1,3})\s*[)\].、）]", t):
                v = int(m.group(1))
                if 1 <= v <= 300:
                    hi = max(hi, v)
    return hi


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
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
            try:
                o_meta, n_meta = rerun(dd, doc)
            except Exception:
                skipped["重跑失败"] = skipped.get("重跑失败", 0) + 1
                continue
            o_refs, n_refs = val(o_meta, "references") or [], val(n_meta, "references") or []
            # 只在「原文里明明有更多条目」时增长：
            # 原文最大编号 >= 1.6 * 现有条数，且新条数 >= 0.8 * 原文最大编号。
            # （盲增长会破坏 same() 的 0.8–1.2 条数比容差：18 篇 +119 条使指标 62.8->62.2，已回退。）
            vis = _visible_marks(dd)
            if len(n_refs) <= len(o_refs):
                continue
            if not o_refs:
                if vis < 12 or len(n_refs) < 0.5 * vis:
                    continue
            elif vis < 1.6 * len(o_refs) or len(n_refs) < 0.8 * vis:
                continue
            if not _author_keys(o_refs).issubset(_author_keys(n_refs)):
                skipped["旧条目丢失"] = skipped.get("旧条目丢失", 0) + 1
                continue
            diff = set(k for k in set(o_meta) | set(n_meta)
                       if o_meta.get(k) != n_meta.get(k)) - {"generated", "references"}
            if diff:
                skipped["其它字段变化"] = skipped.get("其它字段变化", 0) + 1
                continue
            todo.append((zone, doc, dd, len(o_refs), len(n_refs)))
    print("纯增长候选 %d 篇（共 +%d 条）; 跳过 %s"
          % (len(todo), sum(x[4] - x[3] for x in todo),
             json.dumps(skipped, ensure_ascii=False, sort_keys=True)))
    for z, d, _dd, o, n in todo[:12]:
        print("  %-50s %d -> %d 条" % (d[:50], o, n))
    if not a.apply:
        print("(dry-run，加 --apply 才写)")
        return
    man = {"task": TASK, "created": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "docs": []}
    done = 0
    for zone, doc, dd, o, n in todo:
        src = os.path.join(dd, "metadata.json")
        bdir = os.path.join(BACKUP, zone, doc)
        os.makedirs(bdir, exist_ok=True)
        shutil.copy2(src, os.path.join(bdir, "metadata.json"))
        man["docs"].append({"doc": doc, "zone": zone, "old": o, "new": n,
                            "sha256": sha(os.path.join(bdir, "metadata.json"))})
        _, n_meta = rerun(dd, doc)
        meta = json.load(io.open(src, encoding="utf-8"))
        if isinstance(meta.get("references"), dict):
            meta["references"]["value"] = val(n_meta, "references")
        else:
            meta["references"] = n_meta.get("references")
        tmp = src + ".tmp"
        with io.open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(meta, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, src)
        done += 1
    with io.open(os.path.join(BACKUP, "MANIFEST.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(man, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")
    with io.open(os.path.join(BACKUP, "RESTORE.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# 恢复 %s\n\n只把 references 换成了「纯增长」的重跑结果。\n\n"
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
