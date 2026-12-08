# -*- coding: utf-8 -*-
"""全库口径（固定分母）的 16 类直取统计。

分母 = 全库剔除「非正规论文」后的篇数（document_type != article 全部剔除），16 类共用。
直取 = 字段非空且值可在页文本回溯（>=0.6）；期刊额外剔除字典回填（不可回溯即视为回填）。
准确率需要原文事实标注：全库仅 295 篇有标注，其余无法判定「值错 / 原文无」，
故本脚本只产出可全库计算的量：直取抽到率、可回溯率、未抽到。

产物: coordination/eval/corpus_direct_coverage.json
"""
import io
import json
import os
import re
import sys
import unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
import qc  # noqa: E402  (语种档: 英文文献单列, 不进日文分母)
ROOTS = {"A": os.path.join(ROOT, "out"), "B": os.path.join(ROOT, "zones", "zone_b", "out")}
FIELDS = ["title", "authors", "affiliations", "journal", "year", "volume", "issue",
          "pages", "keywords", "abstract", "body", "citation_spans", "references",
          "funding", "software", "datasets"]
PUNCT = re.compile(u"[\\s\u3000.,;:!?，。；：！？、·・\\-—―‐–_/\\\\()\\[\\]{}<>「」『』（）【】〈〉《》“”\"'’‘*＊#＃]+")


def fold(s):
    return PUNCT.sub("", unicodedata.normalize("NFKC", str(s or "")).lower())


def val(m, k):
    v = m.get(k)
    return v.get("value") if isinstance(v, dict) else v


def els(x):
    if x is None:
        return []
    if isinstance(x, list):
        out = []
        for y in x:
            if isinstance(y, dict):
                out.append(str(y.get("citation_text") or y.get("raw") or y.get("title")
                               or y.get("name") or y.get("name_model") or y.get("text") or ""))
            else:
                out.append(str(y))
        return [s for s in out if s.strip()]
    return [str(x)] if str(x).strip() else []


def hit(ft, value, win=16):
    t = fold(value)
    if not t or not ft:
        return 0.0
    if len(t) <= win:
        return 1.0 if t in ft else 0.0
    wins = [t[i:i + win] for i in range(0, len(t) - win + 1, max(1, win // 2))]
    return sum(1 for w in wins if w in ft) / float(len(wins) or 1)


def doc_text(dd):
    ud = os.path.join(dd, "unified")
    if not os.path.isdir(ud):
        return ""
    parts = []
    for n in sorted([x for x in os.listdir(ud) if re.match(r"page_\d+\.json$", x)],
                    key=lambda x: int(re.findall(r"\d+", x)[0])):
        try:
            j = json.load(io.open(os.path.join(ud, n), encoding="utf-8"))
        except Exception:
            continue
        bl = j.get("unified")
        parts.append("\n".join(str(b.get("main_text") or "") for b in bl)
                     if isinstance(bl, list) else "")
    return "\n".join(parts)


def main():
    total = 0
    excluded = {}
    base_docs = []
    english_docs = []
    unknown_docs = []
    for zone, r in ROOTS.items():
        if not os.path.isdir(r):
            continue
        for d in sorted(os.listdir(r)):
            fp = os.path.join(r, d, "metadata.json")
            if not os.path.isfile(fp):
                continue
            try:
                m = json.load(io.open(fp, encoding="utf-8"))
            except Exception:
                continue
            total += 1
            dt = str(val(m, "document_type") or "article")
            if dt != "article":
                excluded[dt] = excluded.get(dt, 0) + 1
                continue
            try:
                lang = qc.language_of(d, os.path.dirname(fp))
            except Exception:
                lang = u"未知"
            if lang == u"英文":
                # 2026-12-08 A3: 纯英文文献单列, 不进日文准确率分母
                excluded["english"] = excluded.get("english", 0) + 1
                english_docs.append((zone, d, os.path.dirname(fp), m))
                continue
            if lang == u"未知":
                # 语种无法判定(正文过短/无脚本字符) → 单列, 不污染日文分母
                excluded["unknown_lang"] = excluded.get("unknown_lang", 0) + 1
                unknown_docs.append((zone, d, os.path.dirname(fp), m))
                continue
            base_docs.append((zone, d, os.path.dirname(fp), m))

    def scan(docs):
        st = {f: {"nonempty": 0, "traceable": 0, "backfill_excluded": 0} for f in FIELDS}
        for zone, d, dd, m in docs:
            ft = fold(doc_text(dd))
            for f in FIELDS:
                pv = val(m, f)
                if not els(pv):
                    continue
                tr = any(hit(ft, x) >= 0.6 for x in els(pv)[:3])
                if f == "journal" and not tr:
                    st[f]["backfill_excluded"] += 1
                    continue
                st[f]["nonempty"] += 1
                if tr:
                    st[f]["traceable"] += 1
        return st

    base = len(base_docs)
    stat = scan(base_docs)
    en_stat = scan(english_docs)
    un_stat = scan(unknown_docs)

    out = {"corpus_total": total, "excluded": excluded, "base": base,
           "fields": stat,
           "english": {"docs": len(english_docs), "fields": en_stat},
           "unknown_lang": {"docs": len(unknown_docs), "fields": un_stat},
           "note": "分母=base(日文等非英文 article, 已剔除英文与语种未知)；英文单列在 "
                   "english.fields, 语种未知单列在 unknown_lang.fields。准确率需原文事实标注，"
                   "全库仅 295 篇有标注，故本表给直取抽到率与可回溯率"}
    p = os.path.join(ROOT, "coordination", "eval", "corpus_direct_coverage.json")
    with io.open(p, "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")

    print("corpus_total=%d excluded=%s base=%d" % (total, excluded, base))
    print("%-16s %6s %6s %8s %8s" % ("字段", "直取非空", "分母", "抽到率", "可回溯率"))
    for f in FIELDS:
        s = stat[f]
        print("%-16s %6d %6d %7.1f%% %7.1f%%" % (
            f, s["nonempty"], base, 100.0 * s["nonempty"] / base, 100.0 * s["traceable"] / base))
    if english_docs:
        print("\n[英文文献单列] docs=%d（不进上面分母）" % len(english_docs))
        n = len(english_docs)
        print("%-16s %6s %6s %8s %8s" % ("字段", "直取非空", "分母", "抽到率", "可回溯率"))
        for f in FIELDS:
            s = en_stat[f]
            print("%-16s %6d %6d %7.1f%% %7.1f%%" % (
                f, s["nonempty"], n, 100.0 * s["nonempty"] / n, 100.0 * s["traceable"] / n))
    if unknown_docs:
        print("\n[语种未知单列] docs=%d（不进上面分母）" % len(unknown_docs))
        n = len(unknown_docs)
        print("%-16s %6s %6s %8s %8s" % ("字段", "直取非空", "分母", "抽到率", "可回溯率"))
        for f in FIELDS:
            s = un_stat[f]
            print("%-16s %6d %6d %7.1f%% %7.1f%%" % (
                f, s["nonempty"], n, 100.0 * s["nonempty"] / n, 100.0 * s["traceable"] / n))
    print("written:", p)


if __name__ == "__main__":
    main()
