# -*- coding: utf-8 -*-
"""联合求解 shadow 原型 v2：只读现有产物，产出「卷/期」新解并与 gold 对比。

证据：
  metadata_audit.issue.volume_candidates  (键形如 "vol:46" / "vol:68B")
  metadata_audit.issue.issue_candidates   (键为裸数字)
  + 目录名 id_code_vol_issue
  + 同刊账本（由「多页一致」的卷号构建）

打分：
  页眉候选: 2 + min(2, 支持页数-1)     (1 页=2, >=3 页=4)
  文件名:   +2
  账本:     +3
约束: 卷!=期；卷/期为 1-3 位数字(可带 1 个字母)；年份 1900-2030；拒绝 0。
两种合并策略：
  aggressive = 直接用求解值
  conservative = 仅当 (现状为空) 或 (求解值来自页眉且支持>=2 且与现状不同) 时才替换

用法: python coordination/eval/joint_shadow.py [--gold ...] [--json ...]
"""
import argparse
import io
import json
import os
import re
import sys
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
import direct_accuracy as da  # noqa: E402

RE_ID = re.compile(r"^(\d+)_([A-Za-z][A-Za-z0-9.\-]{2,})_(\d+)_(\d+)_")
RE_NUM = re.compile(r"^[0-9]{1,3}[A-Za-z]?$")


def num(v):
    s = str(v or "").strip()
    if s.startswith("vol:"):
        s = s[4:]
    if not RE_NUM.match(s):
        return None
    if set(s) <= {"0"}:
        return None
    return s


def cands(aud, key):
    out = {}
    for v, pages in ((aud.get(key) or {}) if isinstance(aud, dict) else {}).items():
        n = num(v)
        if n is None:
            continue
        out[n] = max(out.get(n, 0), len(pages or []))
    return out


def build_ledger(docs_meta):
    led = defaultdict(lambda: defaultdict(set))
    for meta, audit in docs_meta:
        j = da.val(meta, "journal")
        y = da.val(meta, "year")
        if not j or not y:
            continue
        try:
            y = int(str(y)[:4])
        except Exception:
            continue
        vc = cands((audit or {}).get("issue") or {}, "volume_candidates")
        multi = [v for v, s in vc.items() if s >= 2]
        if len(multi) == 1:
            led[da.fold(str(j))][y].add(multi[0])
    return led


def solve(meta, audit, led):
    iss = ((audit or {}).get("issue") or {})
    vc = cands(iss, "volume_candidates")
    ic = cands(iss, "issue_candidates")
    try:
        y = int(str(da.val(meta, "year"))[:4])
    except Exception:
        y = None
    fn = RE_ID.match(str(da.val(meta, "doc") or ""))
    fvol = num(fn.group(3)) if fn else None
    fiss = num(fn.group(4)) if fn else None
    j = da.val(meta, "journal")

    def sc(c):
        return 2 + min(2, max(0, c - 1))

    vs = {v: sc(c) for v, c in vc.items()}
    isc = {v: sc(c) for v, c in ic.items()}
    if fvol:
        vs[fvol] = vs.get(fvol, 0) + 2
    if fiss:
        isc[fiss] = isc.get(fiss, 0) + 2
    if j and y and led:
        for lv in led.get(da.fold(str(j)), {}).get(y, set()):
            vs[lv] = vs.get(lv, 0) + 3

    def pick(scores):
        if not scores:
            return None, 0, None
        ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
        best, bs = ranked[0]
        conflict = None
        if len(ranked) > 1 and ranked[1][1] == bs and ranked[1][0] != best:
            conflict = {"candidates": [best, ranked[1][0]], "reason": "同分不同值"}
        return best, bs, conflict

    vol, vscore, vconf = pick(vs)
    iv, iscore, iconf = pick(isc)
    if vol is not None and iv is not None and vol == iv:
        if (vc.get(vol) or 0) >= (ic.get(iv) or 0):
            alt = [v for v in sorted(isc, key=lambda x: -isc[x]) if v != vol]
            iv = alt[0] if alt else None
        else:
            alt = [v for v in sorted(vs, key=lambda x: -vs[x]) if v != iv]
            vol = alt[0] if alt else None

    def src(v, table, fname):
        if v is None:
            return None
        if v in table:
            return "header"
        if v == fname:
            return "filename"
        return "ledger"

    return {"volume": vol, "issue": iv,
            "volume_src": src(vol, vc, fvol), "issue_src": src(iv, ic, fiss),
            "volume_support": vc.get(vol, 0) if vol else 0,
            "issue_support": ic.get(iv, 0) if iv else 0,
            "conflict": {"volume": vconf, "issue": iconf} if (vconf or iconf) else None}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gold", default=os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"))
    ap.add_argument("--json", default=os.path.join(ROOT, "coordination", "eval", "joint_shadow.json"))
    a = ap.parse_args()

    docs_meta = []
    for zone, r in da.ROOTS.items():
        if not os.path.isdir(r):
            continue
        for d in sorted(os.listdir(r)):
            fp = os.path.join(r, d, "metadata.json")
            ap_ = os.path.join(r, d, "metadata_audit.json")
            if not os.path.isfile(fp):
                continue
            try:
                m = json.load(io.open(fp, encoding="utf-8"))
                au = json.load(io.open(ap_, encoding="utf-8")) if os.path.isfile(ap_) else {}
            except Exception:
                continue
            docs_meta.append((m, au))
    led = build_ledger(docs_meta)

    gold = json.load(io.open(a.gold, encoding="utf-8"))
    stat = {k: {"n": 0, "cur": 0, "agg": 0, "cons": 0, "imp_cons": 0, "reg_cons": 0,
                "imp_agg": 0, "reg_agg": 0} for k in ("卷", "期")}
    samples = []
    for d in gold.get("docs") or []:
        pres = d.get("presence") or {}
        zone, doc = d.get("zone"), d.get("doc")
        dd = os.path.join(da.ROOTS[zone], doc)
        fp = os.path.join(dd, "metadata.json")
        if not os.path.isfile(fp):
            continue
        try:
            m = json.load(io.open(fp, encoding="utf-8"))
            au = json.load(io.open(os.path.join(dd, "metadata_audit.json"), encoding="utf-8"))
        except Exception:
            continue
        res = solve(m, au, led)
        for cls, field, gfield, ikey in (("卷", "volume", "volume", "volume"),
                                         ("期", "issue", "issue", "issue")):
            if pres.get(cls) != "present":
                continue
            st = stat[cls]
            st["n"] += 1
            gv = d.get(gfield)
            cur = da.val(m, field)
            sh = res["volume" if cls == "卷" else "issue"]
            sup = res["volume_support" if cls == "卷" else "issue_support"]
            src = res["volume_src" if cls == "卷" else "issue_src"]
            cons = cur
            if (not da.els(cur)) or (sh and src == "header" and sup >= 2 and str(sh) != str(cur)):
                cons = sh
            cur_ok = bool(da.els(cur)) and da.same(cls, gv, cur)
            agg_ok = bool(sh) and da.same(cls, gv, sh)
            cons_ok = bool(da.els(cons)) and da.same(cls, gv, cons)
            st["cur"] += 1 if cur_ok else 0
            st["agg"] += 1 if agg_ok else 0
            st["cons"] += 1 if cons_ok else 0
            st["imp_agg"] += 1 if (agg_ok and not cur_ok) else 0
            st["reg_agg"] += 1 if (cur_ok and not agg_ok) else 0
            st["imp_cons"] += 1 if (cons_ok and not cur_ok) else 0
            st["reg_cons"] += 1 if (cur_ok and not cons_ok) else 0
            if (cur_ok and not cons_ok) or (not cur_ok and cons_ok):
                samples.append({"doc": doc, "cls": cls, "gold": gv, "cur": cur,
                                "shadow": sh, "cons": cons, "src": src, "support": sup})

    out = {"ledger_journals": len(led), "stat": stat, "changes": samples[:80]}
    with io.open(a.json, "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")
    for cls in ("卷", "期"):
        s = stat[cls]
        n = max(1, s["n"])
        print("%s: n=%d 现状 %.1f%% | 激进 %.1f%% (+%d/-%d) | 保守 %.1f%% (+%d/-%d)" % (
            cls, s["n"], 100.0 * s["cur"] / n, 100.0 * s["agg"] / n, s["imp_agg"], s["reg_agg"],
            100.0 * s["cons"] / n, s["imp_cons"], s["reg_cons"]))
    print("ledger_journals=%d | json: %s" % (len(led), a.json))


if __name__ == "__main__":
    main()
