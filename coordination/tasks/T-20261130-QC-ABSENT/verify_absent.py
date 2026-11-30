# -*- coding: utf-8 -*-
"""T-20261130-QC-ABSENT 验收: 同分母前后对比(volume/issue 的状态分布)。

只读。输出按 document_type 分组的 (volume, issue) 状态计数, 以及两个门槛数:
  * article 类「缺卷或期」(MISSING) 篇数 —— 改动前后必须**完全相同**;
  * 全库「缺卷或期」篇数 —— 应只减掉真正判成 ABSENT/UNKNOWN 的非 article 篇。

用法:
    python coordination/tasks/T-20261130-QC-ABSENT/verify_absent.py [--json x.json]
"""
from __future__ import print_function

import argparse
import collections
import io
import json
import os
import sys

ROOT = "D:/处理工具/2/multidoc-ocr-compare-main"
WT = os.path.join(ROOT, ".worktrees", "workbuddy")
sys.path.insert(0, WT)

import qc                                                            # noqa: E402

ZR = (("A", "out"), ("B", os.path.join("zones", "zone_b", "out")))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default="")
    args = ap.parse_args(argv)

    st = collections.Counter()          # (type, field, state) -> n
    miss_both = collections.Counter()   # type -> 缺卷或期(MISSING)
    tot = collections.Counter()
    evid = []
    for z, rel in ZR:
        base = os.path.join(ROOT, rel)
        for d in sorted(os.listdir(base)):
            mp = os.path.join(base, d, "metadata.json")
            if not os.path.isfile(mp):
                continue
            m = json.load(io.open(mp, encoding="utf-8-sig")) or {}
            dt = m.get("document_type") or "article"
            tot[dt] += 1
            p = qc.presence_of(d, os.path.join(base, d), m)
            st[(dt, "volume", p.get("volume"))] += 1
            st[(dt, "issue", p.get("issue"))] += 1
            if p.get("volume") == qc.MISSING or p.get("issue") == qc.MISSING:
                miss_both[dt] += 1
            if qc.ABSENT in (p.get("volume"), p.get("issue")) or \
                    qc.UNKNOWN in (p.get("volume"), p.get("issue")):
                vf = getattr(qc, "vol_issue_evidence", None)     # 旧版本没有这个函数(A/B 基线跑)
                why = vf(d, os.path.join(base, d), m)[1] if vf else ""
                evid.append({"doc": d, "type": dt, "vol": p.get("volume"),
                             "iss": p.get("issue"), "why": why})

    print(u"语料 %d 篇" % sum(tot.values()))
    print(u"\n%-16s %5s  %s" % ("document_type", "篇数", "状态分布(volume / issue)"))
    for dt in sorted(tot):
        vs = {k[2]: v for k, v in st.items() if k[0] == dt and k[1] == "volume"}
        is_ = {k[2]: v for k, v in st.items() if k[0] == dt and k[1] == "issue"}
        fmt = lambda x: u",".join(u"%s=%d" % (k, x[k]) for k in sorted(x) if x[k])
        print(u"%-16s %5d  vol[%s]  iss[%s]" % (dt, tot[dt], fmt(vs), fmt(is_)))
    art = miss_both.get("article", 0)
    allb = sum(miss_both.values())
    print(u"\narticle 类缺卷或期(MISSING): %d / %d" % (art, tot.get("article", 0)))
    print(u"全库缺卷或期(MISSING): %d / %d = %.2f%%"
          % (allb, sum(tot.values()), 100.0 * allb / max(1, sum(tot.values()))))
    print(u"非 article 缺卷或期(MISSING): %d" % (allb - art))
    print(u"\n带 ABSENT/UNKNOWN 的篇数: %d" % len(evid))
    for e in evid[:15]:
        print(u"  %-46s %-14s vol=%-12s iss=%-12s %s"
              % (e["doc"][:46], e["type"], e["vol"], e["iss"], e["why"][:60]))
    if args.json:
        with io.open(args.json, "w", encoding="utf-8") as fh:
            json.dump({"total": sum(tot.values()), "by_type": dict(tot),
                       "miss_both": dict(miss_both), "evidence": evid},
                      fh, ensure_ascii=False, indent=1)
        print(u"[json] %s" % args.json)
    return 0


if __name__ == "__main__":
    sys.exit(main())
