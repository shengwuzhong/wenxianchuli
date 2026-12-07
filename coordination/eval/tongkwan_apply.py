# -*- coding: utf-8 -*-
"""裁决 B 回刷：把「通巻号双填」的卷清空（期保留），只动这批文档。

识别：metadata_audit.issue.issue_from_tongkwan 非空。
动作：volume 置空（confidence.source="tongkwan_issue"），issue 保留；audit 记 volume_source="none"。
安全：默认 dry-run；--apply 才写；逐篇备份 + MANIFEST sha256 + RESTORE + 前后审计；
      写前断言只允许 volume 变化（audit 另写）。
"""
import argparse
import hashlib
import io
import json
import os
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TASK = "T-20261207-TONGKWAN-B"
BACKUP = os.path.join(ROOT, "coordination", "backups", TASK)
AUDIT = os.path.join(ROOT, "coordination", "audit", "20261207-deepseek.jsonl")


def sha(fp):
    return hashlib.sha256(io.open(fp, "rb").read()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    todo = []
    for zone, rel in (("A", "out"), ("B", os.path.join("zones", "zone_b", "out"))):
        r = os.path.join(ROOT, rel)
        if not os.path.isdir(r):
            continue
        for doc in sorted(os.listdir(r)):
            dd = os.path.join(r, doc)
            afp = os.path.join(dd, "metadata_audit.json")
            mfp = os.path.join(dd, "metadata.json")
            if not (os.path.isfile(afp) and os.path.isfile(mfp)):
                continue
            try:
                au = json.load(io.open(afp, encoding="utf-8"))
                meta = json.load(io.open(mfp, encoding="utf-8"))
            except Exception:
                continue
            iss = (au.get("issue") or {})
            tk = iss.get("issue_from_tongkwan")
            if tk is None:
                continue
            v = (meta.get("volume") or {}).get("value")
            if v is None:
                continue
            todo.append((zone, doc, dd, meta, au, tk))
    print("候选: %d 篇（volume 仍被通巻号占用）" % len(todo))
    if not a.apply:
        for zone, doc, dd, meta, au, tk in todo[:10]:
            print("  %-46s vol=%s -> None (issue=%s)" % (doc[:46], meta["volume"]["value"], tk))
        return
    os.makedirs(BACKUP, exist_ok=True)
    man = {"task": TASK, "created": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "docs": []}
    done = 0
    for zone, doc, dd, meta, au, tk in todo:
        bdir = os.path.join(BACKUP, zone, doc)
        os.makedirs(bdir, exist_ok=True)
        for name in ("metadata.json", "metadata_audit.json"):
            src = os.path.join(dd, name)
            with io.open(src, "rb") as fi, io.open(os.path.join(bdir, name), "wb") as fo:
                fo.write(fi.read())
        man["docs"].append({"doc": doc, "zone": zone, "files": [
            {"name": n, "sha256": sha(os.path.join(bdir, n)),
             "bytes": os.path.getsize(os.path.join(bdir, n))}
            for n in ("metadata.json", "metadata_audit.json")]})
        new = json.loads(json.dumps(meta))
        new["volume"] = {"value": None, "confidence": {"level": "low", "source": "tongkwan_issue"}}
        diff = [k for k in set(meta) | set(new) if meta.get(k) != new.get(k)]
        assert set(diff) <= {"volume"}, diff
        tmp = os.path.join(dd, "metadata.json.tmp")
        io.open(tmp, "w", encoding="utf-8").write(json.dumps(new, ensure_ascii=False, indent=1))
        os.replace(tmp, os.path.join(dd, "metadata.json"))
        au["issue"] = dict(au.get("issue") or {})
        au["issue"]["volume_source"] = "none"
        au["issue"]["volume_tongkwan_cleared"] = tk
        tmp2 = os.path.join(dd, "metadata_audit.json.tmp")
        io.open(tmp2, "w", encoding="utf-8").write(json.dumps(au, ensure_ascii=False, indent=1))
        os.replace(tmp2, os.path.join(dd, "metadata_audit.json"))
        done += 1
    io.open(os.path.join(BACKUP, "MANIFEST.json"), "w", encoding="utf-8", newline="\n").write(
        json.dumps(man, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
    io.open(os.path.join(BACKUP, "RESTORE.md"), "w", encoding="utf-8", newline="\n").write(
        "# 恢复 %s\n\n把 `%s/<A|B>/<doc>/{metadata.json,metadata_audit.json}` 复制回对应 out 目录。\n"
        "本次只把 volume 置空（通巻号不再当卷），期保留。\n" % (TASK, BACKUP))
    ev = {"ts": datetime.now().astimezone().isoformat(timespec="seconds"), "task": TASK,
          "action": "裁决B: 清空通巻号伪造的卷", "cmd": " ".join(sys.argv),
          "counts": {"applied": done}, "backup": BACKUP,
          "rollback": "cp -p %s/<A|B>/<doc>/{metadata.json,metadata_audit.json} 回对应目录" % BACKUP}
    with io.open(AUDIT, "a", encoding="utf-8") as f:
        f.write(json.dumps(ev, ensure_ascii=False) + "\n")
    print("APPLY: 清空 %d 篇的 volume; 备份 %s" % (done, BACKUP))


if __name__ == "__main__":
    main()
