# -*- coding: utf-8 -*-
"""在 review_today.py 的基础上做可自动化的"正确性"核验(只读):
  1) 题名/作者能否在正文文本中定位(幻觉或错位的代理指标)
  2) 各渠道页数与 PDF 页数是否一致(漏页检测)
  3) paddle 成功的时间分布(判断是否与队列恢复相关)
"""
import io
import json
import os
import re
import time
import unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "out")
TODAY = time.strftime("%Y-%m-%d")


def jload(fp, default=None):
    try:
        with io.open(fp, encoding="utf-8-sig") as f:
            return json.load(f)
    except Exception:
        return default


def norm(s):
    s = unicodedata.normalize("NFKC", s or "")
    s = re.sub(r"[\s\u3000]+", "", s)
    return s.lower()


def page_text(p, idx, limit=2):
    """把 unified/page_N.json 里的文字拼起来。"""
    txt = []
    for i in range(limit):
        d = jload(os.path.join(p, "unified", "page_%d.json" % i))
        if not d:
            continue
        for u in (d.get("unified") or []):
            t = u.get("main_text")
            if isinstance(t, str):
                txt.append(t)
    return norm("".join(txt))


rows = []
stats = {"n": 0, "title_ok": 0, "authors_doc": 0, "authors_total": 0, "page_match": 0, "page_checked": 0}
paddle_times = []

for d in sorted(os.listdir(OUT)):
    p = os.path.join(OUT, d)
    if not os.path.isdir(p):
        continue
    if time.strftime("%Y-%m-%d", time.localtime(os.path.getmtime(p))) != TODAY:
        continue
    meta = jload(os.path.join(p, "metadata.json"), {}) or {}
    npages = len([x for x in os.listdir(os.path.join(p, "pages"))
                  if re.match(r"page_\d+\.(jpg|png)$", x, re.I)]) if os.path.isdir(os.path.join(p, "pages")) else 0
    body = page_text(p, min(2, npages))

    t = meta.get("title") or {}
    tv = (t.get("value") if isinstance(t, dict) else t) or ""
    t_ok = bool(tv) and norm(tv)[:24] in body

    auth = meta.get("authors") or []
    a_ok = sum(1 for a in auth if isinstance(a, dict) and norm(a.get("name") or "") and norm(a.get("name"))[:6] in body)
    if auth:
        stats["authors_total"] += 1
    stats["n"] += 1
    stats["title_ok"] += 1 if t_ok else 0
    if auth and a_ok == len(auth):
        stats["authors_doc"] += 1

    # 页数一致性: 用 dots/paddle 的 page_N.json 数对比 PDF 页数
    per = {}
    for ch in ("dots", "paddle"):
        for sub in (ch + "_api", ch):
            q = os.path.join(p, "raw", sub)
            if os.path.isdir(q):
                n = len([x for x in os.listdir(q) if re.match(r"page_\d+\.json$", x)])
                if n:
                    per[ch] = n
                    break
    if npages and per:
        bad = {k: v for k, v in per.items() if v != npages}
        stats["page_checked"] += 1
        if not bad:
            stats["page_match"] += 1
        per["_mismatch"] = bad
    pad = os.path.join(p, "raw", "paddle_api")
    if os.path.isdir(pad):
        paddle_times.append(time.strftime("%H:%M", time.localtime(os.path.getmtime(pad))))

    rows.append({"doc": d, "pages": npages, "title_locatable": t_ok, "authors": len(auth),
                 "authors_locatable": a_ok, "chan_pages": per})

n = stats["n"] or 1
print("=" * 78)
print("可自动化核验(%d 篇)" % stats["n"])
print("  题名能在首页/次页正文中定位: %d/%d (%.0f%%)" % (stats["title_ok"], n, 100.0 * stats["title_ok"] / n))
print("  作者全部能在正文定位:       %d/%d (%.0f%%)" % (
    stats["authors_doc"], stats["authors_total"] or 1,
    100.0 * stats["authors_doc"] / max(1, stats["authors_total"])))
print("  dots/paddle 页数与 PDF 一致: %d/%d (%.0f%%)" % (
    stats["page_match"], stats["page_checked"] or 1,
    100.0 * stats["page_match"] / max(1, stats["page_checked"])))
print("=" * 78)
bad = [r for r in rows if r["chan_pages"].get("_mismatch")]
if bad:
    print("页数不一致的文档:")
    for r in bad:
        print("  %-30s pdf=%2d  %s" % (r["doc"], r["pages"], r["chan_pages"]["_mismatch"]))
notloc = [r for r in rows if not r["title_locatable"]]
if notloc:
    print("题名无法定位(疑似错位/幻觉/跨页):")
    for r in notloc:
        print("  %-30s 页=%d 作者=%d" % (r["doc"], r["pages"], r["authors"]))
if paddle_times:
    from collections import Counter
    c = Counter(x[:2] for x in paddle_times)
    print("paddle 产物写入的小时分布:", dict(sorted(c.items())))

with io.open(os.path.join(ROOT, ".workbuddy", "ops", "2026-11-18", "review_checks.json"), "w", encoding="utf-8") as f:
    f.write(json.dumps({"stats": stats, "rows": rows}, ensure_ascii=False, indent=1))
