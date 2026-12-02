# -*- coding: utf-8 -*-
"""T-20261202-JP-ENT-VALUE 上限分析：为什么基金/数据集到不了 40%。

三组数：
  A. gold 值本身的形态分布（整句 / 带限定语的整条 / 裸实体名）
  B. 「pred 被 gold 包含」的文档占比 —— 说明实体识别没错，差距只在记多长
  C. 同一篇 gold 内混用两种粒度的情况（证明单一输出粒度不可能同时对上）
"""
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)

from coordination.eval.eval_16class import fold  # noqa: E402

SENT = re.compile(u"助成|支援|補助|交付|受けた|受けて|うけた|supported|funded|grant", re.I)
PAREN = re.compile(u"[（(][^（()）]{2,}")


def load_pred(zone, doc):
    rel = "out" if zone == "A" else os.path.join("zones", "zone_b", "out")
    fp = os.path.join(ROOT, rel, doc, "metadata.json")
    if not os.path.isfile(fp):
        return None
    return json.load(io.open(fp, encoding="utf-8"))


def vals(m, f):
    out = []
    for r in (m.get(f) or []):
        if isinstance(r, dict):
            out.append(str(r.get("raw") or r.get("name_model") or ""))
        else:
            out.append(str(r))
    return [x for x in out if x.strip()]


def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"),
                             encoding="utf-8"))
    rep = {}
    for cls, f in (("基金", "funding"), ("软件", "software"), ("数据集", "datasets")):
        kind = {"整句": 0, "带限定语": 0, "裸名": 0}
        mixed = 0
        n_items = 0
        contain_docs = contain_ok = 0
        for d in gold.get("docs") or []:
            if (d.get("presence") or {}).get(cls) != "present":
                continue
            m = load_pred(d.get("zone"), d.get("doc"))
            if not m:
                continue
            pv = vals(m, f)
            if not pv:
                continue
            gs = [str(x) for x in (d.get(f + "_normalized") or d.get(f) or []) if str(x).strip()]
            kinds = set()
            for g in gs:
                n_items += 1
                if SENT.search(g) and len(fold(g)) >= 25:
                    kind["整句"] += 1
                    kinds.add("整句")
                elif PAREN.search(g) or len(fold(g)) >= 30:
                    kind["带限定语"] += 1
                    kinds.add("带限定语")
                else:
                    kind["裸名"] += 1
                    kinds.add("裸名")
            if len(kinds) > 1:
                mixed += 1
            contain_docs += 1
            if all(any(fold(p) and fold(p) in fold(g) for g in gs) for p in pv):
                contain_ok += 1
        rep[cls] = {"items": n_items, "forms": kind, "mixed_docs": mixed,
                    "contain_docs": contain_docs, "contain_ok": contain_ok,
                    "contain_rate": round(contain_ok / float(contain_docs), 4) if contain_docs else None}
        print("%s: gold %d 条 %s; 一篇内混用粒度 %d/%d 篇; pred 被 gold 包含 %d/%d=%.1f%%" % (
            cls, n_items, json.dumps(kind, ensure_ascii=False), mixed, contain_docs,
            contain_ok, contain_docs, 100.0 * contain_ok / max(1, contain_docs)))
    with io.open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "ceiling.json"),
                 "w", encoding="utf-8") as fh:
        json.dump(rep, fh, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
