# -*- coding: utf-8 -*-
r"""实体抽取失败归因: 区分"OCR 没读到"与"规则没选中"(只读 out/)。

动机: 换 OCR 渠道(如 NDLOCR)只能修复前者。若失败原因是后者, 新增渠道的边际收益为 0。
所以评估"接渠道能否提升准确率"之前, 必须先做这一步归因。

口径:
  - 存在度(existence) = GT 文本按 16 字滑窗切分后, 能在 unified 全文中精确命中的窗比例。
  - 存在度 >= 0.8 且 pred 分低 -> 判"规则未选中"; < 0.5 -> "OCR 缺失"; 之间 -> "部分缺失"。
  - 机构等短字段改用 fold 互含检查(前 3 页)。

用法:
  py tools/eval_entity_diagnosis.py                      # 摘要 + 机构
  py tools/eval_entity_diagnosis.py --json coordination/eval/diagnosis.json
"""
import argparse, importlib.util, io, json, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GOLD = os.path.join(ROOT, "eval", "ja_gold.json")
OUT = os.path.join(ROOT, "out")
WIN = 16


def _ge():
    fp = os.path.join(ROOT, "eval", "gold_eval.py")
    spec = importlib.util.spec_from_file_location("_gold_eval_diag", fp)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


GE = _ge()


def unified_pages(doc, out_root=OUT):
    d = os.path.join(out_root, doc, "unified")
    if not os.path.isdir(d):
        return []
    out = []
    for f in sorted(os.listdir(d)):
        if re.match(r"page_\d+\.json$", f):
            j = json.load(io.open(os.path.join(d, f), encoding="utf-8"))
            out.append("".join((u.get("main_text") or "") for u in j.get("unified") or []))
    return out


def existence(gt, corp, win=WIN):
    """GT 文本在 corpus 中的存在度(滑窗命中率)。

    必须用滑窗而非"整串包含": GT 里的机构序号写作 `1)`, 而正文里是 `$^*1$`,
    fold 之后 `1同志社…` vs `同志社…` 整串比对会假报缺失(2025_1 实测 3 条)。
    滑窗对这类标点/序号差异不敏感, 只问"这些字有没有连续出现过"。
    """
    fg = GE.fold(gt)
    if not fg:
        return None, 0, 0
    if len(fg) < win:
        return (1.0 if fg in corp else 0.0), 1, 1
    wins = [fg[i:i + win] for i in range(0, len(fg) - win + 1, win // 2)]
    hit = sum(1 for w in wins if w in corp)
    return hit / float(len(wins)), hit, len(wins)


def verdict(cov):
    if cov is None:
        return "无法判定"
    if cov >= 0.8:
        return "规则未选中"
    if cov < 0.5:
        return "OCR 缺失"
    return "部分缺失"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gold", default=GOLD)
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--json", default=None)
    a = ap.parse_args()
    gold = json.load(io.open(a.gold, encoding="utf-8"))["docs"]
    rows = []
    for g in gold:
        doc = g["doc"]
        mp = os.path.join(a.out, doc, "metadata.json")
        if not os.path.isfile(mp):
            continue
        m = json.load(io.open(mp, encoding="utf-8"))
        pages = unified_pages(doc, a.out)
        corp = GE.fold("".join(pages))
        # 摘要 / 摘要英
        for fld, gk, key in (("abstract", "abstract", "abstract"),
                             ("abstract_en", "abstract_en", "abstract_en")):
            gv = g.get(gk)
            if not gv:
                continue
            pv = GE.val(m, key)
            ratio = GE.ratio(gv, pv)
            if ratio >= 0.9:
                continue
            cov, h, n = existence(gv, corp)
            rows.append({"doc": doc, "field": fld, "pred_ratio": round(ratio, 4),
                         "existence": round(cov, 4) if cov is not None else None,
                         "windows": "%d/%d" % (h, n), "verdict": verdict(cov)})
        # 机构: 用 8 字滑窗(短串, 整串包含会被序号/标点差异干扰)
        ga = [x for x in (g.get("affiliations") or []) if x]
        pa = [x for x in (m.get("affiliations") or []) if x]
        front = GE.fold("".join(pages[:3]))  # 必须 fold: existence 内部只 fold GT 侧
        for item in ga:
            fa = GE.fold(item)
            ok = any(fa in GE.fold(p) or GE.fold(p) in fa for p in pa if p)
            if ok:
                continue
            # GT 的机构序号写作 "1) " / "5) ", 正文里是上标 $^*1$/$^*5$; 先剥序号再判存在度,
            # 否则 fold 后 "5同志社…" 与 "同志社…" 的前 8 字窗必然失败, 会假报 OCR 缺失。
            item_q = re.sub(r"^\s*\d+\s*[\)\].、]\s*", "", item)
            cov, h, n = existence(item_q, front, win=8)
            rows.append({"doc": doc, "field": "affiliation", "pred_ratio": None,
                         "existence": round(cov, 4) if cov is not None else None,
                         "windows": "%d/%d" % (h, n), "verdict": verdict(cov),
                         "item": item[:60]})
    # 汇总
    summ = {}
    for r in rows:
        k = (r["field"], r["verdict"])
        summ[k] = summ.get(k, 0) + 1
    print("%-14s %-12s %3s" % ("field", "verdict", "n"))
    for (f, v), n in sorted(summ.items()):
        print("%-14s %-12s %3d" % (f, v, n))
    if a.json:
        os.makedirs(os.path.dirname(os.path.abspath(a.json)), exist_ok=True)
        io.open(a.json, "w", encoding="utf-8", newline="\n").write(
            json.dumps({"rows": rows, "summary": {"%s|%s" % k: v for k, v in summ.items()}},
                       ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
