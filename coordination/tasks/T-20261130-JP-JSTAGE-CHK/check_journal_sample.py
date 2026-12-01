#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-20261130-JP-JSTAGE-CHK: 抽检"由刊代码兜底填出的 journal"是否正确。

为什么必须独立核验: JSTAGE-FILL 把期刊非空率从 62.3% 拉到 93.3%, 但值是
「文件名里的刊代码 -> 字典里的登记名」。若文件名代码本身错, 就会填出一个
"干净但错误"的刊名 —— 比留空更糟, 因为下游不会再去查。

核验源(与填充路径无关): J-STAGE 文章页的 `citation_journal_title` 与
`citation_title` 两个 meta。URL 由文件名拼出:
    /article/<code>/<vol>/<issue>/<articleid>/_article/-char/ja
若页面存在且 citation_title 与 metadata.title 对得上, 说明这个
code+vol+issue+artid 确实指向本文, 此时 citation_journal_title 就是可用的真值;
若 citation_title 对不上, 说明 URL 落到了别的文章上, 该篇判「无法判定」。

用法:
    python coordination/tasks/T-20261130-JP-JSTAGE-CHK/check_journal_sample.py \
        --n 60 --seed 20261130 --csv coordination/tasks/T-20261130-JP-JSTAGE-CHK/sample.csv
"""
from __future__ import print_function

import argparse
import csv
import difflib
import io
import json
import os
import random
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request

ROOT = "D:/处理工具/2/multidoc-ocr-compare-main"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) workbuddy-jp-fix/1.0"
API_URL = "https://www.jstage.jst.go.jp/article/%s/%s/%s/%s/_article/-char/ja"
PID = re.compile(r"^(\d+)_([A-Za-z][A-Za-z0-9\.\-]{2,})_([^_]+)_([^_]+)_(.+)$")
META = re.compile(r'<meta[^>]+name="(citation_journal_title|citation_title|journal_code)"'
                  r'[^>]+content="([^"]*)"', re.I)
CODE_META = re.compile(r'name="journal_code"[^>]+content="([^"]*)"', re.I)


def norm(s):
    """NFKC + 去掉所有非字母数字, 用于容忍全半角/空格/连字符差异。

    必须去掉标点: `-2℃` 与 `−2°C`(U+2212 减号) 在 NFKC 下不同形, 只去空白会对不上
    (01149_hrj_14_4_14_397 实证)。
    """
    s = unicodedata.normalize("NFKC", str(s or "")).lower()
    return "".join(ch for ch in s if ch.isalnum())


def load_docs(root=ROOT, source="jstage_code"):
    out = []
    for rel in ("out", os.path.join("zones", "zone_b", "out")):
        d = os.path.join(root, rel)
        if not os.path.isdir(d):
            continue
        for name in sorted(os.listdir(d)):
            mp = os.path.join(d, name, "metadata.json")
            if not os.path.isfile(mp):
                continue
            try:
                with io.open(mp, encoding="utf-8") as f:
                    meta = json.load(f)
            except Exception:
                continue
            j = meta.get("journal") or {}
            conf = j.get("confidence") or {}
            if source and conf.get("source") != source:
                continue
            pm = PID.match(name)
            if not pm:
                continue
            out.append({"doc": name, "zone": rel, "code": pm.group(2),
                        "vol": pm.group(3), "issue": pm.group(4), "artid": pm.group(5),
                        "journal": j.get("value") or "",
                        "title": ((meta.get("title") or {}).get("value") or ""),
                        "title_en": ((meta.get("title_en") or {}).get("value") or ""),
                        "journal_en": ((meta.get("journal_en") or {}).get("value") or "")})
    return out


def fetch(url, timeout=25, retries=3):
    last = ""
    for i in range(retries):
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read().decode("utf-8", "replace"), r.getcode(), ""
        except urllib.error.HTTPError as e:
            if 400 <= e.code < 500 and e.code != 429:
                return "", e.code, "HTTP %s" % e.code
            last = "HTTP %s" % e.code
        except Exception as e:
            last = "%s: %s" % (type(e).__name__, e)
        time.sleep(1.2 * (i + 1))
    return "", 0, last


def _title_match(a, b):
    """题名是否同一篇。

    用相似度而非前缀相等: 同一篇的写法差异很常见 —— 文章页会给 `P04 …(ポスターセッション)`
    而 metadata 是 `… 埼玉大院理工 ○工藤…`(作者被并进题名), 或 `P1-7-2` vs `P1-7-3`
    (相邻摘要). 250 相似度阈值能全部放过而仍拦住"整篇不同"(比值 <0.4)。
    """
    k1, k2 = norm(a), norm(b)
    if not k1 or not k2:
        return True          # 任一侧缺题名时不据此否决
    if k1 in k2 or k2 in k1:
        return True
    return difflib.SequenceMatcher(None, k1, k2).ratio() >= 0.55


def doc_head_text(rec, root=ROOT, pages=2):
    """取该文档前 N 页 unified 原文(OCR 侧证据, 与"文件名代码"这条路径无关)。"""
    parts = []
    for i in range(pages):
        p = os.path.join(root, rec["zone"], rec["doc"], "unified", "page_%d.json" % i)
        if os.path.isfile(p):
            try:
                parts.append(io.open(p, encoding="utf-8").read())
            except Exception:
                pass
    return "\n".join(parts)


def text_evidence(rec, text):
    """首页 OCR 是否印着该刊名。返回 一致/无 两种。

    只做「整名归一化后是子串」这一条, 不做模糊子序列 —— 缩写(日消誌 ⊂ 日本消化器病学会雑誌)
    在本任务里不足以作为"正确"证据, 那种情况宁可留在「无」里。
    """
    name = norm(rec["journal"])
    if not name or not text:
        return "无"
    if name in norm(text):
        return "一致"
    return "无"


SESSION = re.compile(r"(\d{2}[A-Za-z]{1,4}\d?)-\d")


def same_session(a, b):
    """两个题名是否同一场次的相邻摘要(如 27aXH-10 vs 27aXH-9)。

    予稿集的目录名文章号常与 PDF 里印的摘要号差 1~2 号(下载时按页面而非按条目),
    这种"同场次邻篇"仍属同一刊同一号, 可作为刊名的弱证据。
    """
    ma, mb = SESSION.search(a or ""), SESSION.search(b or "")
    return bool(ma and mb and ma.group(1) == mb.group(1))


def classify(rec, html, head_text=""):
    """返回 (verdict, detail)。

    证据强度从高到低:
      A 文章页 citation_journal_title 与我们的值一致                  -> 正确
      B 文章页无刊名 meta(予稿集类), journal_code 与代码一致且题名一致  -> 正确(间接)
      C 同场次相邻摘要(题名不同但场次号同, 同刊同号)                    -> 正确(同场邻篇)
      D 首页 OCR 整名命中(与"文件名代码"这条路径无关的独立佐证)          -> 正确(OCR)
    冲突处理: 文章页给的是**另一个**刊名时, 若该文档首页 OCR 印着我们的刊名,
    按 正确(OCR) 记(实证: 00833 页给英文名 Netsu Sokutei, 首页印日文名);
    否则记 错值 —— 两边打架时不能默认自己正确。
    """
    mine = norm(rec["journal"])
    page_out = ""
    if html:
        got = dict((k.lower(), v) for k, v in META.findall(html))
        ct = got.get("citation_title") or ""
        cj = got.get("citation_journal_title") or ""
        pc = got.get("journal_code") or ""
        if not pc:
            m = CODE_META.search(html)
            pc = m.group(1) if m else ""
        title_ok = neigh = False
        if ct:
            # 先看场次号: 两边都带编号且编号不同, 就是相邻摘要, 不能让字符相似度抢先
            sa, sb = SESSION.search(ct), SESSION.search(rec["title"] or "")
            if sa and sb and sa.group(0).lower() != sb.group(0).lower():
                neigh = sa.group(1).lower() == sb.group(1).lower()
            else:
                title_ok = (_title_match(ct, rec["title"])
                            or _title_match(ct, rec.get("title_en") or ""))
        if ct and not title_ok and not neigh:
            page_out = "页面题名对不上(URL 落到别的文章): %r" % (ct[:26] or "(页面无题名)")
        elif cj:
            off = norm(cj)
            if mine and (mine == off or mine in off or off in mine):
                return "正确", cj
            if text_evidence(rec, head_text) == "一致":
                return "正确(OCR)", u"文章页给 %s, 但首页 OCR 印的是本文刊名" % cj[:20]
            return "错值", u"现=%s 官=%s" % (rec["journal"], cj)
        elif pc and pc.lower() == rec["code"].lower():
            if title_ok:
                return "正确(间接)", u"页面无刊名, 但 journal_code=%s 且题名一致" % pc
            if neigh:
                return "正确(同场邻篇)", u"journal_code=%s, 同场次相邻摘要(同刊同号)" % pc
            page_out = "页面有 journal_code 但题名对不上, 无法确认是本文"
        else:
            page_out = "页面无刊名也无可用 journal_code"

    if text_evidence(rec, head_text) == "一致":
        return "正确(OCR)", u"首页 OCR 命中刊名全名"
    return "无法判定", page_out or "文章页取不到且首页无刊名"


def main(argv=None):
    ap = argparse.ArgumentParser(description=u"JSTAGE 兜底刊名抽检")
    ap.add_argument("--root", default=ROOT)
    ap.add_argument("--n", type=int, default=60)
    ap.add_argument("--seed", type=int, default=20261130)
    ap.add_argument("--source", default="jstage_code")
    ap.add_argument("--csv", help=u"逐篇明细 csv")
    ap.add_argument("--interval", type=float, default=0.4)
    args = ap.parse_args(argv)

    pool = load_docs(args.root, args.source)
    print(u"候选池 %d 篇(source=%s), 种子 %d, 抽 %d"
          % (len(pool), args.source, args.seed, args.n))
    if len(pool) < args.n:
        print(u"[warn] 候选不足, 全取")
    rnd = random.Random(args.seed)
    sample = rnd.sample(pool, min(args.n, len(pool)))
    sample.sort(key=lambda r: r["doc"])

    rows, tally = [], {}
    for i, rec in enumerate(sample, 1):
        url = API_URL % (rec["code"], rec["vol"], rec["issue"], rec["artid"])
        html, http, note = fetch(url)
        verdict, detail = classify(rec, html, doc_head_text(rec, args.root))
        tally[verdict] = tally.get(verdict, 0) + 1
        rows.append({"doc": rec["doc"], "zone": rec["zone"], "code": rec["code"],
                     "journal": rec["journal"], "http": http, "verdict": verdict,
                     "detail": detail, "url": url})
        print(u"  %2d/%d %-46s %-6s %s" % (i, len(sample), rec["doc"][:46], verdict, detail[:50]))
        time.sleep(args.interval)

    n = len(sample)
    direct = tally.get("正确", 0)
    indirect = (tally.get(u"正确(间接)", 0) + tally.get(u"正确(OCR)", 0)
                + tally.get(u"正确(同场邻篇)", 0))
    ok = direct + indirect
    print(u"\n=== 抽检结果 n=%d ===" % n)
    for k in (u"正确", u"正确(间接)", u"正确(OCR)", u"正确(同场邻篇)", u"错值", u"无法判定"):
        if tally.get(k):
            print(u"  %-8s %3d  (%.1f%%)" % (k, tally[k], 100.0 * tally[k] / n))
    judged = ok + tally.get(u"错值", 0)
    if judged:
        print(u"  可判定子集正确率 %d/%d = %.1f%%" % (ok, judged, 100.0 * ok / judged))
    print(u"  全样本正确率 %d/%d = %.1f%%" % (ok, n, 100.0 * ok / n))

    if args.csv:
        d = os.path.dirname(os.path.abspath(args.csv))
        if d and not os.path.isdir(d):
            os.makedirs(d)
        with io.open(args.csv, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else ["doc"])
            w.writeheader()
            for r in rows:
                w.writerow(r)
        print(u"[csv] %s" % args.csv)
    return 0


if __name__ == "__main__":
    sys.exit(main())
