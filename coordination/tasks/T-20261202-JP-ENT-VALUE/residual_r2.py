# -*- coding: utf-8 -*-
"""二轮收口：把残留失败按"为什么还不过"归类，供 handoff 用。

分类（优先级从上到下）：
  gold_整句   gold 值以引导语开头或带谓语（本研究は…の助成を受けた。）——短语规则结构上匹配不了
  gold_不可见 gold 值在正文里找不到（gold 做了归一/加了注解）
  cnt_多产    gold 元素全在 pred 里，但 pred 多出元素
  cnt_漏      pred 是 gold 的子集，缺元素
  cast_边界   值两端差 ≤6 字（起止点取舍不同）
  cast_措辞   其余（措辞/顺序/截断不同）
"""
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)

from coordination.eval.eval_16class import fold  # noqa: E402
from metapy import entity as E  # noqa: E402

GOLD = os.path.join(ROOT, "coordination", "eval", "eval16_gold.json")
OUT = os.path.join(ROOT, "coordination", "tasks", "T-20261202-JP-ENT-VALUE", "resid_r2.json")

LEAD = re.compile(u"^(?:なお|また|さらに|ただし)?[、,]?\\s*(?:本研究|本稿|本論文|本調査|本報|"
                  u"本プロジェクト|本研究課題|この研究|今回の研究|この成果|This|The present)", re.I)
VERB = re.compile(u"の助成を受け|の助成をうけ|の交付を受け|による研究成果|実施により|"
                  u"により実施|was supported|were supported|was funded|is supported", re.I)


def els(recs):
    return [str(r.get("raw") or r.get("name_model") or "") for r in recs if isinstance(r, dict)]


def main():
    gold = json.load(io.open(GOLD, encoding="utf-8"))
    summary = {}
    for cls, f in (("基金", "funding"), ("数据集", "datasets")):
        rows = []
        for d in gold["docs"]:
            if (d.get("presence") or {}).get(cls) != "present":
                continue
            base = "out" if d["zone"] == "A" else os.path.join("zones", "zone_b", "out")
            mp = os.path.join(base, d["doc"], "metadata.json")
            if not os.path.isfile(mp):
                continue
            m = json.load(io.open(mp, encoding="utf-8"))
            recs = [r for r in (m.get(f) or []) if isinstance(r, dict)]
            if not recs:
                continue
            gvals = [str(x) for x in (d.get(f + "_normalized") or d.get(f) or []) if str(x).strip()]
            if not gvals:
                continue
            pred = els(recs)
            ok = sorted(fold(x) for x in pred) == sorted(fold(x) for x in gvals)
            if ok:
                continue
            t = fold("\n".join(b["text"] for b in E.load_body_blocks(d["doc"], base,
                                                                    include_ref=True, types=None)))
            gs = {fold(x) for x in gvals}
            ps = {fold(x) for x in pred}
            if any(LEAD.match(x) or VERB.search(x) for x in gvals):
                why = "gold_整句"
            elif any(fold(x) not in t for x in gvals):
                why = "gold_不可见"
            elif gs <= ps:
                why = "cnt_多产"
            elif ps < gs:
                why = "cnt_漏"
            else:
                miss = [x for x in gvals if fold(x) not in ps]
                near = miss and any(abs(len(fold(miss[0])) - len(fold(p))) <= 6 for p in pred)
                why = "cast_边界" if near else "cast_措辞"
            rows.append({"doc": d["doc"], "zone": d["zone"], "why": why,
                         "gold": gvals, "pred": pred})
        from collections import Counter
        c = Counter(r["why"] for r in rows)
        summary[cls] = {"failed": len(rows), "buckets": dict(c)}
        print("== %s 残留失败 %d" % (cls, len(rows)))
        for k, v in c.most_common():
            print("   %-12s %d" % (k, v))
        for r in rows[:0]:
            pass
        summary[cls]["rows"] = rows
    json.dump(summary, io.open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("wrote", OUT)


if __name__ == "__main__":
    main()
