# -*- coding: utf-8 -*-
"""统计今天(2026-11-18)处理产物的三渠道完成率与字段/一致性指标。只读, 不改任何产物。"""
import io
import json
import os
import re
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "out")
TODAY = time.strftime("%Y-%m-%d")


def jload(fp, default=None):
    try:
        with io.open(fp, encoding="utf-8-sig") as f:
            return json.load(f)
    except Exception:
        return default


def chan_pages(d):
    """渠道有效页数: raw/<ch>_api 或 raw/<ch> 下的 page_N.json 数。"""
    for sub in (d + "_api", d):
        p = os.path.join(OUT_DIR, "raw", sub)
        if not os.path.isdir(p):
            continue
        n = len([x for x in os.listdir(p) if re.match(r"page_\d+\.json$", x)])
        if n:
            return n, sub
        # mineru 的产物是 content_list, 不算 page_N.json
        if sub == "mineru_api" and os.path.isfile(os.path.join(p, "_calib_key")):
            return -1, sub          # 有产物但非分页 json, 用 -1 标记"有"
        if sub == "mineru" and any(x.endswith("_content_list_v2.json") for x in os.listdir(p)):
            return -1, sub
    return 0, None


def consistency(audit):
    """从 metadata_audit.json 里抽 '渠道一致NN%'。"""
    res = {}
    if not isinstance(audit, dict):
        return res
    for k, v in audit.items():
        if not isinstance(v, dict):
            continue
        basis = v.get("basis") or ""
        m = re.search(r"渠道一致\s*(\d+)%", basis)
        if m:
            res[k] = int(m.group(1))
    return res


rows = []
for d in sorted(os.listdir(OUT)):
    p = os.path.join(OUT, d)
    if not os.path.isdir(p):
        continue
    mt = time.strftime("%Y-%m-%d", time.localtime(os.path.getmtime(p)))
    if mt != TODAY:
        continue
    global OUT_DIR
    OUT_DIR = p
    meta = jload(os.path.join(p, "metadata.json"), {}) or {}
    audit = jload(os.path.join(p, "metadata_audit.json"), {}) or {}
    usum = jload(os.path.join(p, "unified", "_unified_summary.json"), {}) or {}
    pages_dir = os.path.join(p, "pages")
    npages = len([x for x in os.listdir(pages_dir) if x.lower().endswith(".png")]) if os.path.isdir(pages_dir) else 0

    chans = {}
    for ch in ("mineru", "dots", "paddle"):
        n, sub = chan_pages(ch)
        chans[ch] = {"pages": n, "src": sub}

    def val(k):
        v = meta.get(k)
        if isinstance(v, dict):
            v = v.get("value")
        return v

    refs = meta.get("references")
    rows.append({
        "doc": d,
        "pages": npages,
        "channels": chans,
        "n_ok": sum(1 for c in chans.values() if c["pages"] != 0),
        "title": (val("title") or "").strip(),
        "authors": meta.get("authors") or [],
        "journal": val("journal"),
        "year": val("year"),
        "volume": val("volume"),
        "issue": val("issue"),
        "pages_field": val("pages"),
        "abstract": (val("abstract") or ""),
        "keywords": meta.get("keywords") or [],
        "n_refs": len(refs) if isinstance(refs, list) else 0,
        "document_type": meta.get("document_type"),
        "flags": meta.get("quality_flags") or [],
        "metrics": usum.get("metrics") or {},
        "levels": usum.get("levels") or {},
        "consistency": consistency(audit),
        "has_index": os.path.isfile(os.path.join(p, "index.html")),
        "mtime": time.strftime("%H:%M", time.localtime(os.path.getmtime(p))),
    })

# ---- 汇总 ----
n = len(rows)
print("=" * 78)
print("今天(%s)有产物的文档: %d 篇" % (TODAY, n))
print("=" * 78)

full = [r for r in rows if r["n_ok"] == 3]
two = [r for r in rows if r["n_ok"] == 2]
one = [r for r in rows if r["n_ok"] == 1]
zero = [r for r in rows if r["n_ok"] == 0]
print("三渠道齐全 %d (%.0f%%) | 两渠道 %d | 单渠道 %d | 全缺 %d" % (
    len(full), 100.0 * len(full) / n, len(two), len(one), len(zero)))
for ch in ("mineru", "dots", "paddle"):
    ok = sum(1 for r in rows if r["channels"][ch]["pages"] != 0)
    print("  %-7s 成功 %2d/%d (%.0f%%)" % (ch, ok, n, 100.0 * ok / n))
print("-" * 78)
print("按渠道缺失的文档:")
for r in rows:
    miss = [c for c, v in r["channels"].items() if v["pages"] == 0]
    if miss:
        print("  %-30s 缺 %-22s 页数=%s" % (r["doc"], ",".join(miss), r["pages"]))

print("-" * 78)
def rate(key, pred):
    k = sum(1 for r in rows if pred(r))
    print("  %-22s %2d/%d (%.0f%%)" % (key, k, n, 100.0 * k / n))

print("字段非空率:")
rate("题名", lambda r: len(r["title"]) >= 4)
rate("作者>=1", lambda r: len(r["authors"]) >= 1)
rate("刊名", lambda r: bool(r["journal"]))
rate("年", lambda r: bool(r["year"]))
rate("卷", lambda r: bool(r["volume"]))
rate("页码", lambda r: bool(r["pages_field"]))
rate("摘要", lambda r: len(r["abstract"]) >= 40)
rate("参考文献>=1", lambda r: r["n_refs"] >= 1)

lv = {"high": 0, "mid": 0, "low": 0, "none": 0}
for r in rows:
    for k, v in (r["levels"] or {}).items():
        lv[k] = lv.get(k, 0) + v
tot = sum(lv.values()) or 1
print("-" * 78)
print("归一化分组置信度: high %d (%.0f%%) | mid %d (%.0f%%) | low %d (%.0f%%)" % (
    lv.get("high", 0), 100.0 * lv.get("high", 0) / tot,
    lv.get("mid", 0), 100.0 * lv.get("mid", 0) / tot,
    lv.get("low", 0), 100.0 * lv.get("low", 0) / tot))
cov = [r["metrics"].get("coverage") for r in rows if r["metrics"]]
oto = [r["metrics"].get("one_to_one") for r in rows if r["metrics"]]
if cov:
    print("归一化 coverage 均值 %.3f | one_to_one 均值 %.3f | 文档数 %d" % (
        sum(cov) / len(cov), sum(oto) / len(oto), len(cov)))

flags = {}
for r in rows:
    for f in r["flags"]:
        flags[f] = flags.get(f, 0) + 1
print("-" * 78)
print("质量标记:", ", ".join("%s=%d" % (k, v) for k, v in sorted(flags.items(), key=lambda x: -x[1])))

cons = {}
for r in rows:
    for k in ("title", "authors", "journal", "year", "pages"):
        if k in r["consistency"]:
            cons.setdefault(k, []).append(r["consistency"][k])
print("-" * 78)
print("字段渠道一致率(均值/达标>=90%篇数):")
for k, v in cons.items():
    print("  %-8s 均值 %5.1f%%   达标 %d/%d" % (k, sum(v) / len(v), sum(1 for x in v if x >= 90), len(v)))

with io.open(os.path.join(ROOT, ".workbuddy", "ops", "2026-11-18", "review_stats.json"), "w", encoding="utf-8") as f:
    f.write(json.dumps({"date": TODAY, "n": n, "rows": rows}, ensure_ascii=False, indent=1))
print("=" * 78)
print("明细已写入 .workbuddy/ops/2026-11-18/review_stats.json")
