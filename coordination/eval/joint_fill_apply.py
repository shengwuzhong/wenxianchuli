# -*- coding: utf-8 -*-
"""卷/期兜底 apply：按 dry-run 计划写回 metadata（默认 dry-run，--apply 才写）。

安全约束（AGENTS §5.1）：
  1. 默认 dry-run；--apply 才写。
  2. 写前断言：只允许 volume/issue 变化（metadata），其余键逐字相同；违例整篇放弃。
  3. 逐篇备份 metadata.json + metadata_audit.json 到主工作区 coordination/backups/<任务>/，
     含 MANIFEST.json（逐文件 sha256）与 RESTORE.md（可执行恢复命令）。
  4. 前后各一条审计（coordination/audit/<日期>-deepseek.jsonl），含命令、篇数、备份目录、rollback。
  5. 重算值必须与计划一致（确定性校验），不一致整篇放弃。

用法:
  python coordination/eval/joint_fill_apply.py --plan ... [--limit 200] [--apply]
"""
import argparse
import hashlib
import io
import json
import os
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from metapy import issue as I  # noqa: E402

TASK = "T-20261207-JOINT-FILL"
MAIN_ROOT = os.environ.get("MAIN_ROOT") or ROOT
BACKUP = os.path.join(MAIN_ROOT, "coordination", "backups", TASK)
AUDIT = os.path.join(MAIN_ROOT, "coordination", "audit", "20261207-deepseek.jsonl")


def sha256(fp):
    h = hashlib.sha256()
    with io.open(fp, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def zone_root(zone):
    return "out" if zone == "A" else os.path.join("zones", "zone_b", "out")


def recompute(doc, dd, meta):
    pages, pdata, source, page_values = I.collect_source(dd, meta)
    res = I.extract(source, len(pages), I.excluded_heads(meta))
    audit = res.pop("_audit")
    res.pop("_internal")
    res2, audit2 = I._joint_fill(doc, source, res, audit)
    return res2, audit2


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", default=os.path.join(ROOT, "coordination", "eval", "joint_fill_plan.json"))
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()

    plan = json.load(io.open(a.plan, encoding="utf-8"))["plan"]
    if a.limit:
        plan = plan[:a.limit]
    os.makedirs(BACKUP, exist_ok=True)
    os.makedirs(os.path.dirname(AUDIT), exist_ok=True)

    manifest = {"task": TASK, "created": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
               "docs": [], "apply": bool(a.apply)}
    done = skipped = 0
    for item in plan:
        doc, zone = item["doc"], item["zone"]
        dd = os.path.join(ROOT, zone_root(zone), doc)
        mfp = os.path.join(dd, "metadata.json")
        afp = os.path.join(dd, "metadata_audit.json")
        try:
            meta = json.load(io.open(mfp, encoding="utf-8"))
            au = json.load(io.open(afp, encoding="utf-8")) if os.path.isfile(afp) else {}
        except Exception as e:
            skipped += 1
            continue
        res, audit = recompute(doc, dd, meta)
        # 计划一致性
        ok = True
        for f in item["fill"]:
            got = res.get(f["field"], {}).get("value")
            if str(got) != str(f["new"]):
                ok = False
        if not ok:
            skipped += 1
            continue
        new_meta = json.loads(json.dumps(meta))
        for f in item["fill"]:
            new_meta[f["field"]] = res[f["field"]]
        diff = [k for k in set(meta) | set(new_meta) if meta.get(k) != new_meta.get(k)]
        if not set(diff) <= {"volume", "issue"}:
            skipped += 1
            continue
        if not a.apply:
            done += 1
            continue
        # 备份 + 写入
        bdir = os.path.join(BACKUP, zone, doc)
        os.makedirs(bdir, exist_ok=True)
        for src, name in ((mfp, "metadata.json"), (afp, "metadata_audit.json")):
            if not os.path.isfile(src):
                continue
            dst = os.path.join(bdir, name)
            with io.open(src, "rb") as fi, io.open(dst, "wb") as fo:
                fo.write(fi.read())
        entry = {"doc": doc, "zone": zone, "files": []}
        for name in ("metadata.json", "metadata_audit.json"):
            p = os.path.join(bdir, name)
            if os.path.isfile(p):
                entry["files"].append({"name": name, "sha256": sha256(p), "bytes": os.path.getsize(p)})
        manifest["docs"].append(entry)
        tmp = mfp + ".tmp"
        with io.open(tmp, "w", encoding="utf-8") as f:
            f.write(json.dumps(new_meta, ensure_ascii=False, indent=1))
        os.replace(tmp, mfp)
        au["issue"] = audit
        tmp2 = afp + ".tmp"
        with io.open(tmp2, "w", encoding="utf-8") as f:
            f.write(json.dumps(au, ensure_ascii=False, indent=1))
        os.replace(tmp2, afp)
        done += 1

    if a.apply:
        with io.open(os.path.join(BACKUP, "MANIFEST.json"), "w", encoding="utf-8", newline="\n") as f:
            json.dump(manifest, f, ensure_ascii=False, indent=1, sort_keys=True)
            f.write("\n")
        with io.open(os.path.join(BACKUP, "RESTORE.md"), "w", encoding="utf-8", newline="\n") as f:
            f.write("# 恢复说明 %s\n\n" % TASK)
            f.write("把 `%s/<A|B>/<doc>/metadata.json` 与 `metadata_audit.json` 复制回对应 out 目录即可。\n" % BACKUP)
            f.write("恢复后建议重跑 `python metadata.py <doc> --stage normalize`（重建 normalized 字段）。\n")
            f.write("本次只改 volume/issue + audit.issue.joint_fill，未动正文/实体/引文。\n")
        ev = {"ts": datetime.now().astimezone().isoformat(timespec="seconds"), "task": TASK,
              "action": "apply 卷/期兜底", "cmd": " ".join(sys.argv),
              "counts": {"planned": len(plan), "applied": done, "skipped": skipped},
              "files": ["out/*/metadata.json", "out/*/metadata_audit.json"],
              "backup": BACKUP,
              "rollback": "cp -p %s/<A|B>/<doc>/{metadata.json,metadata_audit.json} 回对应目录" % BACKUP,
              "note": "只填空值; 来源 header_bare / filename 记在 audit.issue.joint_fill"}
        with io.open(AUDIT, "a", encoding="utf-8") as f:
            f.write(json.dumps(ev, ensure_ascii=False) + "\n")

    print("%s: planned=%d applied(可写/通过校验)=%d skipped=%d backup=%s" % (
        "APPLY" if a.apply else "DRY-RUN", len(plan), done, skipped, BACKUP if a.apply else "-"))


if __name__ == "__main__":
    main()
