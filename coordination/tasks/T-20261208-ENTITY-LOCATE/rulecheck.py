# -*- coding: utf-8 -*-
"""T-20261208-ENTITY-LOCATE / rulecheck.py

关键诊断：**规则本身能不能抽到 gold**，以及 pred 里的每条值是谁给的（rule / llm）。

复刻 entity.entity_doc 的三套块集合与抽取器（只读，不写产物）：
  funding  → load_body_blocks(include_ref=True)        + _extract_funding
  software → load_body_blocks(types=CONTENT|Caption)   + _extract_software
  datasets → load_body_blocks(types=CONTENT|Caption|Table) + _extract_datasets

输出 rulecheck.csv：
  i, cls, doc, zone, gold_hit_by_rule(0/1), rule_names, meta_names, pred_srcs
"""
import csv
import io
import json
import os
import re
import sys
import collections

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, ROOT)

from metapy import entity as E  # noqa: E402

INPUT = os.path.join(ROOT, "coordination", "eval", "tasks_inputs", "entity_rule_targets.csv")
OUT = os.path.join(HERE, "rulecheck.csv")
KIND = {"数据集": "datasets", "基金": "funding", "软件": "software"}


def fold(s):
    return "".join(ch.lower() for ch in (s or "") if ch.isalnum())


def split_items(s):
    return [x.strip() for x in (s or "").split("|") if x.strip()]


def covers(a, b):
    """a 与 b 任一方向包含即算同一个名字。"""
    fa, fb = fold(a), fold(b)
    if not fa or not fb:
        return False
    return fa in fb or fb in fa


def load_meta_entities(doc, zone, key):
    base = os.path.join(ROOT, "out") if zone == "A" else os.path.join(ROOT, "zones", "zone_b", "out")
    fp = os.path.join(base, doc, "metadata.json")
    if not os.path.isfile(fp):
        return []
    m = json.load(io.open(fp, encoding="utf-8"))
    return [(r.get("name_model") or r.get("name") or "", r.get("source") or "?",
             "+".join(r.get("sources") or [])) for r in (m.get(key) or [])]


def rules_for(doc, zone, key, cache):
    base = os.path.join(ROOT, "out") if zone == "A" else os.path.join(ROOT, "zones", "zone_b", "out")
    ck = (doc, zone)
    if ck not in cache:
        try:
            fb = E.load_body_blocks(doc, base, include_ref=True)
            bs = E.load_body_blocks(doc, base, types=E.CONTENT_TYPES | {"Caption"})
            ds = E.load_body_blocks(doc, base, types=E.CONTENT_TYPES | {"Caption", "Table"})
            cache[ck] = (E._dedup(E._extract_funding(fb)),
                         E._dedup(E._extract_software(bs)),
                         E._dedup(E._extract_datasets(ds)))
        except Exception as e:                                    # noqa: BLE001
            cache[ck] = ("ERR:%r" % e, [], [])
    got = cache[ck]
    if isinstance(got[0], str):
        return got[0], []
    return "", {"funding": [x["name"] for x in got[0]],
                "software": [x["name"] for x in got[1]],
                "datasets": [x["name"] for x in got[2]]}[key]


def main():
    rows = list(csv.DictReader(io.open(INPUT, encoding="utf-8-sig")))
    cache = {}
    out = []
    for i, r in enumerate(rows, 1):
        cls, doc, zone = r["cls"], r["doc"].strip(), r["zone"].strip()
        key = KIND[cls]
        err, rn = rules_for(doc, zone, key, cache)
        gold = split_items(r["gold"])
        hit = sum(1 for g in gold if any(covers(g, n) for n in rn))
        meta = load_meta_entities(doc, zone, key)
        srcs = collections.Counter(s for _, s, _ in meta)
        same = sum(1 for g in gold if any(covers(g, n) for n, _, _ in meta))
        rec = {"i": i, "cls": cls, "doc": doc, "zone": zone,
               "gold_n": len(gold), "rule_hit": hit, "meta_hit": same,
               "rule_names": " | ".join(rn)[:400],
               "meta_names": " | ".join("%s" % n for n, _, _ in meta)[:400],
               "pred_srcs": ",".join("%s=%d" % (k, v) for k, v in sorted(srcs.items())),
               "err": err}

        out.append(rec)
    cols = ["i", "cls", "doc", "zone", "gold_n", "rule_hit", "meta_hit",
            "pred_srcs", "rule_names", "meta_names", "err"]
    with io.open(OUT, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        w.writerows(out)
    print("wrote", OUT, len(out))
    for r in out:
        print("[%02d] %-44s %-4s gold=%d 规则命中=%d 产物命中=%d  src=%s"
              % (r["i"], r["doc"][:44], r["cls"], r["gold_n"], r["rule_hit"],
                 r["meta_hit"], r["pred_srcs"] or "-"))


if __name__ == "__main__":
    main()
