# -*- coding: utf-8 -*-
"""扩标注集抽样（T-20261211-GOLD-EXPAND）。

目的：全库 4,553 篇的「直取率」目前是**外推估计**（gold 只有 217 篇，且不是随机抽样）。
本脚本按文档类型分层、固定种子随机抽样，产出可直接交给标注流程的篇目清单。

分层：article / multi_abstract / 其他（cover/toc/program/announcement/magazine）
分配：按层规模比例分配，每层至少 3 篇；已标注（eval16_gold*.json）的不重复抽。

用法:
  python sample.py --n 300 --seed 20261211
产物:
  coordination/tasks/T-20261211-GOLD-EXPAND/sample_<n>.txt   （zone,doc 每行）
  coordination/tasks/T-20261211-GOLD-EXPAND/sample_<n>.json   （抽样设计 + 分层统计）
"""
import argparse
import io
import json
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
import direct_accuracy as da  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


def archived():
    try:
        idx = json.load(io.open(os.path.join(ROOT, "archive", "index.json"), encoding="utf-8"))
        items = idx.get("items") if isinstance(idx, dict) else idx
        if isinstance(items, dict):
            items = list(items.values())
        return set(x["doc"] for x in (items or []) if isinstance(x, dict) and x.get("doc"))
    except Exception:
        return set()


def labelled():
    out = set()
    for name in ("eval16_gold.json", "eval16_gold_cite_v2.json"):
        fp = os.path.join(ROOT, "coordination", "eval", name)
        if not os.path.isfile(fp):
            continue
        try:
            g = json.load(io.open(fp, encoding="utf-8"))
        except Exception:
            continue
        for d in g.get("docs") or []:
            if d.get("doc"):
                out.add(d["doc"])
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=300)
    ap.add_argument("--seed", type=int, default=20261211)
    ap.add_argument("--min-per-stratum", type=int, default=3)
    a = ap.parse_args()
    arch, lab = archived(), labelled()
    strata = {}
    for z, root in da.ROOTS.items():
        if not os.path.isdir(root):
            continue
        for d in sorted(os.listdir(root)):
            fp = os.path.join(root, d, "metadata.json")
            if not os.path.isfile(fp) or d in arch:
                continue
            try:
                m = json.load(io.open(fp, encoding="utf-8"))
            except Exception:
                continue
            t = m.get("document_type") or "article"
            key = t if t in ("article", "multi_abstract") else "other"
            strata.setdefault(key, []).append((z, d, d in lab))
    pop = sum(len(v) for v in strata.values())
    # 固定种子
    rng = random.Random(a.seed)
    alloc, picked = {}, []
    fresh = {k: [x for x in v if not x[2]] for k, v in strata.items()}
    for k, v in fresh.items():
        share = len(v) / float(pop)
        alloc[k] = max(a.min_per_stratum, int(round(a.n * share)))
    # 归一化到 n
    tot = sum(alloc.values())
    while tot > a.n:
        k = max(alloc, key=lambda x: alloc[x])
        alloc[k] -= 1
        tot -= 1
    while tot < a.n:
        k = max(fresh, key=lambda x: len(fresh[x]) - alloc.get(x, 0))
        alloc[k] += 1
        tot += 1
    for k, v in fresh.items():
        take = min(alloc[k], len(v))
        part = rng.sample(v, take)
        picked.extend(part)
        alloc[k] = take
    picked.sort(key=lambda x: x[1])
    txt = os.path.join(HERE, "sample_%d.txt" % a.n)
    js = os.path.join(HERE, "sample_%d.json" % a.n)
    with io.open(txt, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join("%s,%s" % (z, d) for z, d, _ in picked) + "\n")
    design = {"n_requested": a.n, "n_taken": len(picked), "seed": a.seed,
              "population": pop, "population_by_stratum": {k: len(v) for k, v in strata.items()},
              "alloc_by_stratum": alloc,
              "labelled_in_population": sum(1 for v in strata.values() for x in v if x[2]),
              "note": "已标注篇不重复抽；article/multi_abstract/other 分层比例分配，每层至少 3 篇"}
    with io.open(js, "w", encoding="utf-8", newline="\n") as f:
        json.dump(design, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")
    print("总体 %d 篇；本次抽 %d 篇（种子 %d）" % (pop, len(picked), a.seed))
    for k in ("article", "multi_abstract", "other"):
        print("  %-14s 总体 %5d → 抽 %3d" % (k, len(strata.get(k, [])), alloc.get(k, 0)))
    print("written:", txt)


if __name__ == "__main__":
    main()
