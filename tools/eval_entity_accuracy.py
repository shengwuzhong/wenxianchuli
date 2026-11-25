# -*- coding: utf-8 -*-
r"""16 类实体的提取准确率评估(只读 out/, 不写任何产出)。

口径与 eval/gold_eval.py 完全一致(直接复用其 fold/ratio/ref_match),
在其基础上补齐 gold_eval 未计算的两类(affiliations / keywords),
并对没有 GT 的 5 类(正文/引文句/数据集/基金/软件)只报"产出规模",不伪造准确率。

用法:
  py tools/eval_entity_accuracy.py                      # 全量 11 篇
  py tools/eval_entity_accuracy.py --doc 52_230725      # 单篇
  py tools/eval_entity_accuracy.py --json coordination/eval/entity_acc.json --md coordination/eval/entity_acc.md

判定口径:
  - 严格等值: NFKC+小写+去标点后完全相等(title/title_en/journal/year/volume/issue/pages)
  - recall  : GT 条目中有多少被 pred 命中(authors/affiliations/keywords/references)
  - ratio   : difflib 序列相似度(abstract/abstract_en), 0-1
  - 无 GT   : 只报 pred 数量与字符量, 明确标注 not_measurable
"""
import argparse, importlib.util, io, json, os, sys, unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GOLD = os.path.join(ROOT, "eval", "ja_gold.json")
OUT = os.path.join(ROOT, "out")


def _load_gold_eval():
    """复用既有评测脚本的函数, 保证口径一致(不复制实现)。"""
    fp = os.path.join(ROOT, "eval", "gold_eval.py")
    spec = importlib.util.spec_from_file_location("_gold_eval", fp)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


GE = _load_gold_eval()


def _val(m, k):
    return GE.val(m, k)


def _eq(g, p):
    if g is None and p is None:
        return True
    return GE.fold(g) == GE.fold(p)


def _recall_list(gt_items, pred_items, min_len=6, thr=0.7):
    """GT 条目被 pred 命中的比例: fold 互含 或 bigram dice>=thr。
    用于 affiliations / keywords 这种"一串名字"的字段。"""
    gt_items = [x for x in (gt_items or []) if x]
    pred_items = [x for x in (pred_items or []) if x]
    if not gt_items:
        return None, 0, 0
    if not pred_items:
        return 0.0, 0, len(gt_items)
    hit = 0
    for g in gt_items:
        fg = GE.fold(g)
        ok = False
        for p in pred_items:
            fp = GE.fold(p)
            if not fp:
                continue
            if len(fg) >= min_len and (fg in fp or fp in fg):
                ok = True
                break
            if GE.ratio(g, p) >= thr:
                ok = True
                break
        if ok:
            hit += 1
    return round(hit / float(len(gt_items)), 4), hit, len(gt_items)


def eval_doc(g, pred_dir):
    doc = g["doc"]
    fp = os.path.join(pred_dir, doc, "metadata.json")
    if not os.path.exists(fp):
        return {"doc": doc, "exists": False}
    m = json.load(io.open(fp, encoding="utf-8"))
    r = {"doc": doc, "exists": True, "fields": {}, "scale": {}}

    # 1) 严格等值字段
    for key, gk in (("title", "title"), ("title_en", "title_en"),
                    ("journal", "journal"), ("year", "year"),
                    ("volume", "volume"), ("issue", "issue"),
                    ("pages", "pages_range")):
        gv, pv = g.get(gk), _val(m, key)
        r["fields"][key] = {"gold": gv, "pred": pv, "ok": _eq(gv, pv),
                            "evaluable": (gv is not None or pv is not None)}

    # 2) authors recall
    ga = [a for a in (g.get("authors") or []) if a]
    pa = [a.get("name") if isinstance(a, dict) else a for a in (m.get("authors") or [])]
    hit = 0
    for a in ga:
        if any(GE.fold(a) in GE.fold(p) or GE.fold(p) in GE.fold(a) for p in pa if p):
            hit += 1
    r["fields"]["authors"] = {"gold_n": len(ga), "pred_n": len(pa),
                              "recall": round(hit / float(len(ga)), 4) if ga else None,
                              "hit": hit}

    # 3) affiliations recall(gold_eval 未算)
    rec, hit, n = _recall_list(g.get("affiliations"), m.get("affiliations"))
    r["fields"]["affiliations"] = {"gold_n": n, "pred_n": len(m.get("affiliations") or []),
                                   "recall": rec, "hit": hit}

    # 4) keywords recall(gold_eval 未算; GT 仅 1 篇)
    rec, hit, n = _recall_list(g.get("keywords"), m.get("keywords"), min_len=2, thr=0.9)
    r["fields"]["keywords"] = {"gold_n": n, "pred_n": len(m.get("keywords") or []),
                               "recall": rec, "hit": hit}

    # 5) abstract / abstract_en ratio
    for key, gkey in (("abstract", "abstract"), ("abstract_en", "abstract_en")):
        gv, pv = g.get(gkey), _val(m, key)
        if not gv:
            r["fields"][key] = {"gold_len": 0, "pred_len": len(pv or ""), "evaluable": False}
            continue
        r["fields"][key] = {"gold_len": len(gv), "pred_len": len(pv or ""),
                            "ratio": round(GE.ratio(gv, pv), 4), "evaluable": True}

    # 6) references
    gt = GE.gt_refs_unique(g.get("references") or [])
    pr = m.get("references") or []
    matched = title_ok = author_ok = 0
    used = set()
    for e in gt:
        i, p, t_ok, a_ok = GE.ref_match(e, pr, used)
        if p is not None:
            used.add(i)
            matched += 1
            title_ok += 1 if t_ok else 0
            author_ok += 1 if a_ok else 0
    r["fields"]["references"] = {"gold_n": len(gt), "pred_n": len(pr),
                                 "recall": round(matched / float(len(gt)), 4) if gt else None,
                                 "title_ok": round(title_ok / float(len(gt)), 4) if gt else None,
                                 "author_ok": round(author_ok / float(len(gt)), 4) if gt else None,
                                 "matched": matched}

    # 7) 无 GT 的 5 类: 只报规模, 不报准确率
    body = _val(m, "body") or ""
    r["scale"]["body_chars"] = len(GE.fold(body))
    r["scale"]["citation_spans"] = len(m.get("citation_spans") or [])
    for k in ("datasets", "funding", "software"):
        r["scale"][k] = len(m.get(k) or [])
    return r


def aggregate(rows):
    """按字段汇总: 可评篇数 / 命中数 / 平均分。"""
    keys = ["title", "title_en", "journal", "year", "volume", "issue", "pages",
            "authors", "affiliations", "keywords", "abstract", "abstract_en", "references"]
    agg = {}
    for k in keys:
        vals, hits, ev = [], 0, 0
        for r in rows:
            if not r.get("exists"):
                continue
            f = r["fields"].get(k) or {}
            if k in ("title", "title_en", "journal", "year", "volume", "issue", "pages"):
                if not f.get("evaluable"):
                    continue
                ev += 1
                hits += 1 if f.get("ok") else 0
                vals.append(1.0 if f.get("ok") else 0.0)
            elif k in ("authors", "affiliations", "keywords"):
                if f.get("recall") is None:
                    continue
                ev += 1
                hits += 1 if f.get("recall") >= 0.999 else 0
                vals.append(f["recall"])
            elif k in ("abstract", "abstract_en"):
                if not f.get("evaluable"):
                    continue
                ev += 1
                hits += 1 if (f.get("ratio") or 0) >= 0.9 else 0
                vals.append(f.get("ratio") or 0.0)
            elif k == "references":
                if f.get("recall") is None:
                    continue
                ev += 1
                hits += 1 if f["recall"] >= 0.999 else 0
                vals.append(f["recall"])
        agg[k] = {"evaluable_docs": ev, "full_hit_docs": hits,
                  "mean": round(sum(vals) / len(vals), 4) if vals else None}
    # 规模类
    sc = {}
    for k in ("body_chars", "citation_spans", "datasets", "funding", "software"):
        vs = [r["scale"].get(k, 0) for r in rows if r.get("exists")]
        sc[k] = {"total": sum(vs), "docs_nonzero": sum(1 for v in vs if v), "docs": len(vs)}
    return agg, sc


def to_md(agg, sc, rows, n_docs):
    L = ["# 16 类实体提取准确率(基线, 只读)", "",
         "- gold: `eval/ja_gold.json`(11 篇) ｜ pred: `out/` ｜ 可评文档: %d" % n_docs,
         "- 口径与 `eval/gold_eval.py` 一致; affiliations/keywords 为本脚本补算",
         "- **本表是当前三渠道(ndl 未参与 unify)的基线; ndl 接入后 delta 见文末说明**", "",
         "## 汇总", "",
         "| 实体 | 可评篇数 | 完全命中篇数 | 均值 | 口径 |",
         "| --- | --- | --- | --- | --- |"]
    label = {"title": "标题", "title_en": "标题(英)", "journal": "期刊", "year": "出版年",
             "volume": "卷", "issue": "期", "pages": "页码", "authors": "作者",
             "affiliations": "机构", "keywords": "关键词", "abstract": "摘要",
             "abstract_en": "摘要(英)", "references": "参考文献"}
    kind = {"title": "严格等值", "title_en": "严格等值", "journal": "严格等值", "year": "严格等值",
            "volume": "严格等值", "issue": "严格等值", "pages": "严格等值",
            "authors": "recall", "affiliations": "recall", "keywords": "recall",
            "abstract": "相似度", "abstract_en": "相似度", "references": "recall"}
    for k in ["title", "title_en", "authors", "affiliations", "keywords", "journal", "year",
              "volume", "issue", "pages", "abstract", "abstract_en", "references"]:
        a = agg[k]
        L.append("| %s | %d | %d | %s | %s |" % (label[k], a["evaluable_docs"],
                                                 a["full_hit_docs"], a["mean"], kind[k]))
    L += ["", "## 无 GT、只能报规模(不伪造准确率)", "",
          "| 实体 | 合计 | 非零篇数 / 可评篇数 |", "| --- | --- | --- |"]
    lab2 = {"body_chars": "正文(字符)", "citation_spans": "引文句", "datasets": "科学数据集",
            "funding": "基金", "software": "研究软件"}
    for k in ("body_chars", "citation_spans", "datasets", "funding", "software"):
        L.append("| %s | %d | %d / %d |" % (lab2[k], sc[k]["total"], sc[k]["docs_nonzero"], sc[k]["docs"]))
    L += ["", "## 逐篇明细", "",
          "| doc | title | authors | affil | journal | year | vol | issue | pages | abs | abs_en | refs recall | refs title |",
          "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in rows:
        if not r.get("exists"):
            L.append("| %s | 无 metadata | | | | | | | | | | | |" % r["doc"]); continue
        f = r["fields"]
        g = lambda k, d="-": (d if f.get(k) is None else f[k])
        ok = lambda k: ("OK" if f.get(k, {}).get("ok") else "NG")
        L.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
            r["doc"], ok("title"),
            g("authors", {}).get("recall") if isinstance(g("authors", {}), dict) else "-",
            g("affiliations", {}).get("recall") if isinstance(g("affiliations", {}), dict) else "-",
            ok("journal"), ok("year"), ok("volume"), ok("issue"), ok("pages"),
            g("abstract", {}).get("ratio") if isinstance(g("abstract", {}), dict) else "-",
            g("abstract_en", {}).get("ratio") if isinstance(g("abstract_en", {}), dict) else "-",
            g("references", {}).get("recall") if isinstance(g("references", {}), dict) else "-",
            g("references", {}).get("title_ok") if isinstance(g("references", {}), dict) else "-"))
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gold", default=GOLD)
    ap.add_argument("--pred", default=OUT)
    ap.add_argument("--doc", action="append", default=None)
    ap.add_argument("--json", default=None)
    ap.add_argument("--md", default=None)
    a = ap.parse_args()
    gold = json.load(io.open(a.gold, encoding="utf-8"))
    docs = gold["docs"]
    if a.doc:
        docs = [d for d in docs if d["doc"] in set(a.doc)]
    rows = [eval_doc(g, a.pred) for g in docs]
    agg, sc = aggregate(rows)
    n_docs = sum(1 for r in rows if r.get("exists"))
    md = to_md(agg, sc, rows, n_docs)
    print(md)
    if a.json:
        os.makedirs(os.path.dirname(os.path.abspath(a.json)), exist_ok=True)
        io.open(a.json, "w", encoding="utf-8", newline="\n").write(
            json.dumps({"docs": rows, "agg": agg, "scale": sc, "n_docs": n_docs},
                       ensure_ascii=False, indent=1))
    if a.md:
        os.makedirs(os.path.dirname(os.path.abspath(a.md)), exist_ok=True)
        io.open(a.md, "w", encoding="utf-8", newline="\n").write(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
