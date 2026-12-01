# -*- coding: utf-8 -*-
"""T-20261201-JP-CITE-BLOCK 验收量具。

三块:
  ① 全库口径: 分母 / citation_spans 非空 / 双空率 / 总数(与工单基线对位)
  ② 一致性: span 非空却仍挂 `citations_missing` flag 的篇数(必须 0)
  ③ 不回退: 用主工作区备份 `coordination/backups/<TASK>/<zone>/<doc>/metadata.json`
     逐篇比对 `references`(必须逐条相同 —— 本任务只补 span, 一个字都不该动文献表),
     并给出 span 前后条数

用法: python verify_cite.py [--json]
"""
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
MAIN = WT.split(os.sep + ".worktrees" + os.sep)[0]
TASK = "T-20261201-JP-CITE-BLOCK"
BK = os.path.join(MAIN, "coordination", "backups", TASK)

BASELINE = {          # 工单 §4 「现状」给出的改造前基线
    "分母": 1990,
    "双空": 944,       # 47.44%
    "span非空": 1046,  # 52.56%
}


def _L(p):
    with io.open(p, encoding="utf-8-sig") as f:
        return json.load(f)


def _bases():
    for zone, base in (("A", os.path.join(WT, "out")),
                       ("B", os.path.join(WT, "zones", "zone_b", "out"))):
        if os.path.isdir(base):
            yield zone, base


def main():
    a = sys.argv[1:]
    as_json = "--json" in a
    docs = spans = double = dbl_no_refs = 0
    fref_only = 0
    flag_bad = []
    kinds = {}
    for zone, base in _bases():
        for doc in sorted(os.listdir(base)):
            dd = os.path.join(base, doc)
            mp = os.path.join(dd, "metadata.json")
            if not os.path.isfile(mp):
                continue
            m = _L(mp)
            docs += 1
            sp = m.get("citation_spans") or []
            fr = m.get("footnote_refs") or []
            if sp:
                spans += 1
                for s in sp:
                    kinds[s.get("kind")] = kinds.get(s.get("kind"), 0) + 1
                if "citations_missing" in (m.get("quality_flags") or []):
                    flag_bad.append("%s/%s" % (zone, doc))
            elif fr:
                fref_only += 1
            else:
                double += 1
                if not (m.get("references") or []):
                    dbl_no_refs += 1
    # ③ 备份回比
    ref_diff, span_rows = [], []
    for zone in ("A", "B"):
        bdir = os.path.join(BK, zone)
        if not os.path.isdir(bdir):
            continue
        base = os.path.join(WT, "out") if zone == "A" \
            else os.path.join(WT, "zones", "zone_b", "out")
        for doc in sorted(os.listdir(bdir)):
            bmp = os.path.join(bdir, doc, "metadata.json")
            cmp_ = os.path.join(base, doc, "metadata.json")
            if not (os.path.isfile(bmp) and os.path.isfile(cmp_)):
                continue
            b, c = _L(bmp), _L(cmp_)
            br, cr = b.get("references") or [], c.get("references") or []
            if json.dumps(br, sort_keys=True, ensure_ascii=False) != \
                    json.dumps(cr, sort_keys=True, ensure_ascii=False):
                ref_diff.append("%s/%s %d->%d" % (zone, doc, len(br), len(cr)))
            span_rows.append((zone, doc, len(b.get("citation_spans") or []),
                              len(c.get("citation_spans") or [])))
    out = {
        "分母": docs,
        "span 非空 篇/率": [spans, "%.2f%%" % (100.0 * spans / docs)],
        "双空 篇/率": [double, "%.2f%%" % (100.0 * double / docs)],
        "  其中无 references(结构性)": dbl_no_refs,
        "只有 footnote_refs 篇(不计双空)": fref_only,
        "span 总条数": sum(kinds.values()),
        "kind 分布": kinds,
        "span 非空但 flag 仍写 citations_missing": len(flag_bad),
        "备份回比 篇数": len(span_rows),
        "references 被改动篇(必须 0)": ref_diff,
        "基线": BASELINE,
    }
    if as_json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return 0
    for k, v in out.items():
        print("%-36s %s" % (k, v))
    chg = [r for r in span_rows if r[2] != r[3]]
    gain = [r for r in span_rows if r[3] > r[2]]
    lose = [r for r in span_rows if r[3] < r[2]]
    print("\n备份回比: 条数变化 %d 篇 (增 %d / 减 %d / 不变 %d)"
          % (len(chg), len(gain), len(lose), len(span_rows) - len(chg)))
    for zone, doc, b, c in lose[:10]:
        print("  减 %s %-42s %d -> %d" % (zone, doc[:42], b, c))
    return 0


if __name__ == "__main__":
    sys.exit(main())
