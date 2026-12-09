# -*- coding: utf-8 -*-
"""引文句「上标超文献表编号」定点清理（T-20261209-CSPAN-CAP）。

开关已改为默认开启（`metapy/cspan.py: _SUP_OVER_CAP_OK = KCI_CSPAN_SUP_CAP == "0"`）。
本脚本把新规则应用到存量：临时根重跑 cspan，**只接受「纯删除」**的结果
（新标记集合必须是旧集合的子集，且新增为空），因此不可能凭空多出引文。

默认 dry-run；--apply 才写。备份 coordination/backups/T-20261209-CSPAN-CAP/<zone>/<doc>/。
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
from metapy import cspan as C  # noqa: E402
import direct_accuracy as da  # noqa: E402

TASK = "T-20261209-CSPAN-CAP"
BACKUP = os.path.join(ROOT, "coordination", "backups", TASK)
AUDIT = os.path.join(ROOT, "coordination", "audit", "20261209-cspan-cap.jsonl")
ROOTS = (("A", os.path.join(ROOT, "out")), ("B", os.path.join(ROOT, "zones", "zone_b", "out")))


def sha(fp):
    with io.open(fp, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def val(meta, key):
    v = (meta or {}).get(key)
    return v.get("value") if isinstance(v, dict) else v


def marks(xs):
    """引文标记集合：编号 + 年份（与 eval 同口径）。"""
    num, year = set(), set()
    for x in da.els(xs):
        for tok in str(x).replace("，", ",").replace("、", ",").split(","):
            for n in __import__("re").findall(r"\d+", tok):
                v = int(n)
                if 1900 <= v <= 2030:
                    year.add(v)
                elif 1 <= v <= 999:
                    num.add(v)
    return num, year


def rerun(dd, doc):
    old = json.load(io.open(os.path.join(dd, "metadata.json"), encoding="utf-8"))
    tmp = tempfile.mkdtemp(prefix="cspan_")
    try:
        dst = os.path.join(tmp, doc)
        os.makedirs(dst, exist_ok=True)
        shutil.copy2(os.path.join(dd, "metadata.json"), os.path.join(dst, "metadata.json"))
        for sub in ("unified", "merged", "pages"):
            s = os.path.join(dd, sub)
            if os.path.isdir(s):
                subprocess.run(["cmd", "/c", "mklink", "/J", os.path.join(dst, sub), s],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        C.cspan_doc(doc, tmp)
        new = json.load(io.open(os.path.join(dst, "metadata.json"), encoding="utf-8"))
        return old, new
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    todo, skipped = [], {}
    for _zone, root in ROOTS:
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
            o_sp, n_sp = val(o_meta, "citation_spans") or [], val(n_meta, "citation_spans") or []
            if o_sp == n_sp:
                continue
            on, oy = marks(o_sp)
            nn, ny = marks(n_sp)
            if (nn - on) or (ny - oy):
                skipped["不是纯删除"] = skipped.get("不是纯删除", 0) + 1
                continue
            if not (on - nn) and not (oy - ny):
                skipped["标记集未变(仅文本差异)"] = skipped.get("标记集未变(仅文本差异)", 0) + 1
                continue
            diff = set(k for k in set(o_meta) | set(n_meta)
                       if o_meta.get(k) != n_meta.get(k)) - {"generated", "citation_spans"}
            if diff:
                skipped["其它字段变化"] = skipped.get("其它字段变化", 0) + 1
                continue
            todo.append((_zone, doc, dd, len(on) - len(nn), len(oy) - len(ny)))
    print("纯删除候选 %d 篇（去掉编号 %d 个 / 年份 %d 个）; 跳过 %s"
          % (len(todo), sum(x[3] for x in todo), sum(x[4] for x in todo),
             json.dumps(skipped, ensure_ascii=False, sort_keys=True)))
    for z, d, _dd, a1, a2 in todo[:10]:
        print("  %-50s -%d 编号 -%d 年份" % (d[:50], a1, a2))
    if not a.apply:
        print("(dry-run，加 --apply 才写)")
        return
    man = {"task": TASK, "created": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "docs": []}
    done = 0
    for zone, doc, dd, a1, a2 in todo:
        src = os.path.join(dd, "metadata.json")
        bdir = os.path.join(BACKUP, zone, doc)
        os.makedirs(bdir, exist_ok=True)
        shutil.copy2(src, os.path.join(bdir, "metadata.json"))
        man["docs"].append({"doc": doc, "zone": zone, "minus_num": a1, "minus_year": a2,
                            "sha256": sha(os.path.join(bdir, "metadata.json"))})
        _, n_meta = rerun(dd, doc)
        meta = json.load(io.open(src, encoding="utf-8"))
        if isinstance(meta.get("citation_spans"), dict):
            meta["citation_spans"]["value"] = val(n_meta, "citation_spans")
        else:
            meta["citation_spans"] = n_meta.get("citation_spans")
        tmp = src + ".tmp"
        with io.open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(meta, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, src)
        done += 1
    with io.open(os.path.join(BACKUP, "MANIFEST.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(man, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")
    with io.open(os.path.join(BACKUP, "RESTORE.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# 恢复 %s\n\n只改了 citation_spans（纯删除超文献表编号的上标）。\n\n"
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
