# -*- coding: utf-8 -*-
"""T-20261201-JP-AUDIT-FIX 验收量具: volume_source / volume_conflict 覆盖口径。

口径(写死在代码里, 报数必须带分母):
  分母 = out/ 与 zones/zone_b/out/ 下有 metadata.json 的目录(两区合计);
  覆盖 = 该篇 volume 非空 且 audit.issue.volume_source 非空。
  注意 `volume_source == "none"` 是**有值**的判定(本篇无卷号证据), 不是缺失;
  `"unverified"` = 有卷号但用当前来源行复算不出同值(证据不可追溯)。

用法: python verify_vsource.py [--json]
"""
import argparse
import collections
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, WT)


def _L(p):
    with io.open(p, encoding="utf-8-sig") as f:
        return json.load(f)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    tot = 0
    vol_nonnull = 0
    covered = 0
    dist = collections.Counter()
    fallback, no_src, unverified = [], [], []
    vc = []
    z1 = None
    for zone, base in (("A", os.path.join(WT, "out")),
                       ("B", os.path.join(WT, "zones", "zone_b", "out"))):
        if not os.path.isdir(base):
            continue
        for doc in sorted(os.listdir(base)):
            dd = os.path.join(base, doc)
            mp, apth = os.path.join(dd, "metadata.json"), os.path.join(dd, "metadata_audit.json")
            if not os.path.isfile(mp):
                continue
            tot += 1
            vol = (_L(mp).get("volume") or {}).get("value")
            if vol is None:
                continue
            vol_nonnull += 1
            seg = (_L(apth).get("issue") or {}) if os.path.isfile(apth) else {}
            src = seg.get("volume_source")
            dist[str(src)] += 1
            if src is None:
                no_src.append([zone, doc])
            else:
                covered += 1
                if src == "issue_fallback":
                    fallback.append([zone, doc])
                elif src == "unverified":
                    unverified.append([zone, doc])
            if seg.get("volume_conflict"):
                vc.append([zone, doc, seg["volume_conflict"]])
            if doc == "2025_1":
                z1 = {"zone": zone, "doc": doc, "volume": vol, "volume_source": src,
                      "volume_candidates": seg.get("volume_candidates"),
                      "issue_candidates": seg.get("issue_candidates")}
    out = {"分母(有 metadata 的篇)": tot,
           "volume 非空的篇": vol_nonnull,
           "其中 volume_source 非空": covered,
           "覆盖率": ("%.2f%%" % (100.0 * covered / vol_nonnull)) if vol_nonnull else "n/a",
           "volume_source 分布(仅 volume 非空)": dict(dist),
           "issue_fallback 篇数": len(fallback),
           "issue_fallback 明细": fallback,
           "unverified 篇数": len(unverified),
           "缺 volume_source 的篇数": len(no_src),
           "缺 volume_source 明细(前20)": no_src[:20],
           "volume_conflict 非空篇数": len(vc),
           "volume_conflict 明细": vc,
           "2025_1": z1}
    if a.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
    else:
        for k, v in out.items():
            if k.endswith("明细") or k.endswith("明细(前20)"):
                continue
            print("%-34s %s" % (k, json.dumps(v, ensure_ascii=False) if not isinstance(v, str) else v))
    return 0


if __name__ == "__main__":
    sys.exit(main())
