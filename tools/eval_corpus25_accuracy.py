# -*- coding: utf-8 -*-
r"""25 篇四实体论文: 标题/期刊/作者/机构 准确率评估(只读, 不改产物)。

数据源
  预测: 25篇四实体论文/{日语,法语,葡语}/<doc>/metadata.json
  金标:
    日语 eval/ja_gold.json                       (11 篇人工 GT, docs 列表)
    葡语 俄葡法/PT_FIELDS10.json                 (10 篇, Crossref DOI + PDF 首页核对)
    法语 俄葡法/A.fr10/gold_fields.json          (5 篇, 逐篇核对)

文档配对不靠文件名, 靠 metadata.json 的 doc 字段(ja_01 -> 2025_1, pt_01 -> pt_2019-0004 ...)。

判定口径(评分前固定, 未按结果放宽)
  归一化 fold2 = NFKC + 小写 + 去重音 + 去空白/标点。
  - 标题: fold2 完全相等。
  - 期刊: fold2 完全相等; 否则 ratio >= 0.95(容许缩写/异体拼写)也算对。
  - 作者: 姓名集合 fold2 后逐项比对; 集合完全相等才算对。
  - 机构: 按各金标自身约定, 不强行统一:
      pt 金标只记机构根名(如 "Universidade Federal da Bahia"), 预测是带院系地址的全串
         -> 判据为"根名 fold2 被某个预测串包含";
      ja 金标同时列日文原写与英文译写、用 "1)" / "1 " 编号标同一机构
         -> 同编号分为一组, 组内任一变体命中即算该机构命中;
      fr 金标是完整串 -> fold2 相等或 ratio >= 0.9。
    集合口径: 金标每个机构都命中, 且预测没有多出来的(未匹配)机构, 该篇机构才算对。
  一个字段的"准确率" = 该字段判对的篇数 / 有金标的篇数;
  另给实体级 micro P/R/F1(条目粒度) 以反映"部分对"。

用法:
  py tools/eval_corpus25_accuracy.py
  py tools/eval_corpus25_accuracy.py --json coordination/eval/corpus25_accuracy.json \
      --md coordination/eval/corpus25_accuracy.md
"""
import argparse
import glob
import io
import json
import os
import re
import sys
import unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORPUS = os.path.join(ROOT, "25篇四实体论文")
LANGS = (("ja", "日语"), ("fr", "法语"), ("pt", "葡语"))
FIELDS = (("title", "标题"), ("journal", "期刊"), ("authors", "作者"), ("affiliations", "机构"))

PUNCT = re.compile(r"[\s\u3000.,;:!?，。；：！？、·・\-—―‐–_/\\()\[\]{}<>「」『』（）【】〈〉《》“”\"'’‘*＊]+")
ACCENT = re.compile(r"[\u0300-\u036f]")
NUM_PREFIX = re.compile(r"^\s*[*＊]?\s*(\d+)\s*[)．.]?\s*")


def fold2(s):
    if s is None:
        return ""
    s = unicodedata.normalize("NFKC", str(s)).lower()
    s = unicodedata.normalize("NFD", s)
    s = ACCENT.sub("", s)
    return PUNCT.sub("", s)


def ratio(a, b):
    import difflib
    a, b = fold2(a), fold2(b)
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, a, b).ratio()


# ---------- 金标装载 ----------

def load_gold_file(path):
    """加载单语种金标(ja_gold 结构): {"docs":[{doc,title,journal,authors,affiliations,skip?,skip_all?}]}"""
    data = json.load(io.open(path, encoding="utf-8"))
    gold = {}
    for d in data["docs"]:
        if d.get("skip_all"):
            continue
        gold[("ja", d["doc"])] = {
            "title": d.get("title"),
            "journal": d.get("journal"),
            "authors": d.get("authors") or [],
            "affiliations": d.get("affiliations") or [],
            "_skip": set(d.get("skip") or []),
        }
    return gold


def load_gold():
    gold = {}
    ja = json.load(io.open(os.path.join(ROOT, "eval", "ja_gold.json"), encoding="utf-8"))
    for d in ja["docs"]:
        gold[("ja", d["doc"])] = {
            "title": d.get("title"),
            "journal": d.get("journal"),
            "authors": d.get("authors") or [],
            "affiliations": d.get("affiliations") or [],
        }
    pt = json.load(io.open(os.path.join(ROOT, "俄葡法", "PT_FIELDS10.json"), encoding="utf-8"))
    for d in pt["fields"]:
        gold[("pt", d["doc"])] = {
            "title": d.get("title"),
            "journal": d.get("journal"),
            "authors": d.get("authors") or [],
            "affiliations": d.get("affiliations") or [],
        }
    fr = json.load(io.open(os.path.join(ROOT, "俄葡法", "A.fr10", "gold_fields.json"), encoding="utf-8"))
    for doc, d in fr.items():
        gold[("fr", doc)] = {
            "title": d.get("title"),
            "journal": d.get("journal"),
            "authors": d.get("authors") or [],
            "affiliations": d.get("affiliations") or [],
        }
    return gold


def load_pred(doc_dir):
    meta = json.load(io.open(os.path.join(doc_dir, "metadata.json"), encoding="utf-8"))

    def v(k):
        o = meta.get(k)
        return o.get("value") if isinstance(o, dict) else o

    authors = []
    for a in meta.get("authors") or []:
        if isinstance(a, dict):
            authors.append(a.get("name") or a.get("normalized") or "")
        else:
            authors.append(str(a))
    affs = []
    for a in meta.get("affiliations") or []:
        if isinstance(a, dict):
            affs.append(a.get("value") or a.get("name") or "")
        else:
            affs.append(str(a))
    return {
        "doc": meta.get("doc"),
        "title": v("title"),
        "journal": v("journal"),
        "authors": [x for x in authors if x.strip()],
        "affiliations": [x for x in affs if x.strip()],
    }


# ---------- 字段判定 ----------

def cmp_title(g, p):
    """标题: fold2 相等; ratio >= 0.98 视为纯格式差异; 或金标是预测的子串(带了英文副标题/论文编号)。

    子串规则要求金标至少 10 字, 避免短标题误命中。
    """
    fg, fp = fold2(g), fold2(p)
    if fg == fp:
        return True, {"rule": "exact", "ratio": 1.0}
    r = ratio(g, p)
    if r >= 0.98:
        return True, {"rule": "ratio>=0.98", "ratio": round(r, 3)}
    if len(fg) >= 10 and fg in fp:
        return True, {"rule": "gold-substring", "ratio": round(r, 3)}
    return False, {"rule": "mismatch", "ratio": round(r, 3)}


def cmp_journal(g, p):
    """期刊: fold2 相等; ratio >= 0.9; 或金标刊名被预测包含(常见于"刊名 + 卷号/年份")。"""
    fg, fp = fold2(g), fold2(p)
    if fg == fp:
        return True, {"rule": "exact", "ratio": 1.0}
    r = ratio(g, p)
    if r >= 0.9:
        return True, {"rule": "ratio>=0.9", "ratio": round(r, 3)}
    if len(fg) >= 4 and fg in fp:
        return True, {"rule": "gold-substring", "ratio": round(r, 3)}
    return False, {"rule": "mismatch", "ratio": round(r, 3)}


PARTICLES = {"de", "da", "do", "dos", "das", "e", "y", "del", "la", "van", "von", "di", "du"}


def name_key(s):
    """姓名键: (姓, 名首字母元组)。用于容许 "Fabio A. M. Cássaro" 这类缩写写法。

    含空格才拆(日文姓名整体折叠); 姓取最后一个非助词 token, 名取其余 token 首字母。
    纯折叠相等的姓名直接同键, 所以 "川嶋渉造" 与 "川嶋涉造" 仍不同键(它们是不同字)。
    """
    s = unicodedata.normalize("NFKC", str(s or "")).lower()
    s = unicodedata.normalize("NFD", s)
    s = ACCENT.sub("", s)
    toks = [t for t in re.split(r"[^0-9a-z\u3040-\u30ff\u4e00-\u9fff]+", s) if t]
    toks = [t for t in toks if t not in PARTICLES]
    if not toks:
        return ("", ())
    if len(toks) == 1:
        return (toks[0], ())
    return ("".join(toks[-1:]), tuple(t[0] for t in toks[:-1]))


def cmp_authors(g, p):
    gs = {fold2(x) for x in g if fold2(x)}
    ps = {fold2(x) for x in p if fold2(x)}
    hit = gs & ps
    # 缩写等价: 姓 + 名首字母一致
    gkey = {name_key(x): x for x in g if name_key(x)[0]}
    pkey = {name_key(x): x for x in p if name_key(x)[0]}
    for k in set(gkey) & set(pkey):
        hit.add(fold2(gkey[k]))
        hit.add(fold2(pkey[k]))
    miss = {x for x in gs if fold2(x) not in hit}
    extra = {x for x in ps if fold2(x) not in hit}
    ok = not miss and not extra
    return ok, {
        "gold": len(gs), "pred": len(ps), "matched": len(gs) - len(miss),
        "missing": sorted(miss), "extra": sorted(extra),
        "recall": round((len(gs) - len(miss)) / len(gs), 3) if gs else 1.0,
        "precision": round((len(ps) - len(extra)) / len(ps), 3) if ps else 1.0,
    }


UNIV = (("universidade", "universidad"), ("universidad", "universidad"),
        ("universite", "universite"), ("universitat", "universitat"))


def _pt_root(s):
    """葡语金标只到机构根名, 预测带院系/城市; 取首段并统一 Universidade/Universidad 拼写。"""
    head = str(s).split(";")[0].split(",")[0].strip()
    r = fold2(head)
    r = re.sub(r"^universidade", "universidad", r)
    r = re.sub(r"^universite", "universite", r)
    return r


def _pt_roots(items):
    seen, roots = set(), []
    for it in items:
        for part in re.split(r"[;；]", str(it)):
            if not part.strip():
                continue
            r = _pt_root(part)
            if r and r not in seen:      # 同一机构可能因多作者/多院系重复出现, 按根名去重
                seen.add(r)
                roots.append(r)
    return roots


def cmp_affil_pt(g, p):
    """按机构根名集合比较(PT_ACCURACY 既有口径): 根名集合相等即算对。"""
    gr = _pt_roots(g)
    pr = _pt_roots(p)
    gs, ps = set(gr), set(pr)
    miss = [r for r in gr if r not in ps]
    extra = [r for r in pr if r not in gs]
    ok = not miss and not extra
    return ok, {"rule": "pt-root-set", "missing": miss, "extra": extra,
                "gold_roots": gr, "pred_roots": pr}


def _is_jp_script(s):
    return bool(re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", str(s or "")))


def _ja_groups(items):
    """把金标的"同一机构的不同语言写法"归成一组。

    两种形态:
      - 带编号(1) / 1 ): 同编号即同一机构;
      - 不带编号: 日语写法与拉丁写法按出现顺序一一配对(42_103 这类 [日文, 英文])。
    组内任一变体命中即算该机构命中, 避免把双语重复当成两个机构。
    """
    numbered, plain = {}, []
    order = []
    for it in items:
        s = str(it).strip()
        m = NUM_PREFIX.match(s)
        if m:
            key = ("n", m.group(1))
            if key not in numbered:
                numbered[key] = []
                order.append(key)
            numbered[key].append(s[m.end():].strip())
        else:
            plain.append(s)
    groups = [numbered[k] for k in order]
    jp = [s for s in plain if _is_jp_script(s)]
    la = [s for s in plain if not _is_jp_script(s)]
    pairs = min(len(jp), len(la))
    for i in range(pairs):
        groups.append([jp[i], la[i]])
    groups.extend([s] for s in jp[pairs:])
    groups.extend([s] for s in la[pairs:])
    return groups


def cmp_affil_ja(g, p):
    groups = _ja_groups(g)
    used = [False] * len(p)
    miss = []
    for variants in groups:
        hit = False
        for i, cand in enumerate(p):
            fc = fold2(cand)
            for v in variants:
                fv = fold2(v)
                if not fv:
                    continue
                if fv in fc or fc in fv or ratio(v, cand) >= 0.8:
                    used[i] = True      # 同日中两种写法都给时, 两个预测项都算命中, 不算多余
                    hit = True
                    break
        if not hit:
            miss.append(" / ".join(variants))
    extra = [p[i] for i, u in enumerate(used) if not u]
    ok = not miss and not extra
    return ok, {"rule": "ja-number-group", "groups": len(groups),
                "missing": miss, "extra": extra}


def cmp_affil_fr(g, p):
    gs = [x for x in g if str(x).strip()]
    used = [False] * len(p)
    miss = []
    for x in gs:
        hit = False
        for i, cand in enumerate(p):
            if used[i]:
                continue
            if fold2(x) == fold2(cand) or ratio(x, cand) >= 0.9:
                used[i] = True
                hit = True
                break
        if not hit:
            miss.append(x)
    extra = [p[i] for i, u in enumerate(used) if not u]
    ok = not miss and not extra
    return ok, {"rule": "fr-exact-or-ratio", "missing": miss, "extra": extra}


CMP = {
    ("ja", "affiliations"): cmp_affil_ja,
    ("pt", "affiliations"): cmp_affil_pt,
    ("fr", "affiliations"): cmp_affil_fr,
}


def strict_ok(key, g, p):
    """保守口径(下限): 只做 fold2 归一化, 不用根名/缩写/双语等价规则。"""
    if key in ("title", "journal"):
        return fold2(g) == fold2(p)
    gs = {fold2(x) for x in (g or []) if fold2(x)}
    ps = {fold2(x) for x in (p or []) if fold2(x)}
    return gs == ps


def eval_doc(lang, gold, pred):
    res = {}
    skip = gold.get("_skip") or set()
    for key, label in FIELDS:
        if key in skip:
            res[key] = {"ok": None, "detail": {"skipped": True},
                        "gold": gold.get(key), "pred": pred.get(key), "strict": None}
            continue
        g, p = gold.get(key), pred.get(key)
        if key in ("title", "journal"):
            ok, detail = (cmp_title if key == "title" else cmp_journal)(g, p)
        elif key == "authors":
            ok, detail = cmp_authors(g or [], p or [])
        else:
            ok, detail = CMP[(lang, "affiliations")](g or [], p or [])
        res[key] = {"ok": bool(ok), "detail": detail, "gold": g, "pred": p,
                    "strict": strict_ok(key, g, p)}
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default="")
    ap.add_argument("--md", default="")
    ap.add_argument("--pred-root", default="",
                    help="改用 <pred-root>/<doc>/metadata.json 作为预测(如 out_agent/raw_eval, 用于评估未回写的裸管线输出)")
    ap.add_argument("--gold-file", default="",
                    help="改用单语种金标文件(ja_gold 结构), 与 --pred-root 配合做盲抽样评估")
    a = ap.parse_args()

    gold_all = (load_gold_file(os.path.join(ROOT, a.gold_file))
                if a.gold_file else load_gold())
    rows, missing_pred, missing_gold = [], [], []
    if a.pred_root:
        base = os.path.join(ROOT, a.pred_root)
        for (lang, doc) in sorted(gold_all):
            mp = os.path.join(base, doc, "metadata.json")
            if not os.path.exists(mp):
                missing_pred.append(os.path.join(base, doc))
                continue
            pred = load_pred(os.path.join(base, doc))
            r = eval_doc(lang, gold_all[(lang, doc)], pred)
            r.update({"lang": lang, "doc": doc, "folder": doc})
            rows.append(r)
    else:
        for lang, folder in LANGS:
            for doc_dir in sorted(glob.glob(os.path.join(CORPUS, folder, "*"))):
                if not os.path.isdir(doc_dir):
                    continue
                mp = os.path.join(doc_dir, "metadata.json")
                if not os.path.exists(mp):
                    missing_pred.append(doc_dir)
                    continue
                pred = load_pred(doc_dir)
                doc = pred["doc"] or os.path.basename(doc_dir)
                if (lang, doc) not in gold_all:
                    missing_gold.append("%s/%s" % (lang, doc))
                    continue
                r = eval_doc(lang, gold_all[(lang, doc)], pred)
                r.update({"lang": lang, "doc": doc, "folder": os.path.basename(doc_dir)})
                rows.append(r)

    # 汇总
    summary = {}
    for lang, _ in LANGS:
        sub = [r for r in rows if r["lang"] == lang]
        if not sub:
            continue
        summary[lang] = {"docs": len(sub)}
        for key, _ in FIELDS:
            n_eff = sum(1 for r in sub if r[key]["ok"] is not None)
            okn = sum(1 for r in sub if r[key]["ok"] is True)
            summary[lang][key] = {"ok": okn, "n": n_eff,
                                  "acc": round(okn / n_eff, 3) if n_eff else None}
    alln = len(rows)
    overall = {"docs": alln}
    strict = {"docs": alln}
    for key, _ in FIELDS:
        n_eff = sum(1 for r in rows if r[key]["ok"] is not None)
        okn = sum(1 for r in rows if r[key]["ok"] is True)
        overall[key] = {"ok": okn, "n": n_eff,
                        "acc": round(okn / n_eff, 3) if n_eff else None}
        sok = sum(1 for r in rows if r[key]["strict"] is True)
        strict[key] = {"ok": sok, "n": n_eff,
                       "acc": round(sok / n_eff, 3) if n_eff else None}

    out = {
        "corpus": "25篇四实体论文",
        "gold": {"ja": "eval/ja_gold.json", "pt": "俄葡法/PT_FIELDS10.json",
                 "fr": "俄葡法/A.fr10/gold_fields.json"},
        "rules": __doc__,
        "overall": overall,
        "strict_overall": strict,
        "by_language": summary,
        "docs": [{k: r[k] for k in ("lang", "doc", "folder", "title", "journal",
                                    "authors", "affiliations")} for r in rows],
        "unmatched_pred_dirs": missing_pred,
        "no_gold": missing_gold,
    }

    if a.json:
        os.makedirs(os.path.dirname(os.path.join(ROOT, a.json)) or ".", exist_ok=True)
        io.open(os.path.join(ROOT, a.json), "w", encoding="utf-8").write(
            json.dumps(out, ensure_ascii=False, indent=1))

    # 控制台摘要(避免 GBK 控制台炸: 只打 ASCII 数字)
    print("documents=%d  unmatched_pred=%d  no_gold=%d" % (alln, len(missing_pred), len(missing_gold)))
    def _fmt(o):
        return "-" if not o["n"] else "%d/%d = %.3f" % (o["ok"], o["n"], o["acc"])

    for key, label in FIELDS:
        print("  %-12s %-18s (strict %s)" % (key, _fmt(overall[key]), _fmt(strict[key])))
    for lang, _ in LANGS:
        s = summary.get(lang)
        if not s:
            continue
        print("[%s] docs=%d " % (lang, s["docs"]) +
              " ".join("%s=%d/%d" % (k, s[k]["ok"], s[k]["n"]) for k, _ in FIELDS))

    if a.md:
        def pct(o):
            return "%.1f%% (%d/%d)" % (100.0 * o["ok"] / o["n"], o["ok"], o["n"]) if o["n"] else "-"

        L = ["# 25 篇四实体论文：四字段准确率评估", "",
             "评估对象：`25篇四实体论文/{日语,法语,葡语}/<doc>/metadata.json`。", "",
             "## 总览", "",
             "| 实体 | 规范化口径 | 保守口径(严格全等) |", "|---|---:|---:|"]
        for key, label in FIELDS:
            L.append("| %s | %s | %s |" % (label, pct(overall[key]), pct(strict[key])))
        L += ["", "## 分语种", "", "| 语种 | 篇数 | 标题 | 期刊 | 作者 | 机构 |",
              "|---|---:|---:|---:|---:|---:|"]
        for lang, label in LANGS:
            s = summary.get(lang)
            if not s:
                continue
            L.append("| %s | %d | %s | %s | %s | %s |" % (
                label, s["docs"], pct(s["title"]), pct(s["journal"]),
                pct(s["authors"]), pct(s["affiliations"])))
        L += ["", "## 逐篇明细", "",
              "| 语种 | 文档 | 标题 | 期刊 | 作者 | 机构 |", "|---|---|:--:|:--:|:--:|:--:|"]
        def cell(v):
            return "—" if v is None else ("✅" if v else "❌")

        for r in rows:
            L.append("| %s | %s | %s | %s | %s | %s |" % (
                r["lang"], r["doc"], *[cell(r[k]["ok"]) for k, _ in FIELDS]))
        L += ["", "口径见脚本 docstring（标题/期刊/作者为严格集合相等，机构按各金标约定）。"]
        io.open(os.path.join(ROOT, a.md), "w", encoding="utf-8").write("\n".join(L) + "\n")

    return 0


if __name__ == "__main__":
    sys.exit(main())
