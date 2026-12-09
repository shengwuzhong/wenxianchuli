# -*- coding: utf-8 -*-
"""LLM 提名产物的实体回填（T-20261209-ENT-LLM）。

与 coordination/eval/entity_apply.py 的差别：**旧的空篇也处理**（那个脚本跳过「三类全空」的篇，
而今天的缺口正是这些篇）。

逐篇硬闸：
  1. 除 datasets/software/funding 外不允许任何字段变化（generated 除外）；
  2. 旧条目必须全部保留（key 集合是子集），只追加新条目；
  3. 新条目必须能在原文定位（entity_doc 已经做了 anchor 定位，这里再要 locations 非空）。

默认 dry-run；--apply 才写。备份 coordination/backups/T-20261209-ENT-LLM/<zone>/<doc>/。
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
from metapy import entity as E  # noqa: E402
import direct_accuracy as da  # noqa: E402

TASK = "T-20261209-ENT-LLM"
BACKUP = os.path.join(ROOT, "coordination", "backups", TASK)
AUDIT = os.path.join(ROOT, "coordination", "audit", "20261209-ent-llm.jsonl")
FIELDS = ("datasets", "software", "funding")
ROOTS = (("A", os.path.join(ROOT, "out"), os.path.join(ROOT, "out_llm_trial")),
         ("B", os.path.join(ROOT, "zones", "zone_b", "out"),
          os.path.join(ROOT, "zones", "zone_b", "out_llm_trial")))


def sha(fp):
    with io.open(fp, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def val(meta, key):
    v = (meta or {}).get(key)
    return v.get("value") if isinstance(v, dict) else v


def key_of(x):
    if isinstance(x, dict):
        return da.fold(str(x.get("name_model") or x.get("name") or x.get("raw") or ""))
    return da.fold(str(x))


def merge_grow(old, new):
    if not new:
        return None
    ok = set(k for k in (key_of(x) for x in old) if k)
    nk = [key_of(x) for x in new]
    for k in ok:
        if k not in nk:
            return None
    out = list(old)
    have = set(ok)
    for x in new:
        k = key_of(x)
        if k and k not in have:
            out.append(x)
            have.add(k)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    todo = []
    for zone, root, llm_root in ROOTS:
        if not os.path.isdir(root):
            continue
        for doc in sorted(os.listdir(root)):
            dd = os.path.join(root, doc)
            fp = os.path.join(dd, "metadata.json")
            prod = os.path.join(llm_root, "fds_extract", "ner_lite", doc, "ner_lite.json")
            if not (os.path.isfile(fp) and os.path.isfile(prod)):
                continue
            meta = json.load(io.open(fp, encoding="utf-8"))
            llm = json.load(io.open(prod, encoding="utf-8"))
            tmp = tempfile.mkdtemp(prefix="entllm_")
            try:
                dst = os.path.join(tmp, doc)
                os.makedirs(dst, exist_ok=True)
                shutil.copy2(fp, os.path.join(dst, "metadata.json"))
                for sub in ("unified", "merged", "pages"):
                    s = os.path.join(dd, sub)
                    if os.path.isdir(s):
                        subprocess.run(["cmd", "/c", "mklink", "/J", os.path.join(dst, sub), s],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                E.entity_doc(doc, tmp, llm_product=llm)
                new = json.load(io.open(os.path.join(dst, "metadata.json"), encoding="utf-8"))
            except Exception:
                continue
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
            merged = json.loads(json.dumps(meta))
            changed = {}
            for f in FIELDS:
                old = val(meta, f) or []
                cand = val(new, f) or []
                if not cand or len(cand) <= len(old):
                    continue
                mg = merge_grow(old, cand)
                if mg is None or len(mg) <= len(old):
                    continue
                # 新条目必须有原文定位
                add = [x for x in mg if x not in old]
                if isinstance(add[0], dict) and not any(x.get("locations") for x in add):
                    continue
                if isinstance(merged.get(f), dict):
                    merged[f]["value"] = mg
                else:
                    merged[f] = mg
                changed[f] = len(mg) - len(old)
            if not changed:
                continue
            diff = set(k for k in set(meta) | set(merged) if meta.get(k) != merged.get(k))
            if diff - set(FIELDS):
                continue
            todo.append((zone, doc, dd, changed))
    print("会追加实体 %d 篇" % len(todo))
    for z, d, _dd, ch in todo[:15]:
        print("  %-50s %s" % (d[:50], ",".join("%s+%d" % (k, v) for k, v in ch.items())))
    if not a.apply:
        print("(dry-run，加 --apply 才写)")
        return
    man = {"task": TASK, "created": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "docs": []}
    done = 0
    for zone, doc, dd, ch in todo:
        src = os.path.join(dd, "metadata.json")
        bdir = os.path.join(BACKUP, zone, doc)
        os.makedirs(bdir, exist_ok=True)
        shutil.copy2(src, os.path.join(bdir, "metadata.json"))
        man["docs"].append({"doc": doc, "zone": zone, "added": ch,
                            "sha256": sha(os.path.join(bdir, "metadata.json"))})
        meta = json.load(io.open(src, encoding="utf-8"))
        prod = os.path.join([r for z, _r, r in ROOTS if z == zone][0], "fds_extract",
                            "ner_lite", doc, "ner_lite.json")
        llm = json.load(io.open(prod, encoding="utf-8"))
        tmp = tempfile.mkdtemp(prefix="entllm2_")
        try:
            dst = os.path.join(tmp, doc)
            os.makedirs(dst, exist_ok=True)
            shutil.copy2(src, os.path.join(dst, "metadata.json"))
            for sub in ("unified", "merged", "pages"):
                s = os.path.join(dd, sub)
                if os.path.isdir(s):
                    subprocess.run(["cmd", "/c", "mklink", "/J", os.path.join(dst, sub), s],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            E.entity_doc(doc, tmp, llm_product=llm)
            new = json.load(io.open(os.path.join(dst, "metadata.json"), encoding="utf-8"))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        for f in FIELDS:
            if f not in ch:
                continue
            old = val(meta, f) or []
            mine = merge_grow(old, val(new, f) or [])
            if mine and len(mine) > len(old):
                if isinstance(meta.get(f), dict):
                    meta[f]["value"] = mine
                else:
                    meta[f] = mine
        tmpf = src + ".tmp"
        with io.open(tmpf, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(meta, fh, ensure_ascii=False, indent=1)
        os.replace(tmpf, src)
        done += 1
    with io.open(os.path.join(BACKUP, "MANIFEST.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(man, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")
    with io.open(os.path.join(BACKUP, "RESTORE.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# 恢复 %s\n\n只向 datasets/software/funding 追加了实体条目。\n\n"
                 "把 `coordination/backups/%s/<zone>/<doc>/metadata.json` 复制回对应 out 目录即可。\n"
                 % (TASK, TASK))
    os.makedirs(os.path.dirname(AUDIT), exist_ok=True)
    with io.open(AUDIT, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps({"ts": datetime.now().astimezone().isoformat(timespec="seconds"),
                             "task": TASK, "applied": done, "model": "zjlab/DeepSeek-V4.1-Flash",
                             "backup": os.path.relpath(BACKUP, ROOT)}, ensure_ascii=False) + "\n")
    print("APPLY %d 篇; 备份 %s" % (done, BACKUP))


if __name__ == "__main__":
    main()
