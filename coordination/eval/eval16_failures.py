# -*- coding: utf-8 -*-
"""导出 16 类评估的失败清单（T-20261201-JP-EVAL-REPORT 的配套证据）。

口径与 eval_16class.py 完全一致：
  FN = gold presence=present 且 pred 字段为空
  FP = gold presence in (absent_in_source, unknown) 且 pred 字段非空
归因沿用存在度（gold 值在 unified 全文的 16 字滑窗命中率）：>=0.8 规则未选中；<0.5 OCR未读；其间部分缺失。

用法: python coordination/eval/eval16_failures.py
产物: coordination/eval/eval16_failures.json
"""
import io
import json
import os
import re
import sys
import unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

CLASSES = [
    ("关键词", "keywords", "keywords", True),
    ("机构", "affiliations", "affiliations", True),
    ("摘要", "abstract", "abstract", False),
    ("数据集", "datasets", "datasets", True),
    ("期刊", "journal", "journal", False),
    ("作者", "authors", "authors", True),
    ("引文句", "citation_spans", "citation_spans", True),
    ("卷", "volume", "volume", False),
    ("期", "issue", "issue", False),
    ("出版年", "year", "year", False),
    ("标题", "title", "title", False),
    ("页码", "pages_range", "pages", False),
    ("正文", "body_excerpt", "body", False),
    ("参考文献", "references", "references", True),
    ("基金", "funding", "funding", True),
    ("软件", "software", "software", True),
]

PUNCT = re.compile(u"[\\s\u3000.,;:!?，。；：！？、·・\\-—―‐–_/\\\\()\\[\\]{}<>「」『』（）【】〈〉《》“”\"'’‘*＊#＃]+")


def fold(s):
    s = unicodedata.normalize("NFKC", str(s or "")).lower()
    return PUNCT.sub("", s)


def val(m, k):
    v = m.get(k)
    return v.get("value") if isinstance(v, dict) else v


def els(xs):
    out = []
    for x in (xs or []):
        if isinstance(x, dict):
            out.append(str(x.get("citation_text") or x.get("raw") or x.get("title")
                           or x.get("name") or x.get("name_model") or x.get("text") or ""))
        else:
            out.append(str(x))
    return [y for y in out if y.strip()]


def is_empty(v):
    if isinstance(v, list):
        return len(els(v)) == 0
    return not str(v or "").strip()


def pred_dir(zone, doc):
    rel = "out" if zone == "A" else os.path.join("zones", "zone_b", "out")
    return os.path.join(ROOT, rel, doc)


def unified_text(dd):
    udir = os.path.join(dd, "unified")
    if not os.path.isdir(udir):
        return ""
    parts = []
    for n in sorted(os.listdir(udir)):
        if n.startswith("page_") and n.endswith(".json"):
            try:
                parts.append(io.open(os.path.join(udir, n), encoding="utf-8").read())
            except Exception:
                pass
    return "\n".join(parts)


def presence_rate(gold, corpus, win=16):
    t = fold(gold)
    if not t:
        return None
    fc = fold(corpus)
    if len(t) <= win:
        return 1.0 if t in fc else 0.0
    wins = [t[i:i + win] for i in range(0, len(t) - win + 1, max(1, win // 2))]
    return sum(1 for w in wins if w in fc) / float(len(wins) or 1)


def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"), encoding="utf-8"))
    out = {}
    cache = {}
    for cls, gfield, pfield, is_list in CLASSES:
        fn, fp = [], []
        for d in gold.get("docs") or []:
            pres = (d.get("presence") or {}).get(cls)
            if pres is None:
                continue
            zone, doc = d.get("zone"), d.get("doc")
            dd = pred_dir(zone, doc)
            fp_meta = os.path.join(dd, "metadata.json")
            if not os.path.isfile(fp_meta):
                continue
            if (zone, doc) not in cache:
                try:
                    cache[(zone, doc)] = json.load(io.open(fp_meta, encoding="utf-8"))
                except Exception:
                    cache[(zone, doc)] = None
            m = cache[(zone, doc)]
            if m is None:
                continue
            pv = val(m, pfield)
            pp = not is_empty(pv)
            if pres == "present" and not pp:
                gv = els(d.get(gfield)) if is_list else [str(d.get(gfield) or "")]
                gv = [x for x in gv if x.strip()]
                att = None
                corp = unified_text(dd)
                r = presence_rate(gv[0] if gv else "", corp) if gv else None
                att = ("规则未选中" if (r is not None and r >= 0.8)
                       else "OCR未读" if (r is not None and r < 0.5)
                       else "部分缺失" if r is not None else "无法判定")
                fn.append({"doc": doc, "zone": zone, "attribution": att,
                           "presence_rate": None if r is None else round(r, 3),
                           "gold_brief": " | ".join(gv[:3])[:120]})
            elif pres in ("absent_in_source", "unknown") and pp:
                pvals = els(pv) if is_list else [str(pv or "")]
                fp.append({"doc": doc, "zone": zone,
                           "gold_presence": pres,
                           "pred_brief": " | ".join([x for x in pvals if x.strip()][:3])[:120]})
        out[cls] = {"fn": fn, "fp": fp,
                    "counts": {"fn": len(fn), "fp": len(fp),
                               "fn_rule_miss": sum(1 for x in fn if x["attribution"] == "规则未选中"),
                               "fn_ocr_miss": sum(1 for x in fn if x["attribution"] == "OCR未读"),
                               "fn_partial": sum(1 for x in fn if x["attribution"] == "部分缺失")}}
    p = os.path.join(ROOT, "coordination", "eval", "eval16_failures.json")
    with io.open(p, "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")
    for cls in out:
        c = out[cls]["counts"]
        print("%-8s FN=%-4d (规则%-3d OCR%-3d 部分%-3d)  FP=%-4d" % (
            cls, c["fn"], c["fn_rule_miss"], c["fn_ocr_miss"], c["fn_partial"], c["fp"]))
    print("written:", p)


if __name__ == "__main__":
    sys.exit(main())
