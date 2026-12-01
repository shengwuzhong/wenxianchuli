# -*- coding: utf-8 -*-
"""60 篇双标抽样（种子 20261202）+ 一致率比对 + 仲裁队列。

三种用法:
  python dual_sample.py --pick      # 从 703 篇里抽 60 篇, 出 dual_sheet.csv
  python dual_sample.py --compare   # 比 A/B 两份标注, 算一致率, 写 dual_result.json
                                    #   不一致条目写 adjudication.jsonl
  python dual_sample.py --judge DOC --zone A --field 关键词 --verdict A --reason "…"
                                    # 人工裁决写回 adjudication.jsonl

一致率口径（工单 §4）: 条目 = 16 类 × 60 篇 = 960 条。
  · presence 相同 = 一致
  · presence 都是 present 但值不同 = 不一致（值级分歧，同样要仲裁）
  · 任一侧缺失/未标 = 记 missing, 不算一致也不算不一致（单列 dual_missing）
"""
from __future__ import print_function

import argparse
import collections
import csv
import io
import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CSV = os.path.join(HERE, "sample.csv")
SHEET = os.path.join(HERE, "dual_sheet.csv")
RESULT = os.path.join(HERE, "dual_result.json")
ADJ = os.path.join(HERE, "adjudication.jsonl")
DNA = os.path.join(HERE, "annot")            # A 标 = 主标注（盲评产出复用）
DNB = os.path.join(HERE, "annot_dual", "B")  # B 标 = 独立第二标注

SEED = 20261202
N_DUAL = 60
CLASSES = ("标题", "作者", "机构", "期刊", "出版年", "卷", "期", "页码",
           "关键词", "摘要", "正文", "引文句", "参考文献", "基金", "软件", "数据集")
VALUE_OF = {
    "标题": ("title",), "作者": ("authors",), "机构": ("affiliations",),
    "期刊": ("journal", "journal_en"), "出版年": ("year",),
    "卷": ("volume",), "期": ("issue",), "页码": ("pages_range",),
    "关键词": ("keywords",), "摘要": ("abstract", "abstract_en"),
    "正文": ("body_excerpt",), "引文句": ("citation_spans",),
    "参考文献": ("references",), "基金": ("funding",),
    "软件": ("software",), "数据集": ("datasets",),
}


def nfkc_key(v):
    import re
    import unicodedata
    if isinstance(v, list):
        return tuple(sorted(nfkc_key(x) for x in v))
    if v is None:
        return ""
    s = unicodedata.normalize("NFKC", str(v))
    return re.sub(r"\s+", "", s)


def pick():
    rows = list(csv.DictReader(io.open(CSV, encoding="utf-8")))
    rng = random.Random(SEED)
    order = list(range(len(rows)))
    rng.shuffle(order)
    pick_idx = sorted(order[:N_DUAL])
    with io.open(SHEET, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["doc", "zone", "document_type", "分层原因", "A已标", "B已标", "仲裁条数"])
        for i in pick_idx:
            r = rows[i]
            w.writerow([r["doc"], r["zone"], r["document_type"], r["分层原因"], "否", "否", 0])
    print("双标抽 %d 篇 (种子 %d) -> %s" % (len(pick_idx), SEED, SHEET))
    return 0


def load(p):
    with io.open(p, encoding="utf-8-sig") as f:
        return json.load(f)


def compare(write=True):
    """一致率口径（工单 §4 + Integrator 2026-12-01 收口口径）：

      · 两边 present → 值按 NFKC + 去空白后逐字相等才算一致
      · 两边 absent_in_source → 一致
      · 两边 unknown → 一致（同口径"判不了"）
      · **任一边是 missing → 一律不算一致**，进仲裁
        （missing = 标注失败，与 absent_in_source 的"原文确实没有"是两回事，
         混算会把标注失败洗成一致）
      · 状态不同（present vs absent 等）→ 不一致
    """
    rows = list(csv.DictReader(io.open(SHEET, encoding="utf-8")))
    agree = dis = notag = 0
    adj = []
    per_class = collections.Counter()
    for r in rows:
        doc, zone = r["doc"], r["zone"]
        pa = os.path.join(DNA, zone, doc + ".json")
        pb = os.path.join(DNB, zone, doc + ".json")
        if not (os.path.isfile(pa) and os.path.isfile(pb)):
            notag += len(CLASSES)
            continue
        a, b = load(pa), load(pb)
        for c in CLASSES:
            sa = (a.get("presence") or {}).get(c)
            sb = (b.get("presence") or {}).get(c)
            if sa is None or sb is None:
                notag += 1
                continue
            va = {k: a.get(k) for k in VALUE_OF.get(c, ())}
            vb = {k: b.get(k) for k in VALUE_OF.get(c, ())}
            note = None
            if sa == "missing" or sb == "missing":
                ok = False
                note = "任一侧 missing：标注失败口径不同，不并入一致"
            elif sa != sb:
                ok = False
                note = "状态不同: A=%s / B=%s" % (sa, sb)
            elif sa == "present":
                ok = all(nfkc_key(va[k]) == nfkc_key(vb[k]) for k in va)
                if not ok:
                    diff = [k for k in va if nfkc_key(va[k]) != nfkc_key(vb[k])]
                    note = "present 但值不同: %s" % ", ".join(diff)
            else:
                ok = True
            if ok:
                agree += 1
            else:
                dis += 1
                adj.append({"doc": doc, "field": c,
                            "annotator_a": {"zone": zone, "presence": sa, "value": va},
                            "annotator_b": {"zone": zone, "presence": sb, "value": vb},
                            "verdict": None, "arbiter_note": note})
                per_class[c] += 1
    total = agree + dis
    agr = (agree / float(total)) if total else None
    out = {"seed": SEED, "n_docs": len(rows), "total": total,
           "agree": agree, "disagree": dis, "untagged": notag,
           "agreement": round(agr, 4) if agr is not None else None,
           "threshold": 0.90,
           "pass": bool(agr is not None and agr >= 0.90),
           "rule": "present 值逐字相等 / 双 absent 算一致 / 任一侧 missing 不算一致",
           "disagree_by_class": dict(per_class)}
    if write:
        with io.open(RESULT, "w", encoding="utf-8", newline="\n") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
        with io.open(ADJ, "w", encoding="utf-8", newline="\n") as f:
            for x in adj:
                f.write(json.dumps(x, ensure_ascii=False) + "\n")
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0 if out["pass"] else 1


def judge(doc, zone, field, verdict, reason):
    rec = {"doc": doc, "zone": zone, "field": field,
           "verdict": verdict, "arbiter_note": reason}
    with io.open(ADJ, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print("裁决已记: %s/%s %s -> %s" % (zone, doc, field, verdict))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--pick", action="store_true")
    ap.add_argument("--compare", action="store_true")
    ap.add_argument("--judge", metavar="DOC")
    ap.add_argument("--zone", default="A")
    ap.add_argument("--field")
    ap.add_argument("--verdict")
    ap.add_argument("--reason")
    a = ap.parse_args(argv)
    if a.pick:
        return pick()
    if a.compare:
        return compare()
    if a.judge:
        return judge(a.judge, a.zone, a.field, a.verdict, a.reason)
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
