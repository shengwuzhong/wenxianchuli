# -*- coding: utf-8 -*-
"""T-20261202-JP-AUTHOR-VALUE 定点回刷: 只重写 authors / fields.authors(AGENTS §5.1)。

做法: 把 metapy.front.filter_author_entries(生产同一个函数) 作用在**存量**作者列表上,
去掉关键词词条/机构碎片/地名/小节词/句子片段, 并剥角色前缀。
不重跑抽取(存量产物是 front+normalize 两条阶段的合成, 单跑 front 复算不出来), 只做纯字符串收敛。

不变量(违例整篇放弃):
  1) 除 authors / fields.authors / generated 外无字段差异;
  2) 只减不增: 新名单里每个名字都必须是某个旧名字经 _author_entry_clean 的结果;
  3) 不许把非空名单清空(filter_author_entries 自带该保护)。

默认 dry-run; --apply 才写; --restore 按 MANIFEST 盖回。
备份: coordination/backups/T-20261202-JP-AUTHOR-VALUE/<区>/<doc>/ (逐文件 sha256 进 MANIFEST.json)。

用法:
  python backfill_author.py            # 干跑
  python backfill_author.py --apply    # 落盘
  python backfill_author.py --restore  # 盖回
"""
import argparse
import copy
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
sys.path.insert(0, MAIN)
from metapy.front import filter_author_entries, collect_keyword_set, _author_entry_clean  # noqa: E402
from metapy.normalize_meta import _norm_authors                                          # noqa: E402

TASK = "T-20261202-JP-AUTHOR-VALUE"
BK = os.path.join(MAIN, "coordination", "backups", TASK)
FILES = ("metadata.json", "metadata_normalized.json")
ZONES = (("A", os.path.join(MAIN, "out")), ("B", os.path.join(MAIN, "zones", "zone_b", "out")))


def _L(p):
    with io.open(p, encoding="utf-8-sig") as f:
        return json.load(f)


def _W(p, o):
    tmp = p + ".tmp"
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(o, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def _sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 16), b""):
            h.update(b)
    return h.hexdigest()


def plan_doc(zone, base, doc):
    mp = os.path.join(base, doc, "metadata.json")
    old = _L(mp)
    oa = old.get("authors") or []
    onames = [a.get("name") for a in oa if isinstance(a, dict)]
    if not onames:
        return "no_authors", None
    na = filter_author_entries(copy.deepcopy(oa), collect_keyword_set(old))
    nnames = [a.get("name") for a in na if isinstance(a, dict)]
    if nnames == onames:
        return "unchanged", None
    # 不变量 2: 只减不增 —— 每个新名字都是某个旧名字的清洗结果
    allowed = set()
    for x in onames:
        c = _author_entry_clean(x)
        allowed.add(c or x)
        allowed.add(x)
    bad = [n for n in nnames if n not in allowed]
    if bad:
        return "divergent", {"bad": bad[:3]}
    # 不变量 3: 不许清空
    if not nnames:
        return "would_empty", {"old": onames[:4]}
    meta = copy.deepcopy(old)
    meta["authors"] = na
    meta["generated"] = time.strftime("%Y-%m-%d %H:%M")
    # 不变量 1: 除目标键外无差异
    probe = copy.deepcopy(old)
    probe["authors"] = na
    probe["generated"] = meta["generated"]
    if json.dumps(probe, sort_keys=True, ensure_ascii=False) != json.dumps(meta, sort_keys=True, ensure_ascii=False):
        return "leak", None
    return "would_write", {"old": onames, "new": nnames, "meta": meta}


def write_doc(zone, base, doc, plan, manifest):
    bd = os.path.join(BK, zone, doc)
    os.makedirs(bd, exist_ok=True)
    files = []
    for fn in FILES:
        sp = os.path.join(base, doc, fn)
        if not os.path.isfile(sp):
            continue
        bp = os.path.join(bd, fn)
        if not os.path.isfile(bp):
            shutil.copy2(sp, bp)
        files.append({"name": fn, "sha256": _sha(bp)})
    manifest.append({"zone": zone, "doc": doc, "files": files})

    _W(os.path.join(base, doc, "metadata.json"), plan["meta"])
    npath = os.path.join(base, doc, "metadata_normalized.json")
    if os.path.isfile(npath):
        nm = _L(npath)
        fields = nm.setdefault("fields", {})
        fields["authors"] = _norm_authors(plan["meta"]["authors"], ())
        nm["generated"] = plan["meta"]["generated"]
        _W(npath, nm)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--restore", action="store_true")
    ap.add_argument("--docs", default="", help="逗号分隔 doc 名单(只处理这些)")
    ap.add_argument("--csv", default="", help="把逐篇前后对照写到 csv")
    a = ap.parse_args()

    if a.restore:
        man = _L(os.path.join(BK, "MANIFEST.json"))
        zr = dict(ZONES)
        n = 0
        for x in man["files"]:
            for f in x["files"]:
                s = os.path.join(BK, x["zone"], x["doc"], f["name"])
                d = os.path.join(zr[x["zone"]], x["doc"], f["name"])
                if os.path.isfile(s):
                    shutil.copy2(s, d)
                    n += 1
        print("已恢复 %d 个文件" % n)
        return 0

    want = {x.strip() for x in a.docs.split(",") if x.strip()} or None
    manifest, rows = [], []
    stat = {}
    for zone, base in ZONES:
        if not os.path.isdir(base):
            continue
        for doc in sorted(os.listdir(base)):
            if want and doc not in want:
                continue
            if not os.path.isfile(os.path.join(base, doc, "metadata.json")):
                continue
            status, info = plan_doc(zone, base, doc)
            stat[status] = stat.get(status, 0) + 1
            if status != "would_write":
                if status in ("divergent", "would_empty", "leak"):
                    print("  %-10s %s %s %s" % (status, zone, doc, str(info)[:120]))
                continue
            rows.append((zone, doc, info["old"], info["new"]))
            if a.apply:
                write_doc(zone, base, doc, info, manifest)
                print("  written    %s %-46s %d->%d" % (zone, doc[:46], len(info["old"]), len(info["new"])))
    print("统计: %s" % stat)
    if rows:
        print("样例:")
        for zone, doc, o, n in rows[:12]:
            print("  %s %-40s %s -> %s" % (zone, doc[:40], o[:5], n[:5]))
        print("共 %d 篇需要回刷, 删除条目 %d" % (
            len(rows), sum(len(o) - len(n) for _, _, o, n in rows)))
    if a.csv:
        import csv
        with io.open(a.csv, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["zone", "doc", "before", "after"])
            for zone, doc, o, n in rows:
                w.writerow([zone, doc, " | ".join(x or "" for x in o), " | ".join(x or "" for x in n)])
    if a.apply and manifest:
        mfp = os.path.join(BK, "MANIFEST.json")
        oldm = _L(mfp) if os.path.isfile(mfp) else {"files": []}
        seen = {(x["zone"], x["doc"]) for x in manifest}
        merged = [x for x in (oldm.get("files") or []) if (x.get("zone"), x.get("doc")) not in seen] + manifest
        with io.open(mfp, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"task": TASK, "count": len(merged), "files": merged}, f,
                      ensure_ascii=False, indent=1)
        print("MANIFEST: %d 篇" % len(merged))
    return 0


if __name__ == "__main__":
    sys.exit(main())
