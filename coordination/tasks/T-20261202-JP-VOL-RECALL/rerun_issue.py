# -*- coding: utf-8 -*-
"""T-20261202-JP-VOL-RECALL 定点回刷：只重算并写 volume / issue，其余字段字节不动。

为什么不用 issue_doc 整段：它会连带写 journal/journal_en/pages/keywords，而存量
metadata 的这些字段带 normalize 产出的 `normalized` 键，整段重写会把这些键抹掉
（实测 295 篇全部「越界」，全被 §5.1 断言打回）。做法沿用
coordination/tasks/T-20261130-JP-AUDIT/refresh_vol.py：调 metapy.issue.extract()
拿结果，只落 volume/issue 两个字段 + audit.issue 里的证据键。

策略（本卡）：**只加不覆盖** —— 只在原值为空时补，已有值一概不动（「零回退」）。

用法:
  python rerun_issue.py --gold-only            # 预览
  python rerun_issue.py --gold-only --apply    # 落盘（逐篇备份到 backups/<TASK>/<suffix>/）
  python rerun_issue.py --restore --suffix v1
"""
import argparse
import collections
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

import metapy.issue as issue  # noqa: E402

TASK = "T-20261202-JP-VOL-RECALL"
BK = os.path.join(MAIN, "coordination", "backups", TASK)
FILES = ("metadata.json", "metadata_normalized.json", "metadata_audit.json")
ZONES = {"A": os.path.join(WT, "out"), "B": os.path.join(WT, "zones", "zone_b", "out")}
KEYS = ("volume", "issue")
PID = __import__("re").compile(r"(?<![\d])(\d{1,4})_(\d{1,4})_\1(?=[_-]|$)")


def _L(p):
    with io.open(p, encoding="utf-8-sig") as f:
        return json.load(f)


def _W(p, obj):
    tmp = p + ".tmp"
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def _sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 16), b""):
            h.update(b)
    return h.hexdigest()


def _val(m, k):
    v = m.get(k)
    return v.get("value") if isinstance(v, dict) else v


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gold-only", action="store_true")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--restore", action="store_true")
    ap.add_argument("--overwrite", action="store_true",
                    help="连已有值也按重算结果改写（默认只加不覆盖）")
    ap.add_argument("--suffix", default="v1")
    a = ap.parse_args()
    global BK
    BK = os.path.join(BK, a.suffix)

    if a.restore:
        man = _L(os.path.join(BK, "MANIFEST.json"))
        n = 0
        for x in man["files"]:
            for f in x["files"]:
                s = os.path.join(BK, x["zone"], x["doc"], f["name"])
                d = os.path.join(ZONES[x["zone"]], x["doc"], f["name"])
                if os.path.isfile(s):
                    shutil.copy2(s, d)
                    n += 1
        print("已恢复 %d 个文件" % n)
        return 0

    docs = []
    if a.gold_only:
        g = _L(os.path.join(WT, "coordination", "eval", "eval16_gold.json"))
        docs = [(d["zone"], d["doc"]) for d in g["docs"]]
    else:
        for z, base in ZONES.items():
            for doc in sorted(os.listdir(base)):
                if os.path.isfile(os.path.join(base, doc, "metadata.json")):
                    docs.append((z, doc))

    plan, skipped = [], []
    for z, doc in docs:
        base = ZONES[z]
        dd = os.path.join(base, doc)
        mp = os.path.join(dd, "metadata.json")
        if not os.path.isfile(mp):
            continue
        meta = _L(mp)
        pages, pdata, source, _pv = issue.collect_source(dd, meta)
        if not source:
            skipped.append((doc, "无来源行"))
            continue
        try:
            res = issue.extract(source, len(pages), issue.excluded_heads(meta))
        except Exception as e:                       # noqa: BLE001
            skipped.append((doc, "%s: %s" % (type(e).__name__, e)))
            continue
        audit = res.pop("_audit")
        res.pop("_internal", None)
        nv = (res["volume"] or {}).get("value")
        ni = (res["issue"] or {}).get("value")
        ov, oi = _val(meta, "volume"), _val(meta, "issue")
        # 与目录名（J-STAGE doc-id 的 `卷_期_卷_页`）冲突就不落盘：00793 日本文学
        # 的「近世部会日程」把『佐多稲子全集』第1巻读成卷号 1，目录名写的是 59。
        pm = PID.search(doc)
        did_v = pm.group(1) if pm else None
        did_i = pm.group(2) if pm else None
        add_v = ov is None and nv is not None and (did_v is None or str(nv) == did_v)
        # 通巻号期刊（issue 由「N号」双填而来）不看目录名的期槽：J-STAGE 把它们记成
        # `<卷>_0_<卷>_<页>`，槽位 0 表示「无独立期号」，但 gold 把 N 记成期（01218/01532）。
        _tong = audit.get("issue_from_tongkwan") is not None
        add_i = (oi is None and ni is not None
                 and (did_i is None or str(ni) == did_i or _tong))
        chg_v = a.overwrite and ov is not None and nv != ov
        chg_i = a.overwrite and oi is not None and ni != oi
        if not (add_v or add_i or chg_v or chg_i):
            continue
        plan.append({"zone": z, "doc": doc, "dir": dd, "meta": meta,
                     "vol": res["volume"], "iss": res["issue"], "audit": audit,
                     "ov": ov, "oi": oi, "nv": nv, "ni": ni,
                     "fields": [k for k, f in (("volume", add_v or chg_v), ("issue", add_i or chg_i)) if f]})

    c = collections.Counter()
    for p in plan:
        c["+" + ",".join(p["fields"])] += 1
    print("语料 %d 篇；待补 %d 篇（跳过 %d）%s" % (
        len(docs), len(plan), len(skipped), dict(c)))
    if not a.apply:
        for p in plan[:15]:
            print("  ", p["doc"], p["ov"], "->", p["nv"], "|", p["oi"], "->", p["ni"])
        print("(预览模式，加 --apply 落盘)")
        return 0

    done, viol = [], []
    for p in plan:
        d = p["dir"]
        bk = os.path.join(BK, p["zone"], p["doc"])
        files = []
        os.makedirs(bk, exist_ok=True)
        for fn in FILES:
            s = os.path.join(d, fn)
            if not os.path.isfile(s):
                continue
            b = os.path.join(bk, fn)
            if not os.path.isfile(b):
                shutil.copy2(s, b)
            files.append({"name": fn, "sha256": _sha(b)})
        try:
            mp = os.path.join(d, "metadata.json")
            meta = _L(mp)
            before = dict(meta)
            if "volume" in p["fields"]:
                meta["volume"] = p["vol"]
            if "issue" in p["fields"]:
                meta["issue"] = p["iss"]
            diff = [k for k in set(before) | set(meta)
                    if json.dumps(before.get(k), sort_keys=True, ensure_ascii=False)
                    != json.dumps(meta.get(k), sort_keys=True, ensure_ascii=False)]
            extra = [k for k in diff if k not in KEYS]
            if extra:
                viol.append((p["doc"], ",".join(extra)))
                continue
            _W(mp, meta)
            sp = os.path.join(d, "metadata_normalized.json")
            if os.path.isfile(sp):
                side = _L(sp)
                f = side.get("fields") or {}
                for k in p["fields"]:
                    if k in f:
                        if isinstance(f[k], dict):
                            f[k]["value"] = (p["vol"] if k == "volume" else p["iss"]).get("value")
                            f[k]["confidence"] = (p["vol"] if k == "volume" else p["iss"]).get("confidence")
                        else:
                            f[k] = (p["vol"] if k == "volume" else p["iss"]).get("value")
                side["fields"] = f
                _W(sp, side)
            apth = os.path.join(d, "metadata_audit.json")
            audit = _L(apth) if os.path.isfile(apth) else {}
            seg = audit.get("issue") if isinstance(audit.get("issue"), dict) else {}
            for k in ("volume_source", "volume_conflict", "volume_candidates",
                      "issue_candidates", "issue_dropped_same_as_volume",
                      "issue_from_tongkwan", "tongkwan"):
                if k in p["audit"]:
                    seg[k] = p["audit"].get(k)
            audit["issue"] = seg
            _W(apth, audit)
            done.append({"zone": p["zone"], "doc": p["doc"], "fields": p["fields"],
                         "files": files,
                         "before": {"volume": p["ov"], "issue": p["oi"]},
                         "after": {"volume": (p["vol"] or {}).get("value"),
                                   "issue": (p["iss"] or {}).get("value")}})
        except Exception as e:                       # noqa: BLE001
            for fn in FILES:
                s = os.path.join(bk, fn)
                if os.path.isfile(s):
                    shutil.copy2(s, os.path.join(d, fn))
            viol.append((p["doc"], "%s: %s" % (type(e).__name__, e)))

    if done:
        mfp = os.path.join(BK, "MANIFEST.json")
        old = _L(mfp)["files"] if os.path.isfile(mfp) else []
        seen = {(x["zone"], x["doc"]) for x in old}
        merged = old + [x for x in done if (x["zone"], x["doc"]) not in seen]
        _W(mfp, {"task": TASK, "count": len(merged), "files": merged})
        print("MANIFEST: %d 篇 -> %s" % (len(merged), mfp))
    print("已写 %d 篇, 跳过 %d, 违例 %d" % (len(done), len(skipped), len(viol)))
    for v in viol[:10]:
        print("  [违例]", v)
    return 0


if __name__ == "__main__":
    sys.exit(main())
