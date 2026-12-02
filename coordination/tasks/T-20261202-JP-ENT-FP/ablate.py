# -*- coding: utf-8 -*-
"""ENT-FP 归因: 逐条 reason 的 TP/FP 净影响（文档级）。

对每个 reason 单独施加（只丢这一条），看 P/R 变化，用来决定留哪几条守卫。
"""
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sim_guards as S  # noqa: E402

rows = []          # 全量记录（未剪枝）
dropped = []       # (reason, record)
uidmaps = {}


def collect():
    gold = S._L(S.GOLD)
    for d in gold["docs"]:
        pres = d.get("presence") or {}
        doc, z = d["doc"], d["zone"]
        if not any(pres.get(c) for c, _, _ in S.CLASSES):
            continue
        root = S.zone_root(z)
        if not os.path.isdir(os.path.join(root, doc, "unified")):
            continue
        blocks = S.E.load_body_blocks(doc, root, types=S.E.CONTENT_TYPES | {"Caption"})
        fblocks = S.E.load_body_blocks(doc, root, include_ref=True)
        ds_blocks = S.E.load_body_blocks(doc, root, types=S.E.CONTENT_TYPES | {"Caption", "Table"})
        funding = S.E._dedup(S.E._extract_funding(fblocks))
        software = S.E._dedup(S.E._extract_software(blocks))
        datasets = S.E._dedup(S.E._extract_datasets(ds_blocks))
        product_fp, _ = S.E.entity_product_paths(doc, root, None)
        llm = []
        if os.path.isfile(product_fp):
            try:
                llm = [r for r in (S._L(product_fp).get("records") or [])
                       if "llm" in (r.get("sources") or [r.get("source") or ""])]
            except Exception:
                llm = []
        recs = S.E._merge_records(S.E._rule_records((funding, software, datasets)), llm)
        meta = S._L(os.path.join(root, doc, "metadata.json"))
        uidmap = {}
        for b in list(fblocks) + list(ds_blocks) + list(blocks):
            uidmap.setdefault(b["uid"], (b["text"], b["page"], bool(b.get("in_ref"))))
        for i, r in enumerate(recs):
            rows.append({"doc": doc, "cls": {"funding": "基金", "software": "软件",
                                             "dataset": "数据集"}[r["kind"]],
                         "gold": pres.get({"funding": "基金", "software": "软件",
                                           "dataset": "数据集"}[r["kind"]]),
                         "rid": (doc, i)})
        got = []
        S.E._prune_false_positives(recs, uidmap, S.E._ref_uid_set(meta), got)
        for why, rec in got:
            idx = recs.index(rec)
            dropped.append({"doc": doc, "cls": {"funding": "基金", "software": "软件",
                                                "dataset": "数据集"}[rec["kind"]],
                            "reason": why, "name": rec.get("name_model"),
                            "rid": (doc, idx)})
    json.dump({"rows": rows, "dropped": dropped}, io.open(os.path.join(HERE, "_abl.json"), "w",
                                                         encoding="utf-8"), ensure_ascii=False)


def score(drop_rids):
    """drop_rids: set of rid -> 计算 doc 级 P/R。"""
    alive = {}
    for r in rows:
        if r["rid"] in drop_rids:
            continue
        alive[(r["doc"], r["cls"])] = True
    out = {}
    for cls in ("基金", "软件", "数据集"):
        tp = fp = fn = 0
        for (doc, c), g in S.GOLD_PRES.items():
            if c != cls:
                continue
            a = (doc, c) in alive
            if g == "present":
                tp, fn = (tp + 1, fn) if a else (tp, fn + 1)
            elif g == "absent_in_source":
                fp += 1 if a else 0
        p = 100.0 * tp / (tp + fp) if tp + fp else 0
        r = 100.0 * tp / (tp + fn) if tp + fn else 0
        out[cls] = (round(p, 1), round(r, 1), tp, fp, fn)
    return out


if __name__ == "__main__":
    S._load_gold_pres()
    collect()
    print("records", len(rows), "dropped", len(dropped))
    base = score(set())
    print("no-prune  ", "  ".join("%s P%.1f R%.1f (%d/%d/%d)" % (c, *base[c]) for c in base))
    reasons = sorted({d["reason"] for d in dropped})
    for reason in reasons:
        sub = {d["rid"] for d in dropped if d["reason"] == reason}
        s = score(sub)
        # 该 reason 丢掉的 present 篇里，有多少是「唯一记录」
        lost_docs = set()
        for d in dropped:
            if d["reason"] != reason:
                continue
            if S.GOLD_PRES.get((d["doc"], d["cls"])) != "present":
                continue
            lost_docs.add((d["doc"], d["cls"]))
        print("%-26s n=%-3d %s" % (reason, len(sub),
                                   "  ".join("%s P%.1f R%.1f (%d/%d/%d)" % (c, *s[c]) for c in s)))
    allr = {d["rid"] for d in dropped}
    s = score(allr)
    print("all       ", "  ".join("%s P%.1f R%.1f (%d/%d/%d)" % (c, *s[c]) for c in s))

    # 组合搜索: 基金 TP>=65(R>=87.8) 前提下最大 P；软件/数据集同理
    import itertools
    print("\n=== 组合搜索 ===")
    for cls, min_tp in (("基金", 65), ("软件", 77), ("数据集", 51)):
        rs = [r for r in reasons]
        best = []
        for k in range(1, len(rs) + 1):
            for combo in itertools.combinations(rs, k):
                sub = {d["rid"] for d in dropped if d["reason"] in combo
                       and d["cls"] == cls}
                sc = score(sub)[cls]
                if sc[2] >= min_tp:
                    best.append((sc[0], sc[1], sc[2], sc[3], combo))
        best.sort(key=lambda x: (-x[0], -x[1]))
        for b in best[:3]:
            print(cls, "P%.1f R%.1f (%d/%d)" % b[:4], b[4])
