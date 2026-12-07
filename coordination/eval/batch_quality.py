# -*- coding: utf-8 -*-
"""批次数据质量分析（T-20261204 batch audit）。

用法:
  python coordination/eval/batch_quality.py --date 12-04 [--json out.json]

产出（全部带分子/分母）:
  A. OCR 层健康度: 篇数 / 有 unified 文本 / 页数 / 字符数 / 空页比例
  B. 纯 OCR 提取（不依赖 LLM 与规则补全）: 用最小正则直接从页文本取值, 逐字段给成功数/分母
  C. metadata 覆盖率（规则+LLM 全链）: 逐类非空数/分母
  D. 值可回溯率（精度代理, 不是准确率）: 非空的类里, 值在页文本中可命中的比例
  E. document_type 分布 + 非正规论文误判可疑清单（结构反证启发式）
"""
import argparse
import io
import json
import os
import re
import unicodedata
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ROOTS = [("A", os.path.join(ROOT, "out")),
         ("B", os.path.join(ROOT, "zones", "zone_b", "out"))]

PUNCT = re.compile(u"[\\s\u3000.,;:!?，。；：！？、·・\\-—―‐–_/\\\\()\\[\\]{}<>「」『』（）【】〈〉《》“”\"'’‘*＊#＃]+")

FIELDS = ["title", "authors", "affiliations", "journal", "year", "volume", "issue",
          "pages", "keywords", "abstract", "body", "citation_spans", "references",
          "funding", "software", "datasets"]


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


def nonempty(v):
    return len(els(v)) > 0


def pages_text(dd):
    ud = os.path.join(dd, "unified")
    out = []
    if not os.path.isdir(ud):
        return out
    names = sorted([n for n in os.listdir(ud) if re.match(r"page_\d+\.json$", n)],
                   key=lambda x: int(re.findall(r"\d+", x)[0]))
    for n in names:
        try:
            j = json.load(io.open(os.path.join(ud, n), encoding="utf-8"))
        except Exception:
            out.append("")
            continue
        blocks = j.get("unified")
        if isinstance(blocks, list):
            out.append("\n".join(str(b.get("main_text") or "") for b in blocks))
        else:
            txt = j.get("text")
            if txt is None:
                txt = "\n".join(str(b.get("text") or "") for b in (j.get("blocks") or []))
            out.append(str(txt or ""))
    return out


# ---- 纯 OCR 最小提取器（只用页文本，无 LLM、无 metapy 规则） ----
RE_YEAR = re.compile(r"(?:19|20)\d{2}")
RE_VOL = re.compile(u"(?:第\\s*)?(\\d{1,3})\\s*[巻卷]|Vol\\.?\\s*(\\d{1,3})", re.I)
RE_ISS = re.compile(u"(?:第\\s*)?(\\d{1,3})\\s*号|No\\.?\\s*(\\d{1,3})", re.I)
RE_PAGES = re.compile(r"(?:pp?\.?\s*)?(\d{1,5})\s*[-–—〜~]\s*(\d{1,5})")
RE_JOURNAL = re.compile(u"[\\u3040-\\u30ff\\u4e00-\\u9fff々〆ヵヶ]{4,30}(?:学会誌|学誌|会誌|論文集|紀要|雑誌|ジャーナル|研究誌|Reports?|Journal|Bulletin)")
RE_KWLINE = re.compile(u"^(?:キーワード|キ一ワード|索引用語|Key\\s*words?|KEYWORDS)\\s*[:：]?", re.I | re.M)
RE_ABS = re.compile(u"^(?:要\\s*旨|抄\\s*録|Abstract|ABSTRACT|Summary)", re.M | re.I)
RE_REF = re.compile(u"^(?:文\\s*献|引用文献|参考文献|References|REFERENCES|Bibliography)\\s*$", re.M | re.I)
RE_AFFIL = re.compile(u"大学|研究所|株式会社|会社|機構|機構|病院|センター|大学院|学会|省|庁|大学校")
RE_AUTHORLINE = re.compile(u"[\\u4e00-\\u9fff]{2,4}[\\s　]+[\\u4e00-\\u9fff]{2,4}")


def ocr_extract(pages):
    """纯 OCR 最小提取：只看首页与前两页文本。返回各字段是否取到。"""
    first = pages[0] if pages else ""
    head = "\n".join(pages[:2])
    res = {}
    # 标题: 首页前 15 行里最长的一行（>=8 字，去掉页眉/编号行）
    cand = [ln.strip() for ln in first.splitlines()[:15] if len(ln.strip()) >= 8]
    res["title"] = bool(cand)
    res["journal"] = bool(RE_JOURNAL.search(first[:1500]) or RE_JOURNAL.search(head))
    res["year"] = bool(RE_YEAR.search(first[:800]))
    res["volume"] = bool(RE_VOL.search(first[:1500]))
    res["issue"] = bool(RE_ISS.search(first[:1500]))
    res["pages"] = bool(RE_PAGES.search(first[:2000]))
    res["keywords"] = bool(RE_KWLINE.search(head))
    res["abstract"] = bool(RE_ABS.search(head))
    res["references"] = bool(RE_REF.search("\n".join(pages)))
    res["affiliations"] = bool(RE_AFFIL.search(first[:2500]))
    res["authors"] = bool(RE_AUTHORLINE.search(first[:1200]))
    return res


def hit_rate(text, value, win=16):
    """值在文本中的命中率（16 字滑窗），用于可回溯率。"""
    t, ft = fold(value), fold(text)
    if not t or not ft:
        return 0.0
    if len(t) <= win:
        return 1.0 if t in ft else 0.0
    wins = [t[i:i + win] for i in range(0, len(t) - win + 1, max(1, win // 2))]
    return sum(1 for w in wins if w in ft) / float(len(wins) or 1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default="12-04", help="metadata.json mtime 的 MM-DD")
    ap.add_argument("--json", default=os.path.join(ROOT, "coordination", "eval", "batch_quality.json"))
    a = ap.parse_args()

    docs = []
    for zone, r in ROOTS:
        if not os.path.isdir(r):
            continue
        for d in sorted(os.listdir(r)):
            fp = os.path.join(r, d, "metadata.json")
            if not os.path.isfile(fp):
                continue
            if datetime.fromtimestamp(os.path.getmtime(fp)).strftime("%m-%d") != a.date:
                continue
            docs.append((zone, d, os.path.dirname(fp)))

    stat = {
        "date": a.date, "n_docs": len(docs),
        "ocr": {"has_unified": 0, "no_text": 0, "pages": 0, "chars": 0,
                "empty_pages": 0, "ge3_pages": 0, "lt200chars": 0},
        "anchor": {f: 0 for f in ["abstract", "keywords", "references", "volume", "issue", "journal", "pages", "year"]},
        "ocr_extract": {f: 0 for f in ["title", "authors", "affiliations", "journal", "year",
                                       "volume", "issue", "pages", "keywords", "abstract", "references"]},
        "meta": {f: 0 for f in FIELDS},
        "verifiable": {f: [0, 0] for f in FIELDS},
        "types": {},
        "suspect": [],
        "entity_source": {"llm": 0, "rule": 0, "both": 0, "none": 0},
    }

    for zone, doc, dd in docs:
        pages = pages_text(dd)
        txt = "\n".join(pages)
        nch = len(txt)
        stat["ocr"]["pages"] += len(pages)
        stat["ocr"]["chars"] += nch
        stat["ocr"]["empty_pages"] += sum(1 for p in pages if not p.strip())
        if pages:
            stat["ocr"]["has_unified"] += 1
            if len(pages) >= 3:
                stat["ocr"]["ge3_pages"] += 1
            if nch < 200:
                stat["ocr"]["lt200chars"] += 1
        else:
            stat["ocr"]["no_text"] += 1

        anchors = {
            "abstract": bool(RE_ABS.search("\n".join(pages[:2]))),
            "keywords": bool(RE_KWLINE.search("\n".join(pages))),
            "references": bool(RE_REF.search(txt)),
            "volume": bool(RE_VOL.search(txt[:6000])),
            "issue": bool(RE_ISS.search(txt[:6000])),
            "journal": bool(RE_JOURNAL.search(txt[:3000])),
            "pages": bool(RE_PAGES.search(txt[:3000])),
            "year": bool(RE_YEAR.search(txt[:2000])),
        }
        for k, v in anchors.items():
            if v:
                stat["anchor"][k] += 1
        oe = ocr_extract(pages)
        for k, v in oe.items():
            if v:
                stat["ocr_extract"][k] += 1

        try:
            m = json.load(io.open(os.path.join(dd, "metadata.json"), encoding="utf-8"))
        except Exception:
            m = {}
        for f in FIELDS:
            v = val(m, f)
            if nonempty(v):
                stat["meta"][f] += 1
                # 可回溯：任一条值在页文本命中 >=0.6
                ok = any(hit_rate(txt, x) >= 0.6 for x in els(v)[:3])
                stat["verifiable"][f][1] += 1
                if ok:
                    stat["verifiable"][f][0] += 1

        dt = str(val(m, "document_type") or "article")
        stat["types"][dt] = stat["types"].get(dt, 0) + 1

        # 实体来源（LLM / 规则）
        has_llm = has_rule = False
        for f in ("funding", "software", "datasets"):
            for x in (val(m, f) or []):
                if isinstance(x, dict):
                    src = str(x.get("source") or "")
                    if "llm" in src:
                        has_llm = True
                    if "rule" in src:
                        has_rule = True
        key = "both" if (has_llm and has_rule) else "llm" if has_llm else "rule" if has_rule else "none"
        stat["entity_source"][key] += 1

        # 非正规论文误判可疑：结构反证（3 项以上成立）
        if dt != "article":
            signals = []
            if RE_ABS.search("\n".join(pages[:2])):
                signals.append("有要旨/Abstract 段")
            if RE_REF.search(txt):
                signals.append("有参考文献表")
            if nch >= 3000:
                signals.append("正文>=3000字")
            if RE_AFFIL.search("\n".join(pages[:2])) and RE_AUTHORLINE.search("\n".join(pages[:2])):
                signals.append("有署名+所属")
            if len(signals) >= 3:
                stat["suspect"].append({"doc": doc, "zone": zone, "type": dt,
                                        "signals": signals, "chars": nch,
                                        "title": str(val(m, "title") or "")[:40]})

    # 汇总比率
    stat["rates"] = {
        "ocr_has_text": round(stat["ocr"]["has_unified"] / max(1, len(docs)), 4),
        "ocr_lt200": round(stat["ocr"]["lt200chars"] / max(1, len(docs)), 4),
        "empty_page_ratio": round(stat["ocr"]["empty_pages"] / max(1, stat["ocr"]["pages"]), 4),
    }
    with io.open(a.json, "w", encoding="utf-8", newline="\n") as f:
        json.dump(stat, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")

    print("batch %s: %d docs, unified %d, pages %d, chars %d" % (
        a.date, len(docs), stat["ocr"]["has_unified"], stat["ocr"]["pages"], stat["ocr"]["chars"]))
    print("types:", stat["types"])
    print("entity source:", stat["entity_source"])
    print("suspect non-article:", len(stat["suspect"]))
    print("json:", a.json)


if __name__ == "__main__":
    main()
