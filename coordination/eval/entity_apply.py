# -*- coding: utf-8 -*-
"""实体增长回刷：块类型放宽后，只“追加”新实体，不删除既有条目。默认 dry-run。

对每篇：重跑 entity（带存量 LLM 产物）→ 对 datasets/software/funding 三个列表做
「键集合超集」合并：仅当新列表包含全部旧条目时才追加新条目；否则整篇跳过。
写盘断言：只有 datasets/software/funding 变化。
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
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
import direct_accuracy as da  # noqa: E402
from metapy import entity as E  # noqa: E402

TASK = "T-20261208-ENT-BLOCKS"
BACKUP = os.path.join(ROOT, "coordination", "backups", TASK)
AUDIT = os.path.join(ROOT, "coordination", "audit", "20261208-deepseek.jsonl")
ROOTS = (("A", os.path.join(ROOT, "out")), ("B", os.path.join(ROOT, "zones", "zone_b", "out")))
LLM = {"A": os.path.join(ROOT, "out_llm_trial"), "B": os.path.join(ROOT, "zones", "zone_b", "out_llm_trial")}
FIELDS = ("datasets", "software", "funding")


def sha(fp):
    return hashlib.sha256(io.open(fp, "rb").read()).hexdigest()


def val(meta, key):
    v = (meta or {}).get(key)
    return v.get("value") if isinstance(v, dict) else v


def key_of(x):
    if isinstance(x, dict):
        return da.fold(str(x.get("name_model") or x.get("name") or x.get("raw") or ""))
    return da.fold(str(x))


def merge_grow(old, new):
    """旧条目全部保留；new 里多出来的条目追加。键集合不是超集时返回 None。"""
    if not new:
        return None
    ok = set(k for k in (key_of(x) for x in old) if k)
    nk = [key_of(x) for x in new]
    for k in ok:
        if k not in nk:
            return None
    out = list(old)
    have = set(k for k in ok)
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
    for zone, root in ROOTS:
        if not os.path.isdir(root):
            continue
        for doc in sorted(os.listdir(root)):
            dd = os.path.join(root, doc)
            fp = os.path.join(dd, "metadata.json")
            if not os.path.isfile(fp):
                continue
            meta = json.load(io.open(fp, encoding="utf-8"))
            if not any(val(meta, f) for f in FIELDS):
                continue          # 只处理已有实体的篇（空篇另议）
            tmp = tempfile.mkdtemp(prefix="ent_apply_")
            try:
                dst = os.path.join(tmp, doc)
                os.makedirs(dst, exist_ok=True)
                shutil.copy2(fp, os.path.join(dst, "metadata.json"))
                for sub in ("unified", "merged", "pages"):
                    s = os.path.join(dd, sub)
                    if os.path.isdir(s):
                        os.system('cmd /c mklink /J "%s" "%s" >nul 2>nul' % (os.path.join(dst, sub), s))
                prod = os.path.join(LLM[zone], "fds_extract", "ner_lite", doc, "ner_lite.json")
                llm = json.load(io.open(prod, encoding="utf-8")) if os.path.isfile(prod) else None
                E.entity_doc(doc, tmp, llm_product=llm)
                new = json.load(io.open(os.path.join(dst, "metadata.json"), encoding="utf-8"))
            except Exception:
                shutil.rmtree(tmp, ignore_errors=True)
                continue
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
            merged = json.loads(json.dumps(meta))
            changed = []
            for f in FIELDS:
                old = val(meta, f) or []
                cand = val(new, f) or []
                mg = merge_grow(old, cand) if len(cand) > len(old) else None
                if mg is not None and len(mg) > len(old):
                    if isinstance(merged.get(f), dict):
                        merged[f]["value"] = mg
                    else:
                        merged[f] = mg
                    changed.append(f)
            if not changed:
                continue
            diff = set(k for k in set(meta) | set(merged) if meta.get(k) != merged.get(k))
            if diff - set(FIELDS):
                continue
            todo.append((zone, doc, dd, changed, len(diff)))
    print("会追加实体 %d 篇" % len(todo))
    for z, d, _, ch, _ in todo[:8]:
        print("  %-46s %s" % (d[:46], ",".join(ch)))
    if not a.apply:
        print("(dry-run)")
        return
    man = {"task": TASK, "created": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "docs": []}
    done = 0
    for zone, doc, dd, changed, _ in todo:
        bdir = os.path.join(BACKUP, zone, doc)
        os.makedirs(bdir, exist_ok=True)
        fp = os.path.join(dd, "metadata.json")
        with io.open(fp, "rb") as fi, io.open(os.path.join(bdir, "metadata.json"), "wb") as fo:
            fo.write(fi.read())
        man["docs"].append({"doc": doc, "zone": zone, "fields": changed,
                            "sha256": sha(os.path.join(bdir, "metadata.json"))})
        meta = json.load(io.open(fp, encoding="utf-8"))
        merged = json.loads(json.dumps(meta))
        tmp = tempfile.mkdtemp(prefix="ent_apply2_")
        try:
            dst = os.path.join(tmp, doc)
            os.makedirs(dst, exist_ok=True)
            shutil.copy2(fp, os.path.join(dst, "metadata.json"))
            for sub in ("unified", "merged", "pages"):
                s = os.path.join(dd, sub)
                if os.path.isdir(s):
                    os.system('cmd /c mklink /J "%s" "%s" >nul 2>nul' % (os.path.join(dst, sub), s))
            prod = os.path.join(LLM[zone], "fds_extract", "ner_lite", doc, "ner_lite.json")
            llm = json.load(io.open(prod, encoding="utf-8")) if os.path.isfile(prod) else None
            E.entity_doc(doc, tmp, llm_product=llm)
            new = json.load(io.open(os.path.join(dst, "metadata.json"), encoding="utf-8"))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        for f in FIELDS:
            old = val(meta, f) or []
            cand = val(new, f) or []
            mg = merge_grow(old, cand) if len(cand) > len(old) else None
            if mg is not None and len(mg) > len(old):
                if isinstance(merged.get(f), dict):
                    merged[f]["value"] = mg
                else:
                    merged[f] = mg
        tmpf = os.path.join(dd, "metadata.json.tmp")
        with io.open(tmpf, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(merged, fh, ensure_ascii=False, indent=1)
        os.replace(tmpf, fp)
        done += 1
    os.makedirs(BACKUP, exist_ok=True)
    with io.open(os.path.join(BACKUP, "MANIFEST.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(man, fh, ensure_ascii=False, indent=1, sort_keys=True)
    with io.open(os.path.join(BACKUP, "RESTORE.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# 恢复 %s\n\n把 `<zone>/<doc>/metadata.json` 复制回对应 out 目录。\n"
                 "本次只追加 datasets/software/funding 条目。\n" % TASK)
    ev = {"ts": datetime.now().astimezone().isoformat(timespec="seconds"), "task": TASK,
          "action": "实体增长回刷(块类型放宽)", "counts": {"applied": done}, "backup": BACKUP,
          "rollback": "cp -p %s/<zone>/<doc>/metadata.json 回对应目录" % BACKUP}
    with io.open(AUDIT, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(ev, ensure_ascii=False) + "\n")
    print("APPLY: %d 篇; 备份 %s" % (done, BACKUP))


if __name__ == "__main__":
    main()
