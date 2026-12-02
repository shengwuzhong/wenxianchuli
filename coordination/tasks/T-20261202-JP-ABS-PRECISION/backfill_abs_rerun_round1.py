# -*- coding: utf-8 -*-
"""T-20261202-JP-ABS-PRECISION 定点回刷: 用真实阶段链只跑 abs 段(AGENTS §5.1)。

默认 dry-run; --apply 才跑。备份 metadata.json 到主工作区 coordination/backups/<任务ID>/。
"""
import argparse
import hashlib
import io
import json
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
MAIN = WT.split(os.sep + ".worktrees" + os.sep)[0]
sys.path.insert(0, WT)
import stages  # noqa: E402

TASK = "T-20261202-JP-ABS-PRECISION"
BK = os.path.join(MAIN, "coordination", "backups", TASK)
ZONES = (("A", os.path.join(WT, "out")), ("B", os.path.join(WT, "zones", "zone_b", "out")))
MAN = []


def _sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 16), b""):
            h.update(b)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    for zone, base in ZONES:
        if not os.path.isdir(base):
            continue
        docs = [d for d in sorted(os.listdir(base))
                if os.path.isfile(os.path.join(base, d, "metadata.json"))]
        if a.limit:
            docs = docs[:a.limit]
        print("%s 区 %d 篇" % (zone, len(docs)))
        if not a.apply:
            print("  [dry-run] 将只跑 abs 段")
            continue
        for d in docs:
            mp = os.path.join(base, d, "metadata.json")
            bd = os.path.join(BK, zone, d)
            os.makedirs(bd, exist_ok=True)
            bp = os.path.join(bd, "metadata.json")
            if not os.path.isfile(bp):
                shutil.copy2(mp, bp)
            MAN.append({"zone": zone, "doc": d, "sha256": _sha(bp)})
        jobs = [{"doc": d, "ids": ["abs"], "pdf": None} for d in docs]
        t0 = time.time()
        res = stages.run_batch(jobs, workers=a.workers, log=lambda s: None, out_root=base)
        bad = [d for d in docs if not (res.get(d) or {}).get("ok")]
        print("  完成 %d 篇, 失败 %d, 墙钟 %.1fs" % (len(docs), len(bad), time.time() - t0))
        if bad:
            print("  失败样例:", bad[:5])
    if a.apply and MAN:
        mfp = os.path.join(BK, "MANIFEST.json")
        with io.open(mfp, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"task": TASK, "count": len(MAN), "files": MAN}, f,
                      ensure_ascii=False, indent=1)
        print("MANIFEST: %d 篇 -> %s" % (len(MAN), mfp))
    return 0


if __name__ == "__main__":
    sys.exit(main())
