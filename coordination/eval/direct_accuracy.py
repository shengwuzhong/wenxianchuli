# -*- coding: utf-8 -*-
"""直取准确率评估（T-20261204-DIRECT-ACC）。

口径（写死）:
  分母 = gold presence=present 且该篇有 OCR 文本 的篇数（无文本 -> 未检测，不入分母）
  直取正确 = 值非空 且 值可在 OCR 文本回溯（16 字滑窗命中 >=0.6）且 与 gold 一致
  抽到但值错 = 值非空 且 可回溯 且 与 gold 不一致
  非直取（官方回填/字典/推断）= 值非空 但 不可回溯  -> 不计为正确，单列
  完全没抽到 = gold present 但 值为空
  噪声 = gold presence=absent_in_source 但 值为空（正确拒绝）/ 非空（FP）
  错误根源（对 值错+没抽到）:
    text_full    = gold 值在文本中可回溯 >=0.8  -> 规则问题（可提升）
    text_partial = 0.3~0.8                      -> OCR/合并质量（规则难提升）
    text_absent  = <0.3                         -> 文本缺失（不可提升）

产物: coordination/eval/direct_accuracy.json / .md
"""
import io
import json
import os
import re
import unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ROOTS = {"A": os.path.join(ROOT, "out"), "B": os.path.join(ROOT, "zones", "zone_b", "out")}
_GOLD_V1 = os.path.join(ROOT, "coordination", "eval", "eval16_gold.json")
_GOLD_V2 = os.path.join(ROOT, "coordination", "eval", "eval16_gold_cite_v2.json")
# 2026-12-11[T-20261211-GOLD-CITE-V2] 引文句 gold 是抽样标注，已用 LLM 取证补全（抽样复核 28/30 正确）。
# v2 只把 citation_spans 扩成并集，其余字段与 v1 完全相同；存在即默认使用，可用 --gold 显式覆盖。
GOLD = _GOLD_V2 if os.path.isfile(_GOLD_V2) else _GOLD_V1

CLASSES = [
    ("标题", "title", "title", False),
    ("作者", "authors", "authors", True),
    ("机构", "affiliations", "affiliations", True),
    ("期刊", "journal", "journal", False),
    ("出版年", "year", "year", False),
    ("卷", "volume", "volume", False),
    ("期", "issue", "issue", False),
    ("页码", "pages_range", "pages", False),
    ("关键词", "keywords", "keywords", True),
    ("摘要", "abstract", "abstract", False),
    ("正文", "body_excerpt", "body", False),
    ("引文句", "citation_spans", "citation_spans", True),
    ("参考文献", "references", "references", True),
    ("基金", "funding", "funding", True),
    ("软件", "software", "software", True),
    ("数据集", "datasets", "datasets", True),
]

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
                # 2026-12-08: 实体类(数据集/软件/基金)的 gold 记的是**实体名**，不是原文证据串。
                # 这里让 name_model 优先于 raw —— 度量对齐 gold 口径（WB ENTITY-LOCATE 结论一）。
                out.append(str(y.get("citation_text") or y.get("title") or y.get("name")
                               or y.get("name_model") or y.get("raw") or y.get("text") or ""))
            else:
                out.append(str(y))
        return [s for s in out if s.strip()]
    return [str(x)] if str(x).strip() else []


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


def hit(text_f, value, win=16):
    t = fold(value)
    if not t or not text_f:
        return 0.0
    if len(t) <= win:
        return 1.0 if t in text_f else 0.0
    wins = [t[i:i + win] for i in range(0, len(t) - win + 1, max(1, win // 2))]
    return sum(1 for w in wins if w in text_f) / float(len(wins) or 1)


def cite_marks(xs):
    """引文标记拆两组：编号(1-999) 与 年份(1900-2030)。same() 与召回/多余统计共用。"""
    num, year = set(), set()
    for x in els(xs):
        for tok in re.split(u"[,\uff0c\u3001;\uff1b/]", str(x)):
            for n in re.findall(r"\d+", tok):
                v = int(n)
                if 1900 <= v <= 2030:
                    year.add(v)
                elif 1 <= v <= 999:
                    num.add(v)
    return num, year


def same(cls, gold, pred):
    if not gold or not pred:
        return False
    if cls == "引文句":
        # 2026-12-07 口径修正: 引文有两种形态——编号型(^{1)}, [1], 1)) 与 年型((著者 2004))。
        # 旧口径把所有数字并成一个集合，年份与编号互相污染（17.3% 里有相当比例是口径假错）。
        # 新口径: 分别取「编号集合(1-999)」与「年份集合(1900-2030)」，两者都相等才算正确。
        gn, gy = cite_marks(gold)
        pn, py = cite_marks(pred)
        if not gn and not gy:
            return False
        return gn == pn and gy == py
    if cls == "参考文献":
        # 条目口径：年份+首作者+首页 的键集合，gold 全覆盖且 pred 额外不超过 10%
        def keys(xs):
            out = set()
            for x in xs:
                if isinstance(x, dict):
                    out.add((str(x.get("year") or ""),
                             fold((els(x.get("authors")) or [""])[0])[:12],
                             fold(str(x.get("pages") or ""))))
                else:
                    ys = re.findall(r"(?:19|20)\d{2}", str(x))
                    out.add((ys[0] if ys else "", "", ""))
            return out
        gk, pk = keys(gold), list(keys(pred))
        # 2026-12-09: 键集来自 set, 迭代序随 PYTHONHASHSEED 变 → 贪心匹配结果会 ±1 抖动。
        # 排序固定后同一份数据重复评测结果一致(实测 101↔100)。
        pk.sort()
        if not gk:
            return False
        used = set()
        matched = 0
        for (gy, ga, gp) in gk:
            for i, (py, pa, pp) in enumerate(pk):
                if i in used:
                    continue
                if gy and py and gy != py:
                    continue
                if (gp and pp and gp == pp) or (ga and pa and (ga in pa or pa in ga)):
                    used.add(i)
                    matched += 1
                    break
        cov = matched / float(len(gk))
        ratio = len(pk) / float(len(gk))
        return cov >= 0.8 and 0.8 <= ratio <= 1.2
    gl, pl = els(gold), els(pred)
    if cls in ("作者", "机构", "关键词", "基金", "软件", "数据集"):
        gs = sorted(fold(x) for x in gl)
        ps = sorted(fold(x) for x in pl)
        if gs == ps:
            return True
        # 宽松：列表元素互相包含（拆法差异不算错）
        used, hitn = set(), 0
        for g in gs:
            for i, p in enumerate(ps):
                if i in used:
                    continue
                if g and p and (g in p or p in g):
                    used.add(i)
                    hitn += 1
                    break
        return hitn == len(gs) and len(gs) > 0
    g, p = fold(gold), fold(pred)
    if cls == "正文":
        return bool(g) and bool(p) and (g in p or p in g)
    return bool(g) and bool(p) and (g == p or g in p or p in g)


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--gold", default=GOLD)
    ap.add_argument("--out", default=os.path.join(ROOT, "coordination", "eval", "direct_accuracy.json"))
    a = ap.parse_args()
    gold = json.load(io.open(a.gold, encoding="utf-8"))
    # 2026-12-10: 已归档文献（archive/index.json）**不属于语料**，必须显式剔除。
    # 之前靠「产物被移走」隐式剔除，云端批次一夜之间重新生成了 470 篇已归档英文文献的 out/，
    # 分母整体 +11~13、undetected 同步下降，历史数字就不可比了。
    _arch_fp = os.path.join(ROOT, "archive", "index.json")
    archived = set()
    try:
        _idx = json.load(io.open(_arch_fp, encoding="utf-8"))
        _items = _idx.get("items") if isinstance(_idx, dict) else _idx
        if isinstance(_items, dict):
            _items = list(_items.values())
        archived = set(x["doc"] for x in (_items or []) if isinstance(x, dict) and x.get("doc"))
    except Exception:
        archived = set()
    docs = [d for d in (gold.get("docs") or []) if d.get("presence")
            and d.get("doc") not in archived]
    stat = {c: dict(present=0, absent=0, undetected=0, correct=0, wrong=0, miss=0,
                    backfill=0, tp_noise=0, neg_ok=0, extra_noise=0,
                    root_full=0, root_partial=0, root_absent=0, unverifiable=0) for c, *_ in CLASSES}
    # 2026-12-07 引文句另报「召回/多余」两维：gold 标注是抽样，严格全等会被"多抽的真引文"误判。
    cite_cov_sum = 0.0
    cite_cov_n = 0
    cite_cov90 = 0
    cite_extra_sum = 0.0
    text_cache = {}

    for d in docs:
        zone, doc = d.get("zone"), d.get("doc")
        dd = os.path.join(ROOTS[zone], doc)
        if dd not in text_cache:
            text_cache[dd] = fold(doc_text(dd))
        ft = text_cache[dd]
        try:
            m = json.load(io.open(os.path.join(dd, "metadata.json"), encoding="utf-8"))
        except Exception:
            m = None
        pres = d.get("presence") or {}
        for cls, gfield, pfield, _is_list in CLASSES:
            st = stat[cls]
            gp = pres.get(cls)
            if gp == "present":
                if not ft:
                    st["undetected"] += 1
                    continue
                st["present"] += 1
                gvals = d.get(gfield)
                pvals = val(m, pfield) if m else None
                # 2026-12-08: 摘要有语种双字段(abstract / abstract_en)，gold 只记「该文档有没有摘要」。
                # abstract 空时回退 abstract_en：英文摘要的文档不再被判成缺摘要（WB ABS 归因口径）。
                if cls == "摘要" and m and not els(pvals):
                    pvals = val(m, "abstract_en")
                if cls == "引文句":
                    gn, gy = cite_marks(gvals)
                    pn, py = cite_marks(pvals)
                    gset, pset = gn | gy, pn | py
                    if gset:
                        _cov = len(gset & pset) / float(len(gset))
                        cite_cov_sum += _cov
                        cite_cov_n += 1
                        cite_extra_sum += len(pset - gset) / float(len(gset))
                        if _cov >= 0.9:
                            cite_cov90 += 1
                if not els(gvals):
                    # 2026-12-07 口径诚实性: presence=present 但 gold 没给值 → **不可核验**,
                    # 不得记成"没抽到/值错"(86 篇摘要里 49 篇属于此类, 会把准确率压低十几个点)。
                    st["unverifiable"] += 1
                    continue
                if not els(pvals):
                    st["miss"] += 1
                    r = max([hit(ft, x) for x in els(gvals)] or [0.0])
                    if r >= 0.8:
                        st["root_full"] += 1
                    elif r >= 0.3:
                        st["root_partial"] += 1
                    else:
                        st["root_absent"] += 1
                    continue
                # 只有期刊存在官方回填（J-STAGE 字典 / journal_en 推断）才需回溯校验；
                # 其余类的值都是 OCR/版面派生，不存在官方回填。
                traceable = (any(hit(ft, x) >= 0.6 for x in els(pvals)[:3])
                             if cls == "期刊" else True)
                if same(cls, gvals, pvals):
                    if traceable:
                        st["correct"] += 1
                    else:
                        st["backfill"] += 1
                        st["wrong"] += 1
                else:
                    st["wrong"] += 1
                    # 列表类：额外元素 = 混入噪声（gold 里没有的项）
                    if cls in ("作者", "机构", "关键词", "参考文献", "基金", "软件", "数据集", "引文句"):
                        def _keys(xs):
                            if cls == "引文句":
                                return set(tuple(sorted(re.findall(r"\d+", str(x)))) for x in xs)
                            return set(fold(x) for x in xs if fold(x))
                        gk, pk = _keys(els(gvals)), _keys(els(pvals))
                        if pk - gk:
                            st["extra_noise"] = st.get("extra_noise", 0) + 1
                    if traceable:
                        r = max([hit(ft, x) for x in els(gvals)] or [0.0])
                        if r >= 0.8:
                            st["root_full"] += 1
                        elif r >= 0.3:
                            st["root_partial"] += 1
                        else:
                            st["root_absent"] += 1
                    else:
                        st["root_absent"] += 1
            elif gp in ("absent_in_source", "unknown"):
                if gp == "unknown":
                    st["undetected"] += 1
                    continue
                st["absent"] += 1
                pvals = val(m, pfield) if m else None
                if els(pvals):
                    st["tp_noise"] += 1
                else:
                    st["neg_ok"] += 1

    rows = []
    for cls, *_ in CLASSES:
        st = stat[cls]
        # 2026-12-07: 分母剔除「presence=present 但 gold 无值」的不可核验篇
        denom = st["present"] - st.get("unverifiable", 0)
        acc = round(st["correct"] / denom, 4) if denom else None
        fixable = st["root_full"]
        # 可达上限：规则问题按 80% 修复率（规划假设，依据见报告）
        ceiling = round((st["correct"] + 0.8 * fixable) / denom, 4) if denom else None
        rows.append(dict(cls=cls, denom=denom, **st, accuracy=acc,
                         fixable=fixable, ceiling=ceiling,
                         backfill_rate=round(st["backfill"] / denom, 4) if denom else None,
                         noise_denom=st["absent"],
                         noise_rate=round(st["tp_noise"] / st["absent"], 4) if st["absent"] else None))

    cite_recall = round(cite_cov_sum / cite_cov_n, 4) if cite_cov_n else None
    cite_cov90_rate = round(cite_cov90 / float(cite_cov_n), 4) if cite_cov_n else None
    cite_extra_rate = round(cite_extra_sum / cite_cov_n, 4) if cite_cov_n else None
    out = {"gold_docs": len(docs), "rows": rows,
           "citation_metrics": {"n": cite_cov_n,
                                "mean_recall": cite_recall,
                                "recall90_rate": cite_cov90_rate,
                                "mean_extra_rate": cite_extra_rate,
                                "note": "gold 标注为抽样；严格全等会被'多抽的真引文'惩罚，"
                                        "故另报召回与多余两维"},
           "assumption": "上限按规则问题 80% 可修复估算；OCR质量与文本缺失不计入可达上限"}
    p = a.out
    with io.open(p, "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")

    def pc(x):
        return "-" if x is None else "%.1f%%" % (100 * x)

    print("%-8s %6s %6s %6s %6s %6s %6s %6s" % ("类", "分母", "直取对", "值错", "没抽到", "回填", "准确率", "上限"))
    for r in rows:
        print("%-8s %6d %6d %6d %6d %6d %6s %6s" % (
            r["cls"], r["denom"], r["correct"], r["wrong"], r["miss"], r["backfill"],
            pc(r["accuracy"]), pc(r["ceiling"])))
    print("gold 文件: %s" % os.path.basename(a.gold))
    print("引文句另报: 平均召回 %s · 召回>=90%% 的篇 %s · 平均多余率 %s (分母 %d)"
          % (pc(cite_recall), pc(cite_cov90_rate), pc(cite_extra_rate), cite_cov_n))
    print("written:", p)


if __name__ == "__main__":
    main()
