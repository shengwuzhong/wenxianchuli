# -*- coding: utf-8 -*-
"""T-20261207-CITE-EXTRA-REVIEW —— 引文「多余」标记归因采样（40 篇）。

背景：citation_spans 的 P 值偏低，主因是 gold 只标了极少数标记，导致大量
真实引文被判成"多余"。本脚本把 40 篇（extra_n 最大的）里所有"pred 有、gold 无"
的去重标记逐条抽出，附前后 20 字上下文与预分类，供人工复核与后续过滤规则使用。

口径：
  extra = pred 的去重 citation_text 中，与 gold citation_spans 折叠后无一匹配的那些
  折叠 = NFKC + 小写 + 只保留字母数字（与 eval 的 strict 口径一致）
  上下文 = 在 raw 句子里定位该 citation_text，取前后各 20 字

输出：
  coordination/tasks/T-20261207-CITE-EXTRA-REVIEW/cite_extra_review.csv
    doc,page,marker,kind,context,category,evidence
  coordination/tasks/T-20261207-CITE-EXTRA-REVIEW/summary.json
"""

import csv
import io
import json
import os
import re
import sys
import unicodedata

MAIN = r"D:\处理工具\2\multidoc-ocr-compare-main"
TARGETS = os.path.join(MAIN, "coordination", "eval", "tasks_inputs", "cite_extra_targets.csv")
GOLD = os.path.join(MAIN, "coordination", "eval", "eval16_gold.json")
OUT_A = os.path.join(MAIN, "out")
OUT_B = os.path.join(MAIN, "zones", "zone_b", "out")
HERE = os.path.dirname(os.path.abspath(__file__))
TOPN = 40
CTX = 20

# ---- 预分类规则（人工复核后可能调整）----
RE_TABLE_FIG = re.compile(r"(表|図|图|Fig\.?|Table|Tab\.|式|Eq\.?|Equation|Chart|Plate)\s*$", re.I)
RE_PAGE = re.compile(r"^p{1,2}\.?\s*\d|^pp?\.\s*\d", re.I)
RE_YEARISH = re.compile(r"^(19|20)\d{2}[a-z]?$", re.I)
# 参考文献区条目：页码-页码 (年) 或 页码 (年)，是列表内条目不是正文引文
RE_REF_ENTRY = re.compile(
    r"^\d+\s*[-,–—]\s*\d+\s*\(\s*(19|20)\d{2}[a-z]?\s*\)$"
    r"|^\d+\s*\(\s*(19|20)\d{2}[a-z]?\s*\)$", re.I)
# 数字型正文引文：17) / 2） / [4] / ^{11} / ^{14)} / $ ^{1} $
RE_NUM_PAREN = re.compile(r"^\d{1,3}\s*[)）]$")
RE_NUM_BRACKET = re.compile(r"^\[\s*\d{1,3}\s*\]$")
RE_SUP = re.compile(r"^\$?\s*\^\{?[\d,\s\-–]+[}\)）]{0,2}\s*\$?$")   # 注意实序是 {15)}，) 在 } 内
# 复合标记被拆出的裸数字（^{7,8} 拆成 7 / 8，14-18) 拆成 14 / 18）
RE_BARE_NUM = re.compile(r"^\d{1,3}$")
# 生卒年：人物介绍里的（1868～1950），不是引文
RE_LIFESPAN = re.compile(r"^[（(]\s*(1[6-9]|20)\d{2}\s*[～~\-–—]\s*(1[6-9]|20)\d{2}\s*[）)]$")
# 作者-年（日文用 ，/、/, 分隔，人名可能只有 1 个汉字，如「菅1998」）
RE_JA_AUTHOR_YEAR = re.compile(r"[\u4e00-\u9fff]{1,10}(?:ら|他|編|著|訳)?\s*[,，、〔\[［（(]?\s*(?:1[6-9]|20)\d{2}")
# 作者-年（英文，名与年可无空格，如 Hall1997）
RE_EN_AUTHOR_YEAR = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ\u0100-\u017f][A-Za-zÀ-ÖØ-öø-ÿ\u0100-\u017f.'\-]{1,24}\s*[,，]?\s*[（(\[]?\s*(?:1[6-9]|20)\d{2}")
# 方括号年份（含全角［］）：[2004] / ［1993］
RE_BRACKET_YEAR = re.compile(r"[\[［]\s*(?:1[6-9]|20)\d{2}[a-z]?\s*[\]］]")
# 年份开头的引文：(2020a, Section 1) / (1889, 1917)
RE_YEAR_LEAD = re.compile(r"^[（(]\s*(?:1[6-9]|20)\d{2}[a-z]?\s*[,，:：;；/]"
                            r"|^[（(]\s*(?:1[6-9]|20)\d{2}\s*[-–—]\s*(?:1[6-9]|20)\d{2}")
RE_ETAL = re.compile(r"et\s+al|ほか", re.I)


def fold(s):
    s = unicodedata.normalize("NFKC", str(s or "")).lower()
    return "".join(c for c in s if c.isalnum())


def load_gold():
    with io.open(GOLD, encoding="utf-8") as fh:
        data = json.load(fh)
    docs = data.get("docs") if isinstance(data, dict) else data
    out = {}
    for d in docs:
        key = d.get("doc") or d.get("id")
        if key:
            out[key] = d.get("citation_spans") or []
    return out


def context_of(raw, needle, width=CTX):
    """在 raw 中定位 needle，返回前后各 width 字的上下文。"""
    if not raw or not needle:
        return ""
    i = raw.find(needle)
    if i < 0:
        # 退一步：折叠后定位（原文可能有空格差异）
        return raw[: width * 2].replace("\n", " ").strip() if len(raw) > 20 else raw
    a = max(0, i - width)
    b = min(len(raw), i + len(needle) + width)
    return raw[a:b].replace("\n", " ").strip()


def classify(marker, kind, ctx, page=None):
    """预分类，返回 (category, evidence)。优先级：参考文献条目 > 图表/页位 > 数字型 > 作者-年 > 其它。"""
    m = marker.strip()
    mfold = fold(m)
    ctx = ctx or ""
    # ⑤ 参考文献区条目（页码+年份形态，是列表条目而非正文引文）
    if RE_REF_ENTRY.match(m):
        return "5_参考文献区条目", "形如 页码-页码 (年份)，是参考文献列表内条目"
    # ① 图/表/式号
    if RE_TABLE_FIG.search(ctx[:24]) and len(mfold) <= 8:
        return "1_图表式号", "标记紧邻 表/図/Fig/Table/式"
    # ③ 页位 / 生卒年（都不是引文）
    if RE_LIFESPAN.match(m):
        return "3_页位年份_非引文", "生卒年范围（如 1868～1950），人物介绍用"
    if RE_PAGE.match(m):
        return "3_页位年份_非引文", "形如 p.13 / pp.4-5"
    if RE_YEARISH.match(m):
        return "3_页位年份_非引文", "裸年份"
    # ② 作者/机构上标：仅首页署名块（上下文无句读，是姓名/机构列表）
    #    与正文引文同形（都是 $ ^{n} $），只能靠位置+上下文区分，不能只看 $ 符号
    if RE_SUP.match(m) and str(page) in ("0", "1") and not re.search(r"[。、，]", ctx):
        return "2_作者机构上标", "首页署名块内上标（上下文无句读，为姓名/机构列表）"
    # ④a 数字型正文引文
    if RE_NUM_PAREN.match(m):
        return "4a_真引文数字型", "数字+右括号，正文第 n 篇参考文献"
    if RE_NUM_BRACKET.match(m):
        return "4a_真引文数字型", "方括号数字，正文引文"
    if RE_SUP.match(m):
        return "4a_真引文数字型", "上标数字（^{n}），正文引文或脚注号"
    if RE_BARE_NUM.match(m):
        return "4a_真引文数字型", "裸数字（多由 ^{a,b} / a-b) 复合标记拆出），正文引文"
    # ④b 作者-年正文引文
    if RE_YEAR_LEAD.match(m) or RE_BRACKET_YEAR.search(m):
        return "4b_真引文作者年", "年份打头或方括号年份，真实引文而 gold 未收录"
    if RE_JA_AUTHOR_YEAR.search(m):
        return "4b_真引文作者年", "日文作者+年份形态，真实引文而 gold 未收录"
    if RE_EN_AUTHOR_YEAR.search(m) or RE_ETAL.search(m):
        return "4b_真引文作者年", "作者-年形态，真实引文而 gold 未收录"
    # ⑥ 其它
    if len(mfold) < 4:
        return "6_其它", "过短或无实义"
    return "6_其它", "非典型形态，需人工判"


def main():
    gold = load_gold()
    with io.open(TARGETS, encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    rows = [r for r in rows if (r.get("extra_n") or "").isdigit()]
    rows.sort(key=lambda r: -int(r["extra_n"]))
    picked = rows[:TOPN]
    print("池 %d 篇，取 extra_n 最大的 %d 篇（%d ~ %d）" % (
        len(rows), len(picked), int(picked[0]["extra_n"]), int(picked[-1]["extra_n"])), flush=True)

    out_rows = []
    per_doc = []
    for r in picked:
        doc, zone = r["doc"], r["zone"]
        base = os.path.join(OUT_A if zone == "A" else OUT_B, doc)
        mp = os.path.join(base, "metadata.json")
        if not os.path.isfile(mp):
            print("  跳过（无 metadata）:", doc, flush=True)
            continue
        with io.open(mp, encoding="utf-8") as fh:
            m = json.load(fh)
        spans = m.get("citation_spans") or []
        gs = [fold(x) for x in (gold.get(doc) or []) if fold(x)]
        seen = set()
        n_extra = 0
        for sp in spans:
            ct = (sp.get("citation_text") or "").strip()
            f = fold(ct)
            if not f or f in seen:
                continue
            seen.add(f)
            # 逐条归因用精确相等：包含关系会把 "14" 和 "141" 判成同一个，过度匹配
            if f in gs:
                continue                      # 与 gold 匹配，不算多余
            n_extra += 1
            ctx = context_of(sp.get("raw") or sp.get("sentence") or "", ct)
            cat, ev = classify(ct, sp.get("kind"), ctx, sp.get("page"))
            out_rows.append({
                "doc": doc, "page": sp.get("page"), "marker": ct,
                "kind": sp.get("kind"), "context": ctx,
                "category": cat, "evidence": ev,
            })
        per_doc.append({"doc": doc, "zone": zone, "extra_n_csv": int(r["extra_n"]),
                        "pred_unique": len(seen), "gold_n": len(gs), "extra_extracted": n_extra})
        print("  %-42s pred去重 %3d  多余 %3d" % (doc[:42], len(seen), n_extra), flush=True)

    # 交付物放 coordination/eval/（任务卡 allowed_files 指定），中间产物留本目录
    coord_dir = os.path.dirname(os.path.dirname(HERE))
    eval_dir = os.path.join(coord_dir, "eval")
    if not os.path.isdir(eval_dir):
        os.makedirs(eval_dir)
    csvp = os.path.join(eval_dir, "cite_extra_review.csv")
    with io.open(csvp, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["doc", "page", "marker", "kind", "context", "category", "evidence"])
        w.writeheader()
        w.writerows(out_rows)

    from collections import Counter
    cnt = Counter(x["category"] for x in out_rows)
    summ = {"topn": TOPN, "docs_read": len(per_doc), "entries": len(out_rows),
            "by_category": dict(cnt), "per_doc": per_doc}
    with io.open(os.path.join(HERE, "summary.json"), "w", encoding="utf-8") as fh:
        json.dump(summ, fh, ensure_ascii=False, indent=1)
    print()
    print("总条目 %d，分类分布:" % len(out_rows))
    for k, v in cnt.most_common():
        print("  %-18s %4d (%.1f%%)" % (k, v, 100.0 * v / max(len(out_rows), 1)))
    print("输出:", csvp)


if __name__ == "__main__":
    main()
