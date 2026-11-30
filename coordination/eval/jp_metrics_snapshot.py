#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""日文文献指标快照 (T-20261130-JP-METRICS)。

口径严格照 coordination/tasks/PLAN-20261130-JP-FIX.md 第 0 节与 0.1 节内嵌片段,
不自创定义。分母 = out/ + zones/zone_b/out/ 下有 metadata.json 的目录, 每次运行时现算。

用法:
    python coordination/eval/jp_metrics_snapshot.py
    python coordination/eval/jp_metrics_snapshot.py --json coordination/eval/jp_metrics_before-vol.json --label before-vol

产物除 --label 外不含任何时间戳/机器路径, 因此同一语料两次运行的 JSON 可 git diff 为零;
指标一旦变化就是真实变化, 便于每个 JP 任务做「同分母前后对比」。
"""
from __future__ import print_function

import argparse
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))

# 文档目录名: <序号>_<刊代码>_<卷>_<期>_<文章ID>...
PID = re.compile(r"^(\d+)_([A-Za-z][A-Za-z0-9\.\-]{2,})_(\d+)_(\d+)_")
# 刊名里残留卷号: '日本消化器病学会雑誌 113巻' / '... 113 巻'
# 两个口径都记: any=刊名任意位置出现 N巻/卷(工单 §0「journal 仍残留 N 巻/卷」口径,
# 16:32 报 65, 本次现算 67, 差 2 篇属语料增长); tail=只认行尾, 是更严格的"值被污染"。
JOURNAL_VOL_ANY = re.compile(u"(\\d{1,3})\\s*[巻卷]")
JOURNAL_VOL_TAIL = re.compile(u"(\\d{1,3})\\s*[巻卷]\\s*$")
# 页码被抽成年份区间: '2015-2016'
YEAR_SPAN = re.compile(r"^(19|20)\d{2}\s*[\-\u2013]\s*(19|20)\d{2}$")

# 16 类实体的取值方式: scalar=dict.value, list=len>0, text=str.strip()
CLASSES = (
    ("标题", "scalar", "title"),
    ("作者", "list", "authors"),
    ("机构", "list", "affiliations"),
    ("期刊", "scalar", "journal"),
    ("出版年", "scalar", "year"),
    ("卷", "scalar", "volume"),
    ("期", "scalar", "issue"),
    ("页码", "scalar", "pages"),
    ("关键词", "list", "keywords"),
    ("摘要", "scalar", "abstract"),
    ("正文", "text", "body"),
    ("参考文献", "list", "references"),
    ("引文句/脚注", "either", ("citation_spans", "footnote_refs")),
    ("基金", "list", "funding"),
    ("软件", "list", "software"),
    ("数据集", "list", "datasets"),
)


def val(meta, key):
    """字段取值: dict 取 value, 其余原样。"""
    v = meta.get(key)
    if isinstance(v, dict):
        return v.get("value")
    if isinstance(v, list):
        return "".join(str(x) for x in v) if v and isinstance(v[0], str) else v
    return v


def sval(meta, key):
    v = val(meta, key)
    if v is None:
        return ""
    if isinstance(v, (list, tuple, dict)):
        return ""
    return str(v).strip()


def is_empty(meta, kind, key):
    if kind == "list":
        return not (meta.get(key) or [])
    if kind == "either":
        return not any(meta.get(k) for k in key)
    if kind == "text":
        v = meta.get(key)
        return not (v and str(v).strip())
    return not sval(meta, key)


def iter_docs(root=None):
    """按 zone/目录名排序产出 (zone, doc, meta_path)。"""
    root = root or ROOT
    for zone, rel in (("A", "out"), ("B", os.path.join("zones", "zone_b", "out"))):
        d = os.path.join(root, rel)
        if not os.path.isdir(d):
            continue
        for name in sorted(os.listdir(d)):
            mp = os.path.join(d, name, "metadata.json")
            if os.path.isfile(mp):
                yield zone, rel, name, mp


def page0_text(root, rel, doc):
    """首页 unified 原文, 用于「原文可证」判定; 缺失返回空串。"""
    p = os.path.join(root or ROOT, rel, doc, "unified", "page_0.json")
    if not os.path.isfile(p):
        return ""
    try:
        with io.open(p, encoding="utf-8") as f:
            return f.read()
    except Exception:
        return ""


def has_volume_proof(text, vol):
    """首页是否印有该卷号。严格照工单 §0.1 内嵌片段的三条字面判定, 不加正则变体
    (加 'Vol.N' 无空格形态会多认 1 篇, 使「原文可证」从 73 变 74, 与工单基线不符)。"""
    if not text or not vol:
        return False
    return ((u"%s\u5dfb" % vol) in text
            or (u"%s \u5dfb" % vol) in text
            or ("Vol. %s" % vol) in text)


def compute(items):
    """items: [(doc, meta, page0_text)] -> 指标 dict(纯函数, 无 IO, 可单测)。"""
    n = len(items)
    cls = {}
    for label, kind, key in CLASSES:
        empty = sum(1 for _, m, _t in items if is_empty(m, kind, key))
        cls[label] = {"empty": empty, "nonempty": n - empty,
                      "rate": round((n - empty) / n, 4) if n else 0.0}

    miss_v = sum(1 for _, m, _t in items if not sval(m, "volume"))
    miss_i = sum(1 for _, m, _t in items if not sval(m, "issue"))
    miss_both = sum(1 for _, m, _t in items
                    if not sval(m, "volume") or not sval(m, "issue"))

    parseable = bad = proven = jres = jres_tail = 0
    for doc, m, text in items:
        pm = PID.match(doc)
        if not pm:
            continue
        parseable += 1
        v = sval(m, "volume")
        if v and v != pm.group(3) and v == pm.group(4):
            bad += 1
            jn = sval(m, "journal")
            if JOURNAL_VOL_ANY.search(jn):
                jres += 1
            if JOURNAL_VOL_TAIL.search(jn):
                jres_tail += 1
            if has_volume_proof(text, pm.group(3)):
                proven += 1

    year_span = sum(1 for _, m, _t in items
                    if YEAR_SPAN.match((sval(m, "pages") or "").replace(" ", "")))
    auth_empty = sum(1 for _, m, _t in items
                     if not (m.get("authors") or []) and (m.get("body") or "").strip())
    cite_both = sum(1 for _, m, _t in items
                    if not (m.get("citation_spans") or []) and not (m.get("footnote_refs") or []))
    kw_empty_auto = sum(1 for _, m, _t in items
                        if not (m.get("keywords") or []) and (m.get("keywords_auto") or []))
    cite_ok = sum(1 for _, m, _t in items if m.get("citation_spans"))
    foot_ok = sum(1 for _, m, _t in items if m.get("footnote_refs"))

    def rate(x, d=None):
        d = n if d is None else d
        return round(x / d, 4) if d else 0.0

    return {
        "n_docs": n,
        "classes": cls,
        "bugs": {
            "volume_is_issue": {
                "docs": bad, "denom": parseable, "rate": rate(bad, parseable),
                "journal_residue": jres, "journal_residue_tail": jres_tail,
                "source_proven": proven,
            },
            "missing_volume_or_issue": {
                "docs": miss_both, "denom": n, "rate": rate(miss_both),
            },
            "missing_volume": {"docs": miss_v, "denom": n, "rate": rate(miss_v)},
            "missing_issue": {"docs": miss_i, "denom": n, "rate": rate(miss_i)},
            "pages_year_span": {"docs": year_span, "denom": n, "rate": rate(year_span)},
            "authors_empty_body": {"docs": auth_empty, "denom": n, "rate": rate(auth_empty)},
            "cite_foot_both_empty": {"docs": cite_both, "denom": n, "rate": rate(cite_both)},
            "citation_nonempty": {"docs": cite_ok, "denom": n, "rate": rate(cite_ok)},
            "footnote_nonempty": {"docs": foot_ok, "denom": n, "rate": rate(foot_ok)},
            "keywords_empty_auto": {"docs": kw_empty_auto, "denom": n, "rate": rate(kw_empty_auto)},
        },
    }


def collect(root=None, label=""):
    items = []
    for _z, rel, doc, mp in iter_docs(root):
        try:
            with io.open(mp, encoding="utf-8") as f:
                meta = json.load(f)
        except Exception:
            continue
        items.append((doc, meta, page0_text(root, rel, doc)))
    out = compute(items)
    out["label"] = label
    return out


def render(res):
    lines = []
    n = res["n_docs"]
    lines.append(u"=== 日文文献指标快照 (n=%d)%s ===" % (n, u" [%s]" % res["label"] if res.get("label") else ""))
    lines.append(u"—— 16 类非空率 ——")
    for label, _kind, _k in CLASSES:
        c = res["classes"][label]
        lines.append(u"  %-10s %5d / %-5d  %6.2f%%   空 %d"
                     % (label, c["nonempty"], n, 100.0 * c["rate"], c["empty"]))
    lines.append(u"—— bug 指标 ——")
    b = res["bugs"]
    rows = (
        (u"把期当卷", b["volume_is_issue"]["docs"], b["volume_is_issue"]["denom"]),
        (u"  其中 journal 残留 N巻", b["volume_is_issue"]["journal_residue"], b["volume_is_issue"]["docs"]),
        (u"    (行尾残留)", b["volume_is_issue"]["journal_residue_tail"], b["volume_is_issue"]["docs"]),
        (u"  其中首页原文可证", b["volume_is_issue"]["source_proven"], b["volume_is_issue"]["docs"]),
        (u"缺卷或缺期", b["missing_volume_or_issue"]["docs"], n),
        (u"缺卷", b["missing_volume"]["docs"], n),
        (u"缺期", b["missing_issue"]["docs"], n),
        (u"pages 年份区间", b["pages_year_span"]["docs"], n),
        (u"作者空且正文非空", b["authors_empty_body"]["docs"], n),
        (u"引文+脚注双空", b["cite_foot_both_empty"]["docs"], n),
        (u"引文句非空", b["citation_nonempty"]["docs"], n),
        (u"脚注非空", b["footnote_nonempty"]["docs"], n),
        (u"keywords 空但 auto 有", b["keywords_empty_auto"]["docs"], n),
    )
    for label, x, d in rows:
        lines.append(u"  %-22s %5d / %-5d  %6.2f%%" % (label, x, d, 100.0 * x / d if d else 0.0))
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=u"日文文献指标快照(16 类非空率 + 12 项 bug 指标)")
    ap.add_argument("--json", help=u"把指标写到该路径(建议 coordination/eval/jp_metrics_<label>.json)")
    ap.add_argument("--label", default="", help=u"标签, 如 before-vol / after-vol; 会写进 JSON 与表头")
    ap.add_argument("--root", default=ROOT, help=u"语料根(默认仓库根)")
    args = ap.parse_args(argv)

    res = collect(args.root, args.label)
    print(render(res))
    if args.json:
        d = os.path.dirname(os.path.abspath(args.json))
        if d and not os.path.isdir(d):
            os.makedirs(d)
        with io.open(args.json, "w", encoding="utf-8", newline="\n") as f:
            json.dump(res, f, ensure_ascii=False, indent=1, sort_keys=True)
            f.write(u"\n")
        print(u"\n[json] %s" % args.json)
    return 0


if __name__ == "__main__":
    sys.exit(main())
