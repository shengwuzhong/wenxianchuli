# -*- coding: utf-8 -*-
"""T-20261201-JP-EVAL-GOLD 分层抽样: 703 篇, 种子 20261201 写死。

分层设计(工单 §1 三个维度全用上):

  ① document_type      (7 类, 来自 metadata.document_type —— 文档类型分类, 不是实体预测)
  ② journal_family     (journal 折叠名 top30 + other + (空))
  ③ 目标类存在性        (关键词/基金/软件/数据集)

维度③ 不是按比例分, 而是**硬配额**: datasets 与 software 在 1990 篇里只有
231 / 172 篇命中(q=0.1161 / 0.0864), 纯比例分 703 个名额只能拿到 82 / 61 篇,
标完去假阳性后大概率跌破 60。所以这两类先各锁 70 篇名额(留 10 篇余量抵假阳性),
剩下 563 个名额再按 ①② 比例分。这两类占总名额 140/703 = 19.9%, 过采样倍数
约 1.7×, 评估时按层权重还原即可 (见 sample_manifest.json 的 weight 字段)。

配额取 70 而不是 60: 分层器是字面规则 + 日文宽词表("データベース"之类),
假阳性率估 10~15%, 70 × 0.85 ≈ 60。真标完若不足 60 再按 §1 的"补抽"流程加。

用法:
  python sample_eval16.py            # 出 sample.csv + sample_manifest.json
  python sample_eval16.py --verify   # 同种子重跑, 比对 sha256(验收第 1 条)
"""
from __future__ import print_function

import argparse
import collections
import hashlib
import io
import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
SCAN = os.path.join(HERE, "presence_scan.json")
CSV = os.path.join(HERE, "sample.csv")
MANIFEST = os.path.join(HERE, "sample_manifest.json")

SEED = 20261201
N_TARGET = 703
TOP_JF = 30
RARE_QUOTA = collections.OrderedDict([("数据集", 70), ("软件", 70)])

CLASSES = ("标题", "作者", "机构", "期刊", "出版年", "卷", "期", "页码",
           "关键词", "摘要", "正文", "引文句", "参考文献", "基金", "软件", "数据集")


def load_json(p):
    with io.open(p, encoding="utf-8-sig") as f:
        return json.load(f)


def build_pool():
    """池 = presence_scan 的 1990 篇 + metadata 的 document_type / journal。"""
    scan = load_json(SCAN)
    by_key = {}
    for r in scan["docs"]:
        by_key[(r["zone"], r["doc"])] = r

    rows = []
    for zone, rel in (("A", "out"), ("B", os.path.join("zones", "zone_b", "out"))):
        base = os.path.join(WT, rel)
        if not os.path.isdir(base):
            continue
        for doc in sorted(os.listdir(base)):
            p = os.path.join(base, doc)
            if not os.path.isfile(os.path.join(p, "metadata.json")):
                continue
            s = by_key.get((zone, doc))
            if s is None:
                continue
            m = load_json(os.path.join(p, "metadata.json"))
            jn = m.get("journal")
            if isinstance(jn, dict):
                jn = jn.get("value") or ""
            rows.append({
                "doc": doc, "zone": zone,
                "document_type": m.get("document_type") or "(无)",
                "journal": (jn or "").strip(),
                "pages": s["pages"], "chars": s["chars"],
                "hit": s["hit"],
            })
    return rows


def journal_family(rows):
    """journal 折叠名 top30, 其余 other, 空值单列 (空)。"""
    cnt = collections.Counter(r["journal"] for r in rows)
    non_empty = [(j, c) for j, c in cnt.most_common() if j]
    top = [j for j, _ in non_empty[:TOP_JF]]
    topset = set(top)
    for r in rows:
        j = r["journal"]
        r["journal_family"] = "(空)" if not j else (j if j in topset else "other")
    return top


def largest_remainder(total, weights):
    """按权重把 total 个名额分到各层(最大余数法), 保证和恰为 total。"""
    s = float(sum(weights.values()))
    if s <= 0:
        return {}
    raw = {k: total * v / s for k, v in weights.items()}
    base = {k: int(v) for k, v in raw.items()}
    left = total - sum(base.values())
    order = sorted(raw, key=lambda k: (-(raw[k] - base[k]), k))
    for k in order[:left]:
        base[k] += 1
    return base


def sample(rows, seed=SEED):
    rng = random.Random(seed)
    strata = collections.defaultdict(list)
    for r in rows:
        strata[(r["document_type"], r["journal_family"])].append(r)

    chosen = {}
    picked = set()

    # ① 稀有类硬配额: 层内按比例分配该类的 70 个名额
    for cls, quota in RARE_QUOTA.items():
        cand = [r for r in rows if r["hit"].get(cls)]
        cand.sort(key=lambda r: (r["zone"], r["doc"]))
        groups = collections.defaultdict(list)
        for r in cand:
            groups[(r["document_type"], r["journal_family"])].append(r)
        alloc = largest_remainder(quota, {k: len(v) for k, v in groups.items()})
        for key, k in alloc.items():
            if k <= 0:
                continue
            g = sorted(groups[key], key=lambda r: (r["zone"], r["doc"]))
            rng.shuffle(g)
            for r in g[:k]:
                key2 = (r["zone"], r["doc"])
                if key2 in picked:
                    continue
                picked.add(key2)
                chosen[key2] = {"row": r, "reason": "稀有类配额:%s" % cls,
                                "stage": 1 if cls == "数据集" else 2}

    # ② 剩余名额按 document_type × journal_family 比例分
    left = N_TARGET - len(chosen)
    if left < 0:
        raise SystemExit("稀有配额已超额: %d > %d" % (len(chosen), N_TARGET))
    remain = collections.OrderedDict()
    for key, g in sorted(strata.items()):
        n = sum(1 for r in g if (r["zone"], r["doc"]) not in picked)
        if n:
            remain[key] = n
    alloc = largest_remainder(left, remain)
    for key in sorted(alloc):
        k = alloc[key]
        if k <= 0:
            continue
        g = sorted(strata[key], key=lambda r: (r["zone"], r["doc"]))
        g = [r for r in g if (r["zone"], r["doc"]) not in picked]
        rng.shuffle(g)
        for r in g[:k]:
            picked.add((r["zone"], r["doc"]))
            chosen[(r["zone"], r["doc"])] = {
                "row": r, "reason": "比例分层:%s×%s" % (key[0], key[1]), "stage": 0}

    # ③ 台账: 每层的池篇数与抽中数 -> 权重(池/抽)
    pool_n = collections.Counter((r["document_type"], r["journal_family"]) for r in rows)
    got_n = collections.Counter()
    for key, v in chosen.items():
        r = v["row"]
        got_n[(r["document_type"], r["journal_family"])] += 1
    for key, v in chosen.items():
        r = v["row"]
        k = (r["document_type"], r["journal_family"])
        v["weight"] = round(pool_n[k] / float(got_n[k]), 4)

    out = sorted(chosen.values(), key=lambda v: (v["row"]["zone"], v["row"]["doc"]))
    return out, pool_n, got_n, strata


def hit_counts(picks):
    c = collections.Counter()
    for v in picks:
        for k, ok in v["row"]["hit"].items():
            if ok:
                c[k] += 1
    return c


def write_csv(picks, path=CSV):
    import csv
    with io.open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["doc", "zone", "document_type", "journal_family",
                    "分层原因", "是否已标注"])
        for v in picks:
            r = v["row"]
            w.writerow([r["doc"], r["zone"], r["document_type"], r["journal_family"],
                        v["reason"], "否"])


def sha256_of(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 16), b""):
            h.update(b)
    return h.hexdigest()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--verify", action="store_true")
    a = ap.parse_args(argv)

    rows = build_pool()
    top = journal_family(rows)
    picks, pool_n, got_n, strata = sample(rows)
    cnt = hit_counts(picks)

    if a.verify:
        if not os.path.isfile(CSV):
            raise SystemExit("sample.csv 不存在, 先跑一次")
        # 同种子重跑到临时文件再比
        tmp = CSV + ".verify"
        write_csv(picks, tmp)
        same = sha256_of(tmp) == sha256_of(CSV)
        os.unlink(tmp)
        print("同种子重跑 sha256 %s" % ("一致 ✓" if same else "不一致 ✗"))
        return 0 if same else 1

    write_csv(picks)

    short = {k: cnt.get(k, 0) for k in CLASSES if cnt.get(k, 0) < 60}
    manifest = {
        "task": "T-20261201-JP-EVAL-GOLD",
        "seed": SEED,
        "n_target": N_TARGET,
        "n_sampled": len(picks),
        "pool_size": len(rows),
        "journal_family_top%d" % TOP_JF: top,
        "rare_quota": RARE_QUOTA,
        "strata": [{"document_type": k[0], "journal_family": k[1],
                    "pool": pool_n[k], "sampled": got_n[k],
                    "weight": round(pool_n[k] / float(got_n[k]), 4) if got_n[k] else None}
                   for k in sorted(pool_n)],
        "hit_counts": {k: cnt.get(k, 0) for k in CLASSES},
        "hit_counts_note": "字面规则命中数(分层器口径), 非 gold 正例数; "
                           "真值以标注后的 presence 为准",
        "short_of_60": short,
        "csv_sha256": sha256_of(CSV),
        "generated_at": __import__("time").strftime("%Y-%m-%dT%H:%M:%S"),
    }
    with io.open(MANIFEST, "w", encoding="utf-8", newline="\n") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)

    print("池 %d 篇 -> 抽 %d 篇 (种子 %d)" % (len(rows), len(picks), SEED))
    print("分层单元 %d 个, 期刊族 top%d 已折出 %d 个高频刊"
          % (len(pool_n), TOP_JF, len([j for j in top])))
    print("\n%-8s %6s %6s" % ("类", "命中", "达 60"))
    for k in CLASSES:
        v = cnt.get(k, 0)
        print("%-8s %6d %6s" % (k, v, "✓" if v >= 60 else "✗ 缺 %d" % (60 - v)))
    if short:
        print("\n未达 60: %r" % short)
    else:
        print("\n16 类全部 >= 60 ✓")
    print("sample.csv sha256 = %s" % manifest["csv_sha256"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
