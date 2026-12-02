# -*- coding: utf-8 -*-
"""T-20261202-JP-ENT-VALUE 二轮：基金/数据集 TP 逐条分桶（用户指定 5 桶 + 粒度桶）。

桶（用户口径）：
  exact        折叠后相等（不用修）
  abbr         缩写 vs 全称（JSPS vs Japan Society for the Promotion of Science）
  inst_proj    机构名 + 项目名拼接（一边是"机构+项目/课题号"，另一边只有一半）
  year_suffix  年份/期号后缀（"（2019-2021年度）"、"Vol.3" 之类）
  ja_en        日英混写（一边假名/汉字，一边拉丁，指同一实体）
  quote        半截引号（「」『』" ' 不配对）
  granular     gold 是整句/整条、pred 是句中片段（粒度不同构，不是写法问题）
  other        以上都不是

口径与 eval 一致：pred 元素 = raw > title > name > name_model > text；fold = NFKC+lower+去标点空白。
"""
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)

from coordination.eval.eval_16class import fold  # noqa: E402

GOLD = os.path.join(ROOT, "coordination", "eval", "eval16_gold.json")
OUT = os.path.join(ROOT, "coordination", "tasks", "T-20261202-JP-ENT-VALUE", "tp2.json")

_CJK = re.compile(u"[\u3040-\u30ff\u3400-\u9fff]")
_LAT = re.compile(r"[A-Za-z]")
_QUOTES = (u"「", u"」", u"『", u"』", u'"', u"'", u"“", u"”", u"‘", u"’")
_YEAR = re.compile(u"(?:19|20)\\d{2}\\s*(?:[-–—~〜]\\s*(?:19|20)\\d{2})?\\s*(?:年度?)?"
                   u"|第?\\s*\\d{1,3}\\s*[巻卷号期]|\\b(?:19|20)\\d{2}\\b")
_JP_ISSUE = re.compile(u"[（(]\\s*(?:19|20)\\d{2}")


def els_pred(pv):
    out = []
    for x in (pv or []):
        if isinstance(x, dict):
            out.append(str(x.get("raw") or x.get("title") or x.get("name")
                           or x.get("name_model") or x.get("text") or ""))
        else:
            out.append(str(x))
    return [y for y in out if y.strip()]


def els_gold(gv):
    return [str(x) for x in (gv or []) if str(x).strip()]


def quote_bad(s):
    for a, b in ((u"「", u"」"), (u"『", u"』"), (u"“", u"”"), (u"‘", u"’")):
        if s.count(a) != s.count(b):
            return True
    return s.count('"') % 2 == 1


def initials(s):
    w = re.findall(r"[A-Za-z][A-Za-z\-]*", s)
    if len(w) < 2:
        return ""
    return "".join(x[0] for x in w).upper()


def strip_year(s):
    return _YEAR.sub(" ", s)


def tokens(s):
    return set(t for t in re.split(u"[^0-9A-Za-z\u3040-\u30ff\u3400-\u9fff]+", fold(s)) if len(t) > 1)


def classify(g, p):
    """返回 (bucket, note)"""
    fg, fp = fold(g), fold(p)
    if fg == fp:
        return "exact", ""
    # 只在引号差异：去掉引号后相等
    gg = g
    for c in _QUOTES:
        gg = gg.replace(c, "")
    if fold(gg) == fp:
        return "quote", "去引号后相等"
    if quote_bad(g) or quote_bad(p):
        return "quote", "有未配对引号"
    # 缩写/全称
    ig = initials(g)
    if ig and len(ig) >= 2 and (ig.lower() == re.sub(r"[^a-z]", "", fp) or fp.startswith(ig.lower())):
        return "abbr", "pred 是 gold 首字母缩写"
    ip = initials(p)
    if ip and len(ip) >= 2 and ip.lower() == re.sub(r"[^a-z]", "", fg):
        return "abbr", "gold 是 pred 首字母缩写"
    # 年份/期号后缀
    if strip_year(g) != g or strip_year(p) != p:
        if fold(strip_year(g)) == fold(strip_year(p)) or fg.startswith(fp) or fp.startswith(fg):
            return "year_suffix", "去掉年份/卷期后相等或互为前缀"
    # 日英异写：一边有假名/汉字、一边纯拉丁
    if bool(_CJK.search(g)) != bool(_CJK.search(p)) and _LAT.search(g) and _LAT.search(p):
        if fg in fp or fp in fg:
            return "ja_en", "互为子串（日英混写）"
    # 机构+项目拼接：一边是另一边的严格超串，且超出的部分含机构/项目词
    if fg and fp and (fg in fp or fp in fg):
        long_, short_ = (g, p) if len(fg) > len(fp) else (p, g)
        extra = long_.replace(short_, "")
        return "inst_proj" if len(extra.strip()) else "granular", "严格超串，超出=%r" % extra[:40]
    # 词元包含（gold 词元 ⊆ pred 或反之）—— 仍是"拼接/多带修饰"一类
    tg, tp = tokens(g), tokens(p)
    if tg and tp and (tg <= tp or tp <= tg) and min(len(tg), len(tp)) >= 1:
        return "inst_proj", "词元包含"
    # 粒度：gold 长、含助成词，pred 短
    if len(fg) > 2 * len(fp) + 6 and re.search(u"助成|支援|補助|交付|研究費|科研費|supported|funded|grant", g, re.I):
        return "granular", "gold 是资助声明整句"
    return "other", ""


def main():
    gold = json.load(io.open(GOLD, encoding="utf-8"))
    res = {}
    for cls, f in (("基金", "funding"), ("数据集", "datasets")):
        rows = []
        for d in gold["docs"]:
            if (d.get("presence") or {}).get(cls) != "present":
                continue
            zone, doc = d["zone"], d["doc"]
            base = os.path.join("out" if zone == "A" else os.path.join("zones", "zone_b", "out"), doc)
            mp = os.path.join(base, "metadata.json")
            if not os.path.isfile(mp):
                continue
            m = json.load(io.open(mp, encoding="utf-8"))
            pv = m.get(f)
            if isinstance(pv, dict):
                pv = pv.get("value")
            pvals = els_pred(pv)
            if not pvals:
                continue
            gv = d.get(f + "_normalized")
            if gv is None:
                gv = d.get(f)
            gvals = els_gold(gv)
            if not gvals:
                continue
            pairs = []
            for g in gvals:
                best, score = None, -1
                for p in pvals:
                    fg, fp = fold(g), fold(p)
                    sc = 0
                    if fg == fp:
                        sc = 100
                    elif fg and fp and (fg in fp or fp in fg):
                        sc = 80 + min(len(fg), len(fp)) / max(len(fg), len(fp)) * 10
                    else:
                        tg, tp = tokens(g), tokens(p)
                        if tg and tp:
                            sc = 50 * len(tg & tp) / len(tg | tp)
                    if sc > score:
                        best, score = p, sc
                b, note = classify(g, best) if best is not None else ("other", "no pred")
                pairs.append({"gold": g, "pred": best, "bucket": b, "note": note})
            ok = (sorted(fold(x) for x in gvals) == sorted(fold(x) for x in pvals))
            rows.append({"doc": doc, "zone": zone, "ok": ok, "n_gold": len(gvals),
                         "n_pred": len(pvals), "gold": gvals, "pred": pvals, "pairs": pairs})
        res[cls] = rows
        from collections import Counter
        c = Counter(x["bucket"] for r in rows for x in r["pairs"])
        print("== %s TP 篇 %d（值级对 %d）" % (cls, len(rows), sum(1 for r in rows if r["ok"])))
        for k, v in c.most_common():
            print("   %-11s %d" % (k, v))
        # 桶清理后能对上的篇
        def fixable(r):
            return all(x["bucket"] in ("exact", "quote", "abbr", "year_suffix", "ja_en", "inst_proj")
                       for x in r["pairs"]) and r["n_gold"] == r["n_pred"]
        print("   仅靠桶内归一即可达标(元素∩且数量相等): %d" % sum(1 for r in rows if fixable(r)))
    json.dump(res, io.open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("wrote", OUT)


if __name__ == "__main__":
    main()
