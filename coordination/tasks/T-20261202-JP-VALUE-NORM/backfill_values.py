# -*- coding: utf-8 -*-
"""T-20261202-JP-VALUE-NORM 定点回刷（AGENTS §5.1）。

只动四个字段的写法：affiliations / authors / keywords / references。
不改抽取结果、不改其它字段；侧车只同步这四个字段的 normalized 段。

用法:
  python backfill_values.py            # 干跑，统计会改的篇数
  python backfill_values.py --apply    # 落盘 + 备份 + MANIFEST
  python backfill_values.py --restore  # 按 MANIFEST 盖回
"""
import argparse
import datetime
import hashlib
import io
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
MAIN = WT.split(os.sep + ".worktrees" + os.sep)[0]
sys.path.insert(0, WT)

from metapy.valuenorm import apply_values  # noqa: E402
from metapy import normalize_meta as nm  # noqa: E402

TASK = "T-20261202-JP-VALUE-NORM"
BK = os.path.join(MAIN, "coordination", "backups", TASK)
FILES = ("metadata.json", "metadata_normalized.json", "metadata_audit.json")
ZONES = (("A", os.path.join(WT, "out")), ("B", os.path.join(WT, "zones", "zone_b", "out")))
ALLOW = {"affiliations", "authors", "keywords", "references"}
MAN = []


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


def _sidecar_update(side, meta, changed):
    f = side.get("fields") or {}
    if "affiliations" in changed:
        f["affiliations"] = nm._norm_authors(meta.get("affiliations"), ())
    if "authors" in changed:
        f["authors"] = nm._norm_authors(meta.get("authors"), ())
    if "keywords" in changed:
        f["keywords"] = [nm._norm(x, ()) for x in (meta.get("keywords") or []) if x]
    side["fields"] = f
    if "references" in changed:
        side["references"] = nm._norm_refs(meta.get("references"), ())
    side["quality_flags"] = meta.get("quality_flags") or []
    side["generated"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    return side


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--restore", action="store_true")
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

    stat = {"docs": 0, "changed": 0, "skip": 0}
    per = {"affiliations": 0, "authors": 0, "keywords": 0, "references": 0}
    rows = []
    for zone, base in ZONES:
        if not os.path.isdir(base):
            continue
        for doc in sorted(os.listdir(base)):
            mp = os.path.join(base, doc, "metadata.json")
            if not os.path.isfile(mp):
                continue
            stat["docs"] += 1
            try:
                before = _L(mp)
            except ValueError:
                stat["skip"] += 1
                continue
            after, changed = apply_values(before)
            changed = [k for k in changed if k in ALLOW]
            if not changed:
                continue
            stat["changed"] += 1
            for k in changed:
                per[k] += 1
            if not a.apply:
                continue
            bd = os.path.join(BK, zone, doc)
            files = []
            for fn in FILES:
                sp = os.path.join(base, doc, fn)
                if not os.path.isfile(sp):
                    continue
                bp = os.path.join(bd, fn)
                os.makedirs(bd, exist_ok=True)
                if not os.path.isfile(bp):
                    shutil.copy2(sp, bp)
                files.append({"name": fn, "sha256": _sha(bp)})
            _W(mp, after)
            np_ = os.path.join(base, doc, "metadata_normalized.json")
            if os.path.isfile(np_):
                try:
                    side = _sidecar_update(_L(np_), after, changed)
                    _W(np_, side)
                except Exception as e:
                    print("sidecar skip", doc, e)
            ap_ = os.path.join(base, doc, "metadata_audit.json")
            if os.path.isfile(ap_):
                try:
                    au = _L(ap_)
                    au["value_norm"] = {
                        "fields": changed,
                        "policy": "T-20261202-JP-VALUE-NORM: 值形态统一(去编号/标记/重复, 不改抽取)",
                        "at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
                    }
                    _W(ap_, au)
                except Exception as e:
                    print("audit skip", doc, e)
            MAN.append({"zone": zone, "doc": doc, "fields": changed, "files": files})
            rows.append({"zone": zone, "doc": doc, "fields": changed})

    if a.apply and MAN:
        mfp = os.path.join(BK, "MANIFEST.json")
        old = _L(mfp)["files"] if os.path.isfile(mfp) else []
        seen = {(x["zone"], x["doc"]) for x in old}
        merged = old + [x for x in MAN if (x["zone"], x["doc"]) not in seen]
        with io.open(mfp, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"task": TASK, "count": len(merged), "files": merged}, f,
                      ensure_ascii=False, indent=1)
        print("MANIFEST: %d 篇" % len(merged))

    with io.open(os.path.join(HERE, "backfill_values_rows.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump({"applied": bool(a.apply), "stat": stat, "per_field": per, "rows": rows},
                  f, ensure_ascii=False, indent=1)
    print("扫描 %d 篇, 会改 %d 篇 %s" % (stat["docs"], stat["changed"], per))
    return 0


if __name__ == "__main__":
    sys.exit(main())
