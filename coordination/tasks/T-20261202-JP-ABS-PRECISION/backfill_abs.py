# -*- coding: utf-8 -*-
"""T-20261202-JP-ABS-PRECISION 定点回刷：对**存量** abstract 做结构取证，无证据的清空。

为什么不重跑 abs 段：磁盘上的 abstract 是历史版本产物，`abs.abstract_doc` 重算会连
`abstract_en`/`keywords_lines`/`title_en` 一起改写，实测 67 篇会直接把摘要算没（存量与当前
代码有漂移），上一轮就是这么翻车的（见 backfill_abs_rerun_round1.py 的教训）。所以这里只做
**外科清空**：

  1. 用 `abs.abstract_gate()`（与生产同一函数）判当前值；
  2. 判否决 → `abstract.value = null` + `source=abstract_gate`，理由写
     `metadata_audit.json` 的 `abstract.basis`（验收要求逐篇留痕）；
  3. `quality_flags` 重算：加 `abstract_missing` / `abstract_en_only`（与 doc_quality 同口径）；
  4. 只允许动 `abstract` / `quality_flags` / `quality` / `generated` 四键，越界整篇回滚。

备份：主工作区 coordination/backups/T-20261202-JP-ABS-PRECISION/<区>/<doc>/ 三件套 + MANIFEST。

用法：
  python backfill_abs.py               # 干跑
  python backfill_abs.py --apply       # 落盘
  python backfill_abs.py --restore     # 按 MANIFEST 盖回
"""
import argparse
import hashlib
import io
import json
import os
import re
import shutil
import sys
import time
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
MAIN = WT.split(os.sep + ".worktrees" + os.sep)[0]
sys.path.insert(0, WT)
from metapy import abs as absmod  # noqa: E402

TASK = "T-20261202-JP-ABS-PRECISION"
BK = os.path.join(MAIN, "coordination", "backups", TASK)
FILES = ("metadata.json", "metadata_normalized.json", "metadata_audit.json")
ZONES = (("A", os.path.join(WT, "out")), ("B", os.path.join(WT, "zones", "zone_b", "out")))
ALLOW = {"abstract", "quality_flags", "quality", "generated"}
PUNCT = re.compile(u"[\\s\u3000.,，、;；:：・·\\-—―‐–_/\\\\()\\[\\]{}<>「」『』（）【】〈〉《》*＊#＃]")


def fold(s):
    return PUNCT.sub("", unicodedata.normalize("NFKC", str(s or "")).lower())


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


def judge(base, value, title_text):
    """返回 (ok, reason)。定位不到原文位置时按「无法取证」保留。"""
    fp0 = os.path.join(base, "unified", "page_0.json")
    if not os.path.isfile(fp0):
        return True, "无首页产物"
    j0 = json.load(io.open(fp0, encoding="utf-8"))
    probe = fold(value)[:24]
    y = None
    for u in sorted(j0["unified"], key=lambda b: (b["box"][1], b["box"][0])):
        if probe and probe in fold(u.get("main_text") or ""):
            y = u["box"][1]
            break
    if y is None:
        return True, "定位不到原文块(保留)"
    return absmod.abstract_gate(j0, y, value, title_text)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--restore", action="store_true")
    ap.add_argument("--docs", default="")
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

    stat = {"clear": 0, "keep": 0, "no_pos": 0, "side_effect": 0, "error": 0}
    rows, man = [], []
    reasons = {}
    for zone, base_root in ZONES:
        if not os.path.isdir(base_root):
            continue
        for doc in sorted(os.listdir(base_root)):
            base = os.path.join(base_root, doc)
            mp = os.path.join(base, "metadata.json")
            if not os.path.isfile(mp):
                continue
            if want is not None and doc not in want:
                continue
            try:
                m = _L(mp)
            except ValueError as e:
                stat["error"] += 1
                rows.append({"zone": zone, "doc": doc, "status": "error", "detail": str(e)})
                continue
            av = _val(m.get("abstract"))
            if not av:
                continue
            t = m.get("title") or {}
            tv = t.get("value") if isinstance(t, dict) else t
            ok, why = judge(base, av, tv)
            if ok:
                stat["no_pos" if why.startswith("定位不到") else "keep"] += 1
                continue
            reasons[why] = reasons.get(why, 0) + 1
            if not a.apply:
                stat["clear"] += 1
                rows.append({"zone": zone, "doc": doc, "status": "would_clear", "detail": why,
                             "head": av[:60]})
                continue
            # 备份
            bd = os.path.join(BK, zone, doc)
            files = []
            for fn in FILES:
                sp = os.path.join(base, fn)
                if not os.path.isfile(sp):
                    continue
                os.makedirs(bd, exist_ok=True)
                bp = os.path.join(bd, fn)
                if not os.path.isfile(bp):
                    shutil.copy2(sp, bp)
                files.append({"name": fn, "sha256": _sha(bp)})
            after = json.loads(json.dumps(m))
            after["abstract"] = {"value": None,
                                 "confidence": {"level": "low", "source": "abstract_gate"}}
            fl = set(after.get("quality_flags") or [])
            if _val(after.get("abstract_en")):
                fl.add("abstract_en_only")
                fl.discard("abstract_missing")
            else:
                fl.add("abstract_missing")
            after["quality_flags"] = sorted(fl)
            q = dict(after.get("quality") or {})
            q["flags"] = sorted(fl)
            after["quality"] = q
            after["generated"] = time.strftime("%Y-%m-%d %H:%M")
            extra = [k for k in set(m) | set(after) if m.get(k) != after.get(k) and k not in ALLOW]
            if extra:
                for f in files:
                    shutil.copy2(os.path.join(bd, f["name"]), os.path.join(base, f["name"]))
                stat["side_effect"] += 1
                rows.append({"zone": zone, "doc": doc, "status": "side_effect", "detail": why})
                continue
            _W(mp, after)
            # 审计: 写明清空理由
            afp = os.path.join(base, "metadata_audit.json")
            if os.path.isfile(afp):
                au = _L(afp)
                seg = au.get("abstract") or {}
                if not isinstance(seg, dict):
                    seg = {}
                seg["basis"] = "清空(结构闸门): %s" % why
                seg["gate"] = "T-20261202-JP-ABS-PRECISION"
                seg["cleared_value"] = av[:200]
                au["abstract"] = seg
                _W(afp, au)
            # normalized 侧车同步
            np_ = os.path.join(base, "metadata_normalized.json")
            if os.path.isfile(np_):
                nm = _L(np_)
                f = nm.get("fields") or {}
                if "abstract" in f:
                    f["abstract"] = {"raw": None, "normalized": None, "map": []}
                nm["fields"] = f
                nm["quality_flags"] = after["quality_flags"]
                nm["generated"] = time.strftime("%Y-%m-%d %H:%M")
                _W(np_, nm)
            stat["clear"] += 1
            man.append({"zone": zone, "doc": doc, "files": files})
            rows.append({"zone": zone, "doc": doc, "status": "cleared", "detail": why,
                         "head": av[:60]})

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

    out = os.path.join(HERE, "backfill_abs_rows.json")
    with io.open(out, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"task": TASK, "applied": bool(a.apply),
                   "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                   "summary": stat, "reasons": reasons, "rows": rows}, f,
                  ensure_ascii=False, indent=1)
    print("汇总: %s" % json.dumps(stat, ensure_ascii=False))
    print("清空理由分布: %s" % json.dumps(reasons, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
