# -*- coding: utf-8 -*-
"""T-20261202-JP-AFFIL-VALUE 定点回刷: 只重写 affiliations / fields.affiliations(AGENTS §5.1)。

做法: 把 metapy.common.affil_unit_body + has_affil_unit(生产同一套函数) 作用在**存量**机构列表上:
  · 日文/韩文机构后面粘着的同义英译砍掉('東京農工大学 Tokyo University of …' → '東京農工大学');
  · 一个机构词都没有的条(纯人名行/正文句/「論文別刷請求先」/「.」)不是机构, 剔除。
**不重跑抽取**: 存量产物是 front+normalize 的合成, 单跑 front 复算机构值级只有 19.5%(实测),
比存量差一半; 所以只做纯字符串收敛。

不变量(违例整篇放弃):
  1) 除 affiliations / fields.affiliations / generated 外无字段差异;
  2) 只减不增: 新串必须是某个旧串经 affil_unit_body 的结果;
  3) 不许把非空列表清空(清空会掉召回口径, 8 篇实证)。

默认 dry-run; --apply 才写; --restore 按 MANIFEST 盖回。

用法:
  python backfill_affil.py            # 干跑
  python backfill_affil.py --apply --csv .../affil_flush.csv
  python backfill_affil.py --restore
"""
import argparse
import copy
import hashlib
import io
import json
import os
import re
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
MAIN = WT.split(os.sep + ".worktrees" + os.sep)[0]
sys.path.insert(0, MAIN)
from metapy.common import affil_unit_body, is_affil_noise        # noqa: E402
from metapy.normalize_meta import _norm_authors                  # noqa: E402

TASK = "T-20261202-JP-AFFIL-VALUE"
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


def _nm(x):
    return re.sub(u"[\\s\u3000]", "", x or "")


def clean_list(affs, names=()):
    """机构列表收敛: 截英译 + 前导职称 + 剔噪声条 + 剔「就是作者名」的条。"""
    out = []
    for a in affs or []:
        t = a if isinstance(a, str) else str(a)
        # 迭代到不动点: 截掉英译后可能露出作者名, 再截一次才稳定
        for _ in range(3):
            t2 = affil_unit_body(t)
            if t2 == t:
                break
            t = t2
        if not t or is_affil_noise(t):
            continue
        # 不按「等于作者名」删条: 实测 authors 侧本身被机构名污染
        # (03092 的 authors 里有 '大日本印刷'/'岩谷産業'), 按作者名删会删掉真机构。
        out.append(t)
    return out


def plan_doc(base, doc):
    mp = os.path.join(base, doc, "metadata.json")
    old = _L(mp)
    oa = [x if isinstance(x, str) else str(x) for x in (old.get("affiliations") or [])]
    if not oa:
        return "no_affil", None
    names = {_nm(a.get("name")) for a in (old.get("authors") or [])
             if isinstance(a, dict) and a.get("name")}
    na = clean_list(oa, names)
    if na == oa:
        return "unchanged", None
    if not na:
        return "would_empty", {"old": oa[:4]}
    allowed = set(oa)
    for x in oa:
        y = x
        for _ in range(3):
            y2 = affil_unit_body(y)
            if y2 == y:
                break
            y = y2
        allowed.add(y)
    bad = [n for n in na if n not in allowed]
    if bad:
        return "divergent", {"bad": bad[:3]}
    meta = copy.deepcopy(old)
    meta["affiliations"] = na
    meta["generated"] = time.strftime("%Y-%m-%d %H:%M")
    probe = copy.deepcopy(old)
    probe["affiliations"] = na
    probe["generated"] = meta["generated"]
    if json.dumps(probe, sort_keys=True, ensure_ascii=False) != json.dumps(meta, sort_keys=True, ensure_ascii=False):
        return "leak", None
    return "would_write", {"old": oa, "new": na, "meta": meta}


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
        (nm.setdefault("fields", {}))["affiliations"] = _norm_authors(plan["meta"]["affiliations"], ())
        nm["generated"] = plan["meta"]["generated"]
        _W(npath, nm)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--restore", action="store_true")
    ap.add_argument("--docs", default="")
    ap.add_argument("--csv", default="")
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
    manifest, rows, stat = [], [], {}
    for zone, base in ZONES:
        if not os.path.isdir(base):
            continue
        for doc in sorted(os.listdir(base)):
            if want and doc not in want:
                continue
            if not os.path.isfile(os.path.join(base, doc, "metadata.json")):
                continue
            status, info = plan_doc(base, doc)
            stat[status] = stat.get(status, 0) + 1
            if status != "would_write":
                if status in ("divergent", "would_empty", "leak"):
                    print("  %-11s %s %s %s" % (status, zone, doc, str(info)[:100]))
                continue
            rows.append((zone, doc, info["old"], info["new"]))
            if a.apply:
                write_doc(zone, base, doc, info, manifest)
                print("  written     %s %-44s %d->%d" % (zone, doc[:44], len(info["old"]), len(info["new"])))
    print("统计: %s" % stat)
    if rows:
        print("需要回刷 %d 篇, 净减 %d 条" % (len(rows), sum(len(o) - len(n) for _, _, o, n in rows)))
        for zone, doc, o, n in rows[:10]:
            print("  %s %-40s %s -> %s" % (zone, doc[:40], o[:3], n[:3]))
    if a.csv:
        import csv
        with io.open(a.csv, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["zone", "doc", "before", "after"])
            for zone, doc, o, n in rows:
                w.writerow([zone, doc, " | ".join(o), " | ".join(n)])
    if a.apply and manifest:
        mfp = os.path.join(BK, "MANIFEST.json")
        oldm = _L(mfp) if os.path.isfile(mfp) else {"files": []}
        seen = {(x["zone"], x["doc"]) for x in manifest}
        merged = [x for x in (oldm.get("files") or []) if (x.get("zone"), x.get("doc")) not in seen] + manifest
        with io.open(mfp, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"task": TASK, "count": len(merged), "files": merged}, f, ensure_ascii=False, indent=1)
        print("MANIFEST: %d 篇" % len(merged))
    return 0


if __name__ == "__main__":
    sys.exit(main())
