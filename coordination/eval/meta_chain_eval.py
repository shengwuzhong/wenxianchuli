# -*- coding: utf-8 -*-
"""作者/机构「整链重跑」测量：跑 stages 元数据链（m3..entity+normalize），只比作者/机构。

单阶段重跑(front_doc)复现不了存量；整链才可能。默认跑 gold 作者/机构 present 的篇。
不碰 out/：临时根 + junction。
"""
import argparse
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
import direct_accuracy as da  # noqa: E402
import stages  # noqa: E402


def chain_ids():
    want = set(stages.META_IDS) | {"vertical", "normalize"}
    return [sid for sid in stages.ORDER if sid in want]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=2)
    a = ap.parse_args()
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"), encoding="utf-8"))
    ids = chain_ids()
    print("链:", ",".join(ids))
    tmp = tempfile.mkdtemp(prefix="meta_chain_")
    jobs, meta = [], {}
    for d in gold.get("docs") or []:
        pres = d.get("presence") or {}
        if pres.get("作者") != "present" and pres.get("机构") != "present":
            continue
        src = os.path.join(da.ROOTS[d["zone"]], d["doc"])
        if not os.path.isfile(os.path.join(src, "metadata.json")):
            continue
        dst = os.path.join(tmp, d["doc"])
        os.makedirs(dst, exist_ok=True)
        shutil.copy2(os.path.join(src, "metadata.json"), os.path.join(dst, "metadata.json"))
        for sub in ("unified", "merged", "pages"):
            s = os.path.join(src, sub)
            if os.path.isdir(s):
                subprocess.run(["cmd", "/c", "mklink", "/J", os.path.join(dst, sub), s],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        jobs.append({"doc": d["doc"], "ids": list(ids), "pdf": None})
        meta[d["doc"]] = (d, src)
        if a.limit and len(jobs) >= a.limit:
            break
    print("跑 %d 篇 × %d 段" % (len(jobs), len(ids)))
    stages.run_batch(jobs, workers=a.workers, log=lambda s: None, out_root=tmp)

    stat = {c: [0, 0, 0, 0] for c in ("作者", "机构")}
    gained = {c: [] for c in stat}
    lost = {c: [] for c in stat}
    for doc, (d, src) in meta.items():
        fp = os.path.join(tmp, doc, "metadata.json")
        if not os.path.isfile(fp):
            continue
        old = json.load(io.open(os.path.join(src, "metadata.json"), encoding="utf-8"))
        new = json.load(io.open(fp, encoding="utf-8"))
        pres = d.get("presence") or {}
        for cls, gfield, pfield in (("作者", "authors", "authors"),
                                    ("机构", "affiliations", "affiliations")):
            if pres.get(cls) != "present":
                continue
            gv = d.get(gfield)
            if not da.els(gv):
                continue
            o, n = da.val(old, pfield), da.val(new, pfield)
            st = stat[cls]
            st[2] += 1
            bo, ao = da.same(cls, gv, o), da.same(cls, gv, n)
            st[0] += bo
            st[1] += ao
            st[3] += (o == n)
            if not bo and ao:
                gained[cls].append(doc)
            elif bo and not ao:
                lost[cls].append(doc)
    for cls in ("作者", "机构"):
        b, a2, n, same = stat[cls]
        print("%s: 分母 %d | 存量对 %d | 整链对 %d | 与存量逐字相同 %d"
              % (cls, n, b, a2, same))
        if gained[cls]:
            print("  由错变对 %d: %s" % (len(gained[cls]), ", ".join(gained[cls][:8])))
        if lost[cls]:
            print("  由对变错 %d: %s" % (len(lost[cls]), ", ".join(lost[cls][:8])))
    shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
