# -*- coding: utf-8 -*-
"""二轮模拟：基金/数据集的值应该取"原文的哪一段"。

对每篇 TP，用现有记录的 (uid, slice) 定位命中块，尝试几种取值规则，看值级严格相等率：
  base   现状（raw = 词典命中片段）
  span   同一串命中片段的并集（"JSPS"+"科研費" -> "JSPS 科研費"）
  phrase span 再按词边界扩到资助短语（含课题号列表）
  sent   命中所在整句（按 。．.!? 切）
  union  同一段里所有命中片的并集（跨记录合并成一条）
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
OUT = os.path.join(ROOT, "coordination", "tasks", "T-20261202-JP-ENT-VALUE", "sim2.json")

_SENT = re.compile(u"[^。．\\.!?！？]*[。．\\.!?！？]?")


def els_gold(gv):
    return [str(x) for x in (gv or []) if str(x).strip()]


def load_blocks(doc, zone):
    base = os.path.join("out" if zone == "A" else os.path.join("zones", "zone_b", "out"), doc)
    blocks = E.load_body_blocks(doc, "out" if zone == "A" else os.path.join("zones", "zone_b", "out"),
                                include_ref=True, types=None)
    return {b["uid"]: b for b in blocks}


def sentence_at(text, pos):
    """返回覆盖 pos 的句子（含句末标点）。"""
    start = 0
    for m in re.finditer(u"[。．\\.!?！？]|\\n", text):
        if m.end() <= pos:
            start = m.end()
        else:
            return text[start:m.end()].strip(), start
    return text[start:].strip(), start


def span_union(text, needles):
    """所有 needle 在 text 中的最左起、最右止的连续片段。"""
    lo, hi = None, None
    for n in needles:
        for m in re.finditer(re.escape(n), text):
            lo = m.start() if lo is None else min(lo, m.start())
            hi = m.end() if hi is None else max(hi, m.end())
    if lo is None:
        return None
    return text[lo:hi]


def trim(s):
    return re.sub(u"^[\\s、,:：;；\\-–—・「『（(]+|[\\s、,:：;；\\-–—・」』）)]+$", "", s or "")


def main():
    gold = json.load(io.open(GOLD, encoding="utf-8"))
    res = {}
    for cls, f in (("基金", "funding"), ("数据集", "datasets")):
        rows = []
        for d in gold["docs"]:
            if (d.get("presence") or {}).get(cls) != "present":
                continue
            zone, doc = d["zone"], d["doc"]
            mp = os.path.join("out" if zone == "A" else os.path.join("zones", "zone_b", "out"),
                              doc, "metadata.json")
            if not os.path.isfile(mp):
                continue
            m = json.load(io.open(mp, encoding="utf-8"))
            recs = [r for r in (m.get(f) or []) if isinstance(r, dict)]
            if not recs:
                continue
            gv = d.get(f + "_normalized")
            if gv is None:
                gv = d.get(f)
            gvals = els_gold(gv)
            if not gvals:
                continue
            blocks = load_blocks(doc, zone)
            # 逐块收集命中
            by_uid = {}
            for r in recs:
                for loc in r.get("locations") or []:
                    for seg in loc.get("segments") or []:
                        uid = seg.get("uid")
                        sl = (seg.get("slice") or "").strip()
                        if uid and sl:
                            by_uid.setdefault(uid, []).append(sl)
            variants = {"base": [r.get("raw") or r.get("name_model") for r in recs]}
            v_span, v_sent, v_union = [], [], []
            for uid, needles in by_uid.items():
                t = (blocks.get(uid) or {}).get("text") or ""
                if not t:
                    continue
                u = span_union(t, needles)
                if not u:
                    continue
                v_span.append(trim(u))
                pos = t.find(u)
                s, _ = sentence_at(t, pos) if pos >= 0 else ("", 0)
                v_sent.append(trim(s))
                v_union.append(trim(u))
            variants["span"] = v_span
            variants["sent"] = v_sent
            # 每篇只留一组、按命中块去重
            variants["union"] = list(dict.fromkeys(v_union))
            # 数据集不做整句（资料名没有句界）
            if cls == "数据集":
                variants["sent"] = v_span
            row = {"doc": doc, "zone": zone, "gold": gvals,
                   "pred": variants["base"], "n_gold": len(gvals), "var": {}}
            for k, vs in variants.items():
                vs = [x for x in vs if x]
                row["var"][k] = sorted(fold(x) for x in vs) == sorted(fold(x) for x in gvals)
            rows.append(row)
        res[cls] = rows
        n = len(rows)
        print("== %s 篇 %d" % (cls, n))
        for k in ("base", "span", "union", "sent"):
            c = sum(1 for r in rows if r["var"].get(k))
            print("   %-6s 值级对 %2d (%.1f%%)" % (k, c, 100.0 * c / n))
    json.dump(res, io.open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("wrote", OUT)


if __name__ == "__main__":
    main()
