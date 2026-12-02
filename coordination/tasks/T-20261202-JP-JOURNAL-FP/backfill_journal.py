# -*- coding: utf-8 -*-
"""T-20261202-JP-JOURNAL-FP 路线 A 第 2 步：把会议录/予稿集刊名从 out/ 里清掉（AGENTS §5.1）。

范围：`journal` / `journal_en` 的值命中会议录规则(**PROCEEDINGS**)、且来源是兜底链
(`jstage_code` / `journal_en_fallback` / `filename*`)的篇 —— 页眉 regex 抽到的不动。

做法：直接调 `metapy.doc_quality.repair_metadata`（与流水线同一条代码路径），
逐篇比对前后 metadata，**变化必须全在 {journal, journal_en, quality_flags, quality} 内**，
否则整篇回滚（备份盖回）并记为 side_effect。原值与来源由 repair_metadata 写进
`metadata_audit.json` 的 `journal_proceedings` 段。

备份：主工作区 coordination/backups/T-20261202-JP-JOURNAL-FP/<区>/<doc>/ 三件套，
MANIFEST.json 记逐文件 sha256；`--restore` 按 MANIFEST 盖回。

用法:
  python backfill_journal.py                 # 干跑，只统计
  python backfill_journal.py --apply         # 落盘
  python backfill_journal.py --restore       # 按 MANIFEST 还原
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
from metapy import doc_quality  # noqa: E402

TASK = "T-20261202-JP-JOURNAL-FP"
BK = os.path.join(MAIN, "coordination", "backups", TASK)
FILES = ("metadata.json", "metadata_normalized.json", "metadata_audit.json")
ZONES = (("A", os.path.join(WT, "out")), ("B", os.path.join(WT, "zones", "zone_b", "out")))
ALLOW = {"journal", "journal_en", "quality_flags", "quality"}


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


def _val(x):
    return x.get("value") if isinstance(x, dict) else x


def candidate(meta):
    """返回命中的 [(field, value, source)]。"""
    hits = []
    for k in ("journal", "journal_en"):
        o = meta.get(k)
        if not isinstance(o, dict):
            continue
        v = o.get("value")
        src = ((o.get("confidence") or {}).get("source") or "")
        if v and src in doc_quality.PROCEEDINGS_FALLBACK_SOURCES \
                and doc_quality.is_proceedings_name(v):
            hits.append((k, v, src))
    return hits


def _diff(a, b):
    return [k for k in set(a) | set(b) if a.get(k) != b.get(k)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--restore", action="store_true")
    ap.add_argument("--docs", default="")
    ap.add_argument("--surgical", action="store_true",
                    help="只做字段级清空(不跑 repair_metadata), 用于 repair 会连带改 authors 的篇")
    a = ap.parse_args()
    want = {x.strip() for x in a.docs.split(",") if x.strip()} or None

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
        print("已恢复 %d 个文件 -> %s" % (n, WT))
        return 0

    stat = {"clear": 0, "unchanged": 0, "side_effect": 0, "error": 0}
    rows, man = [], []
    for zone, base in ZONES:
        if not os.path.isdir(base):
            continue
        for doc in sorted(os.listdir(base)):
            mp = os.path.join(base, doc, "metadata.json")
            if not os.path.isfile(mp):
                continue
            if want is not None and doc not in want:
                continue
            try:
                before = _L(mp)
            except ValueError as e:
                stat["error"] += 1
                rows.append({"zone": zone, "doc": doc, "status": "error", "detail": str(e)})
                continue
            hits = candidate(before)
            if not hits:
                continue
            # —— 备份（只备份一次）——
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
            if not a.apply:
                stat["clear"] += 1
                rows.append({"zone": zone, "doc": doc, "status": "would_clear",
                             "detail": "; ".join("%s=%s(%s)" % h for h in hits)})
                continue
            if a.surgical:
                after = json.loads(json.dumps(before))
                blocked, fl = [], set(after.get("quality_flags") or [])
                for k, v, src in hits:
                    blocked.append({"field": k, "value": v, "source": src,
                                    "at": time.strftime("%Y-%m-%d %H:%M")})
                    after[k] = {"value": None,
                                "confidence": {"level": "low", "source": "proceedings_gate"}}
                    if k == "journal":
                        fl.discard("journal_from_code")
                        fl.discard("journal_from_filename")
                fl.add("journal_proceedings")
                if not _val(after.get("journal")):
                    fl.add("journal_missing")
                after["quality_flags"] = sorted(fl)
                q = dict(after.get("quality") or {})
                q["flags"] = sorted(fl)
                after["quality"] = q
                doc_quality._record_journal_blocked(os.path.join(base, doc), blocked)
                changed = _diff(before, after)
                extra = [k for k in changed if k not in ALLOW]
                if extra:
                    for f in files:
                        shutil.copy2(os.path.join(bd, f["name"]),
                                     os.path.join(base, doc, f["name"]))
                    stat["side_effect"] += 1
                    rows.append({"zone": zone, "doc": doc, "status": "side_effect",
                                 "detail": ",".join(extra)})
                    continue
                _W(mp, after)
                np_ = os.path.join(base, doc, "metadata_normalized.json")
                if os.path.isfile(np_):
                    nm = _L(np_)
                    f = nm.get("fields") or {}
                    for k, _v, _s in hits:
                        if k in f:
                            f[k] = {"raw": None, "normalized": None, "map": []}
                    nm["fields"] = f
                    nm["quality_flags"] = after.get("quality_flags") or []
                    nm["generated"] = time.strftime("%Y-%m-%d %H:%M")
                    _W(np_, nm)
                stat["clear"] += 1
                man.append({"zone": zone, "doc": doc, "files": files})
                rows.append({"zone": zone, "doc": doc, "status": "cleared_surgical",
                             "detail": "; ".join("%s=%s(%s)" % h for h in hits)})
                continue
            after, info = doc_quality.repair_metadata(before, os.path.join(base, doc))
            changed = _diff(before, after)
            extra = [k for k in changed if k not in ALLOW]
            if extra:
                for f in files:
                    shutil.copy2(os.path.join(bd, f["name"]),
                                 os.path.join(base, doc, f["name"]))
                stat["side_effect"] += 1
                rows.append({"zone": zone, "doc": doc, "status": "side_effect",
                             "detail": ",".join(extra)})
                continue
            if not changed:
                stat["unchanged"] += 1
                rows.append({"zone": zone, "doc": doc, "status": "unchanged",
                             "detail": "; ".join("%s=%s(%s)" % h for h in hits)})
                continue
            _W(mp, after)
            # normalized 侧车同步（fields.journal / journal_en）
            np_ = os.path.join(base, doc, "metadata_normalized.json")
            if os.path.isfile(np_):
                nm = _L(np_)
                f = nm.get("fields") or {}
                for k, _v, _s in hits:
                    if k in f:
                        f[k] = {"raw": None, "normalized": None, "map": []}
                nm["fields"] = f
                nm["quality_flags"] = after.get("quality_flags") or []
                nm["generated"] = time.strftime("%Y-%m-%d %H:%M")
                _W(np_, nm)
            stat["clear"] += 1
            man.append({"zone": zone, "doc": doc, "files": files})
            rows.append({"zone": zone, "doc": doc, "status": "cleared",
                         "detail": "; ".join("%s=%s(%s)" % h for h in hits)})

    if a.apply and man:
        mfp = os.path.join(BK, "MANIFEST.json")
        old = []
        if os.path.isfile(mfp):
            old = _L(mfp).get("files") or []
        seen = {(x["zone"], x["doc"]) for x in man}
        merged = [x for x in old if (x.get("zone"), x.get("doc")) not in seen] + man
        with io.open(mfp, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"task": TASK, "count": len(merged), "files": merged}, f,
                      ensure_ascii=False, indent=1)
        print("MANIFEST: %d 篇 -> %s" % (len(merged), mfp))

    out = os.path.join(HERE, "backfill_journal_rows.json")
    with io.open(out, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"task": TASK, "applied": bool(a.apply),
                   "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                   "summary": stat, "rows": rows}, f, ensure_ascii=False, indent=1)
    print("汇总: %s -> %s" % (json.dumps(stat, ensure_ascii=False), out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
