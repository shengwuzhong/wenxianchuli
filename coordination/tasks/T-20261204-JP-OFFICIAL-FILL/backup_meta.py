# -*- coding: utf-8 -*-
"""T-20261204-JP-OFFICIAL-FILL 写前备份 / 回滚。

为什么备三个文件：回填后要跑 normalize_doc，它会同时重写 metadata_normalized.json
和 metadata_audit.json 的 quality/value_norm 段；只备 metadata.json 无法字节级回滚。

默认 dry-run；--apply 才写；--restore 从备份逐字节盖回。

    python backup_meta.py              # 干跑：列出会备份多少篇多少文件
    python backup_meta.py --apply      # 落盘 + MANIFEST(sha256) + RESTORE.md
    python backup_meta.py --verify     # 复核 MANIFEST 里每个 sha256
    python backup_meta.py --restore    # 逐字节盖回
"""
import argparse
import hashlib
import io
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
TASK = "T-20261204-JP-OFFICIAL-FILL"
BK = os.path.join(ROOT, "coordination", "backups", TASK)
ZONES = (("A", os.path.join(ROOT, "out")), ("B", os.path.join(ROOT, "zones", "zone_b", "out")))
FILES = ("metadata.json", "metadata_normalized.json", "metadata_audit.json")


def sha256(fp):
    h = hashlib.sha256()
    with open(fp, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def docs():
    for zone, base in ZONES:
        if not os.path.isdir(base):
            continue
        for doc in sorted(os.listdir(base)):
            dd = os.path.join(base, doc)
            if os.path.isfile(os.path.join(dd, "metadata.json")):
                yield zone, doc, dd


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--restore", action="store_true")
    args = ap.parse_args()

    if args.verify or args.restore:
        mfp = os.path.join(BK, "MANIFEST.json")
        if not os.path.isfile(mfp):
            raise SystemExit("没有 MANIFEST: %s" % mfp)
        with io.open(mfp, encoding="utf-8") as f:
            man = json.load(f)
        bad = 0
        n = 0
        for zone, doc, items in man["docs"].items():
            base = os.path.join(ROOT, "out") if zone == "A" else os.path.join(ROOT, "zones", "zone_b", "out")
            for name, rec in items.items():
                src = os.path.join(BK, zone, doc, name)
                dst = os.path.join(base, doc, name)
                n += 1
                if not os.path.isfile(src):
                    print("缺备份 %s/%s/%s" % (zone, doc, name))
                    bad += 1
                    continue
                if args.restore:
                    shutil.copyfile(src, dst)
                    if sha256(dst) != rec["sha256"]:
                        print("回滚后不一致 %s/%s" % (doc, name))
                        bad += 1
                else:
                    if os.path.isfile(dst) and sha256(dst) != rec["sha256"]:
                        bad += 1                      # 变了是正常的，只统计
        print("%s: %d 个文件, %d 处异常" % ("restore" if args.restore else "verify", n, bad))
        if args.restore:
            print("已按备份逐字节盖回。")
        return 0 if bad == 0 or args.restore else 1

    plan = []
    nfile = 0
    for zone, doc, dd in docs():
        items = {}
        for name in FILES:
            fp = os.path.join(dd, name)
            if os.path.isfile(fp):
                items[name] = {"sha256": sha256(fp), "size": os.path.getsize(fp)}
                nfile += 1
        if items:
            plan.append((zone, doc, items))

    print("待备份 %d 篇 / %d 个文件 -> %s" % (len(plan), nfile, BK))
    if not args.apply:
        print("(dry-run，未写。加 --apply 落盘)")
        return 0

    man = {"task": TASK, "created": __import__("time").strftime("%Y-%m-%dT%H:%M:%SZ",
                                                               __import__("time").gmtime()),
           "files": list(FILES), "docs": {}}
    for zone, doc, items in plan:
        dst = os.path.join(BK, zone, doc)
        os.makedirs(dst, exist_ok=True)
        for name in items:
            shutil.copyfile(os.path.join(ROOT, "out" if zone == "A" else os.path.join("zones", "zone_b", "out"), doc, name),
                            os.path.join(dst, name))
        man["docs"].setdefault(zone, {})[doc] = items

    with io.open(os.path.join(BK, "MANIFEST.json"), "w", encoding="utf-8") as f:
        json.dump(man, f, ensure_ascii=False, indent=1)
    with io.open(os.path.join(BK, "RESTORE.md"), "w", encoding="utf-8") as f:
        f.write(u"# 回滚\n\n```bash\npython coordination/tasks/%s/backup_meta.py --restore\n```\n\n"
                u"备份范围：%s\n\n篇数：%d／文件数：%d\n" %
                (TASK, " / ".join(FILES), len(plan), nfile))
    print("完成：MANIFEST.json + RESTORE.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
