# -*- coding: utf-8 -*-
"""作者分桶二次归因：把 extra_missing 拆成「全命中+多出」「漏人」「两者皆有」，
并统计多出条目/漏掉条目的形态频次。"""
import io, json, os, re, sys, collections
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
from eval_16class import fold

rows = json.load(io.open(os.path.join(ROOT, "coordination", "tasks",
                                      "T-20261202-JP-AUTHOR-VALUE", "bucket.json"), encoding="utf-8"))
cat = collections.Counter()
extras = collections.Counter()
miss = collections.Counter()
detail = []
for r in rows:
    if r["ok"]:
        continue
    g = [fold(x) for x in r["gold"] if fold(x)]
    p = [fold(x) for x in r["pred"] if fold(x)]
    gs, ps = set(g), set(p)
    hit = len(gs & ps)
    ex = [x for x in p if x not in gs]
    mi = [x for x in g if x not in ps]
    if hit == len(g) and ex:
        k = "junk_only"
    elif hit < len(g) and not ex:
        k = "missing_only"
    else:
        k = "both"
    cat[(r["bucket"], k)] += 1
    for x in ex:
        extras[x] += 1
    for x in mi:
        miss[x] += 1
    detail.append((r["doc"], r["bucket"], k, len(g), len(p), hit, ex[:4], mi[:4]))

for key, v in sorted(cat.items(), key=lambda kv: -kv[1]):
    print("%-15s %-13s %4d" % (key[0], key[1], v))
print("\n-- 多出条目 Top30 --")
for x, c in extras.most_common(30):
    print("  %3d  %s" % (c, x))
print("\n-- 漏掉条目 Top30 --")
for x, c in miss.most_common(30):
    print("  %3d  %s" % (c, x))
print("\n-- junk_only 样本 --")
for d in detail:
    if d[2] == "junk_only":
        print("  %-36s ex=%s" % (d[0], d[6]))
