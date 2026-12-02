# -*- coding: utf-8 -*-
"""T-20261202-JP-ENT-VALUE 第一步：基金/软件/数据集 值级失配归类。

口径与 eval_16class.py 的 strict 值级一致：
  gold 元素 = gold[<field>_normalized] 或 gold[<field>]（字符串列表）
  pred 元素 = eval 的 _els() 取值顺序：raw > title > name > name_model > text
  fold = NFKC + lower + 去标点空白

逐 TP（gold presence=present 且 pred 非空）文档，对每个 gold 元素找最佳 pred 元素，
按以下顺序归类（首个命中即止）：
  exact        折叠后完全相等
  case_version 去掉版本后缀/大小写差异后相等
  abbr         一边是另一边的首字母缩写（JSPS vs Japan Society ...）
  en_ja        英日异写（一边纯拉丁，一边含假名/汉字，且互相包含或相似度低）
  extra        多带机构/修饰词（pred 包含 gold 的全部词元，或反之，且超出部分有修饰词）
  granular     gold 是整句、pred 是句中片段（基金典型：gold 记原文整句）
  missing      以上都不符合（真失配/漏）
输出：
  mismatch.json  逐条明细
  mismatch.md    汇总表
"""
import io
import json
import os
import re
import sys
import unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)

from coordination.eval.eval_16class import fold  # noqa: E402

FIELDS = [("基金", "funding"), ("软件", "software"), ("数据集", "datasets")]

_VERSION = re.compile(r"(?i)\b(?:ver\.?|version|v)\s*[\d.]+|\b\d+(?:\.\d+)+\b")
_CJK = re.compile(u"[\u3040-\u30ff\u3400-\u9fff]")
_LAT = re.compile(r"[A-Za-z]")
_SENT_MARK = re.compile(u"助成|支援|補助|交付|研究費|科研費|supported|funded|grant|award", re.I)
_MODIFIER = re.compile(u"大学|研究所|学会|財団|機構|センター|機構|省|庁|for|of|the|and|"
                       u"プログラム|program|project|project|研究|開発|推進|特別", re.I)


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


def initials(s):
    words = re.findall(r"[A-Za-z][A-Za-z\-]*", s)
    if len(words) < 2:
        return ""
    return "".join(w[0].lower() for w in words)


def is_acronym(short, long_):
    a, b = fold(short), fold(long_)
    if not a or not b or a == b:
        return False
    if len(a) > len(b):
        a, b = b, a
    if not (2 <= len(a) <= 8):
        return False
    if not re.fullmatch(r"[a-z0-9]+", a):
        return False
    # 全称首字母
    if initials(long_).startswith(a) or initials(short) == a and len(a) >= 2 and initials(long_).startswith(a):
        return True
    # 汉字/片假名缩合无法判，交给 en_ja
    return False


def classify(gold, preds):
    """返回 (类别, 命中的 pred 元素)。"""
    fg = fold(gold)
    best = None
    best_r = -1.0
    for p in preds:
        fp = fold(p)
        if not fp:
            continue
        if fg == fp:
            return "exact", p
        r = 0.0
        if fg and fp:
            import difflib
            r = difflib.SequenceMatcher(None, fg, fp).ratio()
        if r > best_r:
            best_r, best = r, p
    if not preds:
        return "missing", None
    fp = fold(best)
    # case/version
    if _VERSION.sub("", fg) == _VERSION.sub("", fp) and _VERSION.sub("", fg):
        return "case_version", best
    # abbr
    for p in preds:
        if is_acronym(p, gold) or is_acronym(gold, p):
            return "abbr", p
    # 英日异写
    g_cjk, g_lat = bool(_CJK.search(gold)), bool(_LAT.search(gold))
    for p in preds:
        p_cjk, p_lat = bool(_CJK.search(p)), bool(_LAT.search(p))
        if (g_cjk and p_lat and not p_cjk) or (p_cjk and g_lat and not g_cjk):
            return "en_ja", p
    # granular: gold 整句 / pred 片段
    if _SENT_MARK.search(gold) and len(fg) >= 20 and fp and fp in fg \
            and len(fg) - len(fp) >= max(8, len(fg) // 4):
        return "granular", best
    # extra: 词元包含
    gt = set(re.findall(r"[a-z0-9\u3040-\u30ff\u3400-\u9fff]+", fg))
    pt = set(re.findall(r"[a-z0-9\u3040-\u30ff\u3400-\u9fff]+", fp))
    if gt and pt and (gt <= pt or pt <= gt) and len(gt ^ pt) >= 1:
        return "extra", best
    return "missing", best


def load_pred(zone, doc):
    rel = "out" if zone == "A" else os.path.join("zones", "zone_b", "out")
    fp = os.path.join(ROOT, rel, doc, "metadata.json")
    if not os.path.isfile(fp):
        return None
    try:
        return json.load(io.open(fp, encoding="utf-8"))
    except Exception:
        return None


def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"),
                             encoding="utf-8"))
    report = {}
    for cls, f in FIELDS:
        rows = []
        for d in gold.get("docs") or []:
            if (d.get("presence") or {}).get(cls) != "present":
                continue
            m = load_pred(d.get("zone"), d.get("doc"))
            if not m:
                continue
            pv = m.get(f)
            if isinstance(pv, dict):
                pv = pv.get("value")
            preds = els_pred(pv)
            if not preds:  # 只看 TP（pred 非空）
                continue
            gv = d.get(f + "_normalized")
            if gv is None:
                gv = d.get(f)
            gs = els_gold(gv)
            items = []
            for g in gs:
                cat, hit = classify(g, preds)
                items.append({"gold": g, "cat": cat, "hit": hit})
            rows.append({"doc": d.get("doc"), "zone": d.get("zone"),
                         "n_gold": len(gs), "n_pred": len(preds),
                         "items": items,
                         "pred": preds[:8]})
        cnt = {}
        for r in rows:
            for it in r["items"]:
                cnt[it["cat"]] = cnt.get(it["cat"], 0) + 1
        # 文档级：全部 gold 元素都 exact/case_version 才算值级通过（与 strict 同义）
        ok_docs = sum(1 for r in rows if r["items"] and all(
            it["cat"] in ("exact", "case_version") for it in r["items"])
            and r["n_gold"] == r["n_pred"])
        report[cls] = {"tp_docs": len(rows), "value_ok_docs": ok_docs,
                       "value_rate": round(ok_docs / float(len(rows)), 4) if rows else None,
                       "cats": cnt, "rows": rows}
        print("%s: TP %d, 全等 %d (%.1f%%)  %s" % (
            cls, len(rows), ok_docs, 100.0 * ok_docs / max(1, len(rows)),
            json.dumps(cnt, ensure_ascii=False)))

    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mismatch.json")
    with io.open(out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=1)

    md = [u"# 实体值级失配归类（T-20261202-JP-ENT-VALUE）\n",
          u"口径同 eval_16class strict：gold 元素 vs pred `_els` 元素，fold 后比较。\n"]
    for cls, r in report.items():
        md.append(u"\n## %s\n" % cls)
        md.append(u"- TP 文档 %d，值级全等 %d（%.1f%%）\n" % (
            r["tp_docs"], r["value_ok_docs"], 100.0 * r["value_ok_docs"] / max(1, r["tp_docs"])))
        md.append(u"\n| 类别 | 条数 |\n|---|---|\n")
        for k, v in sorted(r["cats"].items(), key=lambda x: -x[1]):
            md.append(u"| %s | %d |\n" % (k, v))
        md.append(u"\n<details><summary>逐条</summary>\n\n")
        for row in r["rows"]:
            md.append(u"\n**%s** (gold %d / pred %d)\n\n" % (row["doc"], row["n_gold"], row["n_pred"]))
            for it in row["items"]:
                md.append(u"- `%s` ← `%s` ・%s\n" % (it["cat"], it["gold"][:80], (it["hit"] or "")[:60]))
        md.append(u"\n</details>\n")
    with io.open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "mismatch.md"),
                 "w", encoding="utf-8") as fh:
        fh.write("".join(md))
    print("written:", out)


if __name__ == "__main__":
    main()
