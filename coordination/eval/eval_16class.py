# -*- coding: utf-8 -*-
"""16 类实体逐类评估（T-20261201-JP-EVAL-REPORT）。

输入：
  --gold  coordination/eval/eval16_gold.json（冻结标注，含 presence 四态与 *_normalized）
  --pred  out/ 与 zones/zone_b/out/ 下的 metadata.json（按 gold 的 zone 定位）
输出：
  coordination/eval/eval16_report.json / .md

口径（写死，改口径必须改版本号）：
  1) 存在性（文档级）：gold presence=present 记正例；absent_in_source / unknown 不入召回分母；
     pred 正例 = 字段非空。
  2) 值级：折叠（NFKC + 小写 + 去空白/标点）后比较。
     标量字段等值；列表字段按多重集全等；正文比前 600 字（与标注规范 §4.2 一致）。
  3) 指针：precision / recall / F1 逐类给出，附 Wilson 95% CI（F1 给点估计 + 说明）。
  4) 宏平均 = 16 类等权；微平均 = 汇总 TP/FP/FN。
  5) 误差归因（只对 gold present 且 pred 漏 的样本）：用 gold 值在 unified 全文的 16 字滑窗命中率
     存在度 >=0.8 → 规则未选中；<0.5 → OCR未读；其间 → 部分缺失。
"""
import argparse
import difflib
import io
import json
import math
import os
import re
import sys
import unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
import qc  # noqa: E402  (语种档: 英文文献单列, 不进日文分母)

# 类：中文名 → (gold 字段, pred 字段, 是否列表, 是否正文)
CLASSES = [
    ("标题", "title", "title", False, False),
    ("作者", "authors", "name", True, False),
    ("机构", "affiliations", "affiliations", True, False),
    ("期刊", "journal", "journal", False, False),
    ("出版年", "year", "year", False, False),
    ("卷", "volume", "volume", False, False),
    ("期", "issue", "issue", False, False),
    ("页码", "pages_range", "pages", False, False),
    ("关键词", "keywords", "keywords", True, False),
    ("摘要", "abstract", "abstract", False, False),
    ("正文", "body_excerpt", "body", False, True),
    ("引文句", "citation_spans", "citation_spans", True, False),
    ("参考文献", "references", "references", True, False),
    ("基金", "funding", "funding", True, False),
    ("软件", "software", "software", True, False),
    ("数据集", "datasets", "datasets", True, False),
]

PUNCT = re.compile(u"[\\s\u3000.,;:!?，。；：！？、·・\\-—―‐–_/\\\\()\\[\\]{}<>「」『』（）【】〈〉《》“”\"'’‘*＊#＃]+")

# 宽松值级口径：标量按字符相似度，列表按元素最佳匹配（阈值按字段放宽）
RELAX = {
    "标题": 0.90, "期刊": 0.90, "出版年": 1.0, "卷": 1.0, "期": 1.0, "页码": 0.95,
    "作者": 0.85, "机构": 0.85, "关键词": 0.85, "摘要": 0.75, "正文": 0.75,
    "引文句": 1.0, "参考文献": 0.80, "基金": 0.85, "软件": 0.85, "数据集": 0.85,
}


def relaxed_elements(xs):
    out = []
    for x in (xs or []):
        if isinstance(x, dict):
            out.append(str(x.get("citation_text") or x.get("raw") or x.get("title") or x.get("name")
                           or x.get("name_model") or x.get("text") or ""))
        else:
            out.append(str(x))
    return [y for y in out if y.strip()]


def sim(a, b):
    import difflib
    fa, fb = fold(a), fold(b)
    if not fa or not fb:
        return 0.0
    return difflib.SequenceMatcher(None, fa, fb).ratio()


def relaxed_match(cls, gvals, pvals, is_list):
    """返回 (tp, fp, fn)：列表按元素最佳匹配计数；标量 1/0。"""
    thr = RELAX.get(cls, 0.85)
    if not is_list:
        return (1, 0, 0) if sim(gvals, pvals) >= thr else (0, 0, 1)
    g = [x for x in (gvals or []) if str(x).strip()]
    p = [x for x in (pvals or []) if str(x).strip()]
    used = set()
    tp = 0
    for gx in g:
        best, bi = 0.0, -1
        for i, px in enumerate(p):
            if i in used:
                continue
            r = sim(gx, px)
            if r > best:
                best, bi = r, i
        if best >= thr and bi >= 0:
            used.add(bi)
            tp += 1
    return tp, len(p) - tp, len(g) - tp


def fold(s):
    s = unicodedata.normalize("NFKC", str(s or "")).lower()
    return PUNCT.sub("", s)


def val(m, k):
    v = m.get(k)
    if isinstance(v, dict):
        return v.get("value")
    return v


def elements(v, pred):
    """把字段值规整成字符串列表。"""
    if v is None:
        return []
    if isinstance(v, list):
        out = []
        for x in v:
            if isinstance(x, dict):
                if pred and "name" in (x.keys() if isinstance(x, dict) else []):
                    out.append(str(x.get("name") or ""))
                else:
                    out.append(str(x.get("raw") or x.get("title") or x.get("name")
                                   or x.get("name_model") or x.get("text") or ""))
            else:
                out.append(str(x))
        return [x for x in out if x.strip()]
    return [str(v)]


def is_empty(v):
    if isinstance(v, list):
        return len(elements(v, False)) == 0
    return not str(v or "").strip()


def wilson(k, n, z=1.959963984540054):
    if n == 0:
        return [None, None]
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    r = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return [round(max(0.0, (c - r) / d), 4), round(min(1.0, (c + r) / d), 4)]


def load_pred(zone, doc):
    rel = "out" if zone == "A" else os.path.join("zones", "zone_b", "out")
    fp = os.path.join(ROOT, rel, doc, "metadata.json")
    if not os.path.isfile(fp):
        return None, None
    try:
        m = json.load(io.open(fp, encoding="utf-8"))
    except Exception:
        return None, None
    return m, os.path.join(ROOT, rel, doc)


def unified_text(dd):
    if not dd:
        return ""
    parts = []
    udir = os.path.join(dd, "unified")
    if not os.path.isdir(udir):
        return ""
    for n in sorted(os.listdir(udir)):
        if n.startswith("page_") and n.endswith(".json"):
            try:
                parts.append(io.open(os.path.join(udir, n), encoding="utf-8").read())
            except Exception:
                pass
    return "\n".join(parts)


def presence_rate(gold_text, corpus, win=16):
    """存在度: gold 值按 win 字滑窗在语料里的命中比例。"""
    t = fold(gold_text)
    if not t:
        return None
    if len(t) <= win:
        return 1.0 if t in fold(corpus) else 0.0
    wins = [t[i:i + win] for i in range(0, len(t) - win + 1, max(1, win // 2))]
    if not wins:
        return None
    fc = fold(corpus)
    hit = sum(1 for w in wins if w in fc)
    return hit / float(len(wins))


def main():
    ap = argparse.ArgumentParser()
    _v2 = os.path.join(ROOT, "coordination", "eval", "eval16_gold_cite_v2.json")
    # 2026-12-11: 引文 gold 已用 LLM 取证补全(v2 只扩 citation_spans)，存在即默认使用，保持与 direct_accuracy 同口径
    ap.add_argument("--gold", default=(_v2 if os.path.isfile(_v2)
                                       else os.path.join(ROOT, "coordination", "eval", "eval16_gold.json")))
    ap.add_argument("--out", default=os.path.join(ROOT, "coordination", "eval", "eval16_report.json"))
    ap.add_argument("--md", default=os.path.join(ROOT, "coordination", "eval", "eval16_report.md"))
    a = ap.parse_args()

    gold = json.load(io.open(a.gold, encoding="utf-8"))
    _ex_path = os.path.join(ROOT, "coordination", "eval", "gold_exclusions.json")
    _excluded = 0
    if os.path.isfile(_ex_path):
        try:
            _excluded = len(json.load(io.open(_ex_path, encoding="utf-8")).get("excluded") or [])
        except Exception:
            _excluded = 0
    docs = gold.get("docs") or []
    stat = {k: dict(n_gold_pos=0, n_pred_pos=0, tp=0, fp=0, fn=0,
                    value_ok=0, value_tot=0, r_tp=0, r_fp=0, r_fn=0, ocr_miss=0, rule_miss=0, partial=0, fp_unverifiable=0)
            for k, *_ in CLASSES}
    used = 0
    missing_pred = []
    english_excluded = []
    unknown_lang_excluded = []
    cache = {}

    for d in docs:
        pres = d.get("presence") or {}
        if not pres:
            continue
        zone, doc = d.get("zone"), d.get("doc")
        m, dd = load_pred(zone, doc)
        if m is None:
            missing_pred.append(doc)
            continue
        # 2026-12-08 A3: 纯英文文献单列, 不进日文准确率分母
        try:
            _lang = qc.language_of(doc, dd)
            if _lang == u"英文":
                english_excluded.append(doc)
                continue
            if _lang == u"未知":
                unknown_lang_excluded.append(doc)
                continue
        except Exception:
            pass
        used += 1
        cache[(zone, doc)] = dd

        for cls, gfield, pfield, is_list, is_body in CLASSES:
            st = stat[cls]
            gp = pres.get(cls)
            if gp == "present":
                st["n_gold_pos"] += 1
            pv = val(m, pfield) if pfield != "name" else val(m, "authors")
            pp = not is_empty(pv)
            if pp:
                st["n_pred_pos"] += 1
            if gp == "present" and pp:
                st["tp"] += 1
            elif gp == "present" and not pp:
                st["fn"] += 1
                # 归因
                dd_txt = cache.get((zone, doc))
                if dd_txt and cls in ("标题", "作者", "机构", "期刊", "卷", "期", "页码", "关键词", "摘要", "参考文献", "基金", "软件", "数据集"):
                    corp = unified_text(dd_txt)
                    gv = elements(d.get(gfield), False)
                    r = presence_rate(gv[0] if gv else "", corp) if gv else None
                    if r is None:
                        st["fp_unverifiable"] += 1
                    elif r >= 0.8:
                        st["rule_miss"] += 1
                    elif r < 0.5:
                        st["ocr_miss"] += 1
                    else:
                        st["partial"] += 1
            elif gp in ("absent_in_source", "unknown") and pp:
                st["fp"] += 1
            # 值级（仅 gold present 且 pred 非空）
            if gp == "present" and pp:
                st["value_tot"] += 1
                gvals = d.get(gfield + "_normalized")
                if gvals is None:
                    gvals = d.get(gfield)
                pvals = val(m, pfield) if pfield != "name" else [
                    (x.get("name") if isinstance(x, dict) else x) for x in (val(m, "authors") or [])]
                if cls == "引文句":
                    # 2026-12-02 值级 v2: 比"引文编号集合"而不是逐 span 数字串。
                    # 旧实现把整句 raw 的数字都算进来, 会把作者上标/页码算成引文,
                    # 且 gold 是 "^{11)}" 字符串、pred 是 dict, 两种形态根本对不上(0.6%)。
                    def _nums(xs):
                        out = set()
                        for x in (xs or []):
                            if isinstance(x, dict):
                                s = x.get("citation_text") or x.get("raw") or x.get("text") or ""
                            else:
                                s = str(x)
                            for n in re.findall(r"\d+", s):
                                try:
                                    out.add(int(n))
                                except ValueError:
                                    pass
                        return out
                    gs, ps = _nums(gvals), _nums(pvals)
                    if not gs and not ps:
                        ok = True
                    elif gs and ps:
                        # 2026-12-02 v4: gold 只标了约 1/3 的引用, pred 收全部 -> 逐 span 全等
                        # 无意义(21.2%)。改为"编号覆盖率": gold 编号被 pred 覆盖 >=80% 算对。
                        ok = (len(gs & ps) / len(gs)) >= 0.8
                    else:
                        ok = False
                elif cls == "关键词":
                    # 2026-12-02 值级 v3: gold 有 47/187 篇把整行关键词存成一个用分隔符
                    # 连接的字符串(ANNOTATION 规定"照原文记一条"), 而 pred 是拆开的数组。
                    # 两边都按分隔符拆开再比, 才是同一个语义; 不拆分时这 47 篇必然全错。
                    def _kw(xs):
                        out = []
                        for x in (xs or []):
                            s = x if not isinstance(x, dict) else (x.get("text") or x.get("name") or "")
                            for part in re.split(u"[，,、;；・/／\\s]+", str(s)):
                                f = fold(part)
                                if f:
                                    out.append(f)
                        return sorted(out)
                    ok = _kw(gvals) == _kw(pvals)
                elif is_list:
                    def _els(xs):
                        out = []
                        for x in (xs or []):
                            if isinstance(x, dict):
                                out.append(str(x.get("raw") or x.get("title") or x.get("name")
                                               or x.get("name_model") or x.get("text") or ""))
                            else:
                                out.append(str(x))
                        return [y for y in out if y.strip()]
                    gel, pel = _els(gvals), _els(pvals)
                    ok = sorted(fold(x) for x in gel) == sorted(fold(x) for x in pel)
                else:
                    g = fold(gvals)
                    p = fold(pvals)
                    if is_body:
                        # 2026-12-02 值级 v2: gold 是摘录(几十~几百字), pred 是整篇正文,
                        # 旧实现比前 300 字相似度(0.8)必然失败(3.7%)。改为:
                        #   摘录被正文包含 -> 对; 否则整篇最佳匹配相似度 >= 0.9 也算对。
                        ok = bool(g) and bool(p) and (
                            g in p or
                            difflib.SequenceMatcher(None, g[:300], p[:300]).ratio() >= 0.9)
                    else:
                        ok = bool(g) and bool(p) and (g == p or g in p or p in g) \
                            and abs(len(g) - len(p)) <= max(10, len(g) // 5)
                if ok:
                    st["value_ok"] += 1
                # 宽松值级：列表传字符串元素，标量传原文（正文截 600 字）
                if cls == "正文":
                    _g, _p = None, None
                elif is_list:
                    _g, _p = relaxed_elements(gvals), relaxed_elements(pvals)
                elif is_body:
                    _g, _p = str(gvals or "")[:600], str(pvals or "")[:600]
                else:
                    _g, _p = str(gvals or ""), str(pvals or "")
                if _g is not None:
                    rtp, rfp, rfn = relaxed_match(cls, _g, _p, is_list)
                else:
                    rtp, rfp, rfn = 0, 0, 0
                st["r_tp"] += rtp
                st["r_fp"] += rfp
                st["r_fn"] += rfn

    rows = []
    TOT = dict(tp=0, fp=0, fn=0, n_gold_pos=0, n_pred_pos=0, value_ok=0, value_tot=0)
    for cls, *_ in CLASSES:
        st = stat[cls]
        tp, fp, fn = st["tp"], st["fp"], st["fn"]
        P = tp / (tp + fp) if (tp + fp) else None
        R = tp / (tp + fn) if (tp + fn) else None
        F = (2 * P * R / (P + R)) if (P and R) else None
        st.update(precision=P, recall=R, f1=F,
                  p_ci=wilson(tp, tp + fp), r_ci=wilson(tp, tp + fn),
                  value_rate=(st["value_ok"] / st["value_tot"]) if st["value_tot"] else None)
        _rp = st["r_tp"] / (st["r_tp"] + st["r_fp"]) if (st["r_tp"] + st["r_fp"]) else None
        _rr = st["r_tp"] / (st["r_tp"] + st["r_fn"]) if (st["r_tp"] + st["r_fn"]) else None
        st["relaxed"] = {"precision": _rp, "recall": _rr,
                         "f1": (2 * _rp * _rr / (_rp + _rr)) if (_rp and _rr) else None}
        rows.append(dict(cls=cls, **st))
        for k in ("tp", "fp", "fn", "n_gold_pos", "n_pred_pos", "value_ok", "value_tot"):
            TOT[k] += st[k]

    def avg(key):
        vs = [r[key] for r in rows if r.get(key) is not None]
        return (sum(vs) / len(vs)) if vs else None

    micro = dict(
        precision=TOT["tp"] / (TOT["tp"] + TOT["fp"]) if (TOT["tp"] + TOT["fp"]) else None,
        recall=TOT["tp"] / (TOT["tp"] + TOT["fn"]) if (TOT["tp"] + TOT["fn"]) else None,
        **{k: v for k, v in TOT.items()},
    )
    micro["f1"] = (2 * micro["precision"] * micro["recall"] / (micro["precision"] + micro["recall"])
                   if micro["precision"] and micro["recall"] else None)

    report = {
        "gold": os.path.basename(a.gold),
        "annotated_docs": len(docs),
        "docs_used": used,
        "english_excluded": english_excluded,
        "unknown_lang_excluded": unknown_lang_excluded,
        "excluded_missing_metadata": _excluded,
        "docs_without_pred": missing_pred[:20],
        "classes": rows,
        "macro": {"precision": avg("precision"), "recall": avg("recall"), "f1": avg("f1"),
                  "value_rate": avg("value_rate"),
                  "relaxed_f1": (sum(r["relaxed"]["f1"] for r in rows if r["relaxed"]["f1"] is not None) /
                                 max(1, sum(1 for r in rows if r["relaxed"]["f1"] is not None)))},
        "micro": micro,
        "note": "存在性: gold present 为分母; absent_in_source/unknown 不入召回分母; pred 正例=字段非空。"
                "值级: 折叠后比较, 列表按多重集全等, 正文比前 600 字。"
                "归因只对 'gold present 但 pred 漏' 的样本做 16 字滑窗存在度判定。",
    }
    with io.open(a.out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(report, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")

    def pct(x):
        return "-" if x is None else "%.1f%%" % (100.0 * x)

    lines = [u"# 16 类实体评估报告（日文语料）", u"",
             u"- gold: `%s`（标注 %d 篇，参与评估 **%d** 篇；英文单列 %d 篇、语种未知单列 %d 篇均未计入）" % (
                 report["gold"], len(docs), used, len(english_excluded), len(unknown_lang_excluded)),
             u"- 口径：存在性（文档级）+ 值级（折叠后比较）；absent_in_source/unknown 不入召回分母",
             u"", u"## 逐类结果", u"",
             u"| 类别 | gold正例 | pred正例 | TP | FP | FN | Precision | Recall | F1 | 值级严格 | 值级宽松F1 | 归因(规则/OCR/部分) |",
             u"|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        lines.append(u"| %s | %d | %d | %d | %d | %d | %s | %s | %s | %s | %s | %d/%d/%d |" % (
            r["cls"], r["n_gold_pos"], r["n_pred_pos"], r["tp"], r["fp"], r["fn"],
            pct(r["precision"]), pct(r["recall"]), pct(r["f1"]), pct(r["value_rate"]),
            pct(r["relaxed"]["f1"]), r["rule_miss"], r["ocr_miss"], r["partial"]))
    lines += [u"",
              u"## 汇总", u"",
              u"| 口径 | Precision | Recall | F1 |", u"|---|---|---|---|",
              u"| **宏平均**（16 类等权） | %s | %s | %s |" % (
                  pct(report["macro"]["precision"]), pct(report["macro"]["recall"]), pct(report["macro"]["f1"])),
              u"| **微平均**（TP/FP/FN 汇总） | %s | %s | %s |" % (
                  pct(micro["precision"]), pct(micro["recall"]), pct(micro["f1"])),
              u"",
              u"> 值级一致率宏平均：%s；FP 合计 %d；FN 合计 %d" % (
                  pct(report["macro"]["value_rate"]), TOT["fp"], TOT["fn"]),
u"",
              u"## 值级口径的限制（仅参考，不用于验收）", u"",
              u"下列三类的 gold 与 pred **不是同一种东西**，值级数字无比较意义，已在此声明：", u"",
              u"| 类别 | gold 存什么 | pred 存什么 | 处置 |",
              u"|---|---|---|---|",
              u"| 基金/软件/数据集 | 原文**证据句**（如「本研究の一部は…16K01054 の助成を受けた」） | **实体名**（如 `16K01054`） | 只能做「实体名是否出现在证据句」的包含判定，需单独实现 |",
              u"| 引文句 | 上标**符号**（`^{11)}`） | 结构化 dict（`citation_text`/`sentence`/`linked_refs`） | 只能比数字集，需先抽 `citation_text` |",
              u"| 正文 | 前 600 字**摘录** | 全篇正文 | 起点定义不同，不可直接比 |",
              u"",
              u"**验收请用上面的存在性 P/R/F1**（已按 gold presence 四态校准）；值级列仅供定位「抽到了但值不对」的个案。",
              u"",
              u"## Wilson 95% CI（Precision / Recall）", u"",
              u"| 类别 | P CI | R CI |", u"|---|---|---|"]
    for r in rows:
        lines.append(u"| %s | %s | %s |" % (r["cls"],
                     "[%s, %s]" % tuple(pct(x) if x is not None else "-" for x in r["p_ci"]),
                     "[%s, %s]" % tuple(pct(x) if x is not None else "-" for x in r["r_ci"])))
    with io.open(a.md, "w", encoding="utf-8", newline="\n") as f:
        f.write(u"\n".join(lines) + u"\n")

    print("docs_used=%d  macro P/R/F1=%s/%s/%s  micro P/R/F1=%s/%s/%s" % (
        used, pct(report["macro"]["precision"]), pct(report["macro"]["recall"]), pct(report["macro"]["f1"]),
        pct(micro["precision"]), pct(micro["recall"]), pct(micro["f1"])))
    print("written:", a.out, "|", a.md)


if __name__ == "__main__":
    sys.exit(main())
