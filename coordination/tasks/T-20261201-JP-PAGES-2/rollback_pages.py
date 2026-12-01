# -*- coding: utf-8 -*-
"""T-20261201-JP-PAGES-2 回滚: 用主工作区备份逐字节盖回 out/, 让判据迭代可以重跑。

只动备份里存在的文件(backfill 只备份它要改的那 3 个文件), 不新建、不删除目录。
每组盖回后立刻回读比对 sha256 —— 不一致即报错停手。

用法: python rollback_pages.py [--apply]
"""
import argparse
import hashlib
import io
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
MAIN = WT.split(os.sep + ".worktrees" + os.sep)[0]

TASK = "T-20261201-JP-PAGES-2"
BK = os.path.join(MAIN, "coordination", "backups", TASK)
ZR = (("A", os.path.join(WT, "out")), ("B", os.path.join(WT, "zones", "zone_b", "out")))


def sha(p):
    h = hashlib.sha256()
    with io.open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    plan, bad = [], []
    for zone, base in ZR:
        bz = os.path.join(BK, zone)
        if not os.path.isdir(bz):
            continue
        for doc in sorted(os.listdir(bz)):
            bd = os.path.join(bz, doc)
            dd = os.path.join(base, doc)
            if not os.path.isdir(dd):
                bad.append("%s/%s: out 目录不存在" % (zone, doc))
                continue
            for nm in sorted(os.listdir(bd)):
                src, dst = os.path.join(bd, nm), os.path.join(dd, nm)
                if not os.path.isfile(src):
                    continue
                plan.append((zone, doc, src, dst))
    print("待盖回文件: %d 个, 涉及 %d 篇" %
          (len(plan), len({(z, d) for z, d, _, _ in plan})))
    if bad:
        print("异常: " + "; ".join(bad[:10]))
    if not a.apply:
        print("(干跑, 未写盘)")
        return 0 if not bad else 1
    changed, same = 0, 0
    for zone, doc, src, dst in plan:
        s1 = sha(src)
        s2 = sha(dst) if os.path.isfile(dst) else None
        if s1 == s2:
            same += 1
            continue
        shutil.copy2(src, dst)
        if sha(dst) != s1:
            print("FAIL 盖回不一致: %s/%s" % (zone, doc))
            return 2
        changed += 1
    print("已盖回: %d 个文件改写, %d 个本就一致" % (changed, same))
    stat = {"ts": __import__("time").strftime("%Y-%m-%dT%H:%M:%S%z"),
            "files": len(plan), "changed": changed, "same": same}
    with io.open(os.path.join(HERE, "rollback_runs.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(stat, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
