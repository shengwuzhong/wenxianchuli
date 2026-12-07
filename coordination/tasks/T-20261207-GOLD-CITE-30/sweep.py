# -*- coding: utf-8 -*-
"""T-20261207-GOLD-CITE-30: 正文标记全量扫描 + 按体例归族 + 逐族判定（只读）。

覆盖 5 种正文标记体例：
  latex_sup   ^{11)}        html_sup  <sup>1)</sup>
  uni_sup     ¹,²           bracket   [1] / [4, 5] / [6–8]
  paren_num   （1）/(3)     bare_num  紧贴正文的 1) / 1,2)     （00173 实证）
  author_year (市川, 2004) / (Khanum et al., 1999)            br_year  著者［1999］

判定（写成可审计的规则，逐条落 reason）：
  A 行首的 paren_num/bare_num 视为列举编号，不收（文献引用几乎不落在段首）
  B 同族若存在「紧贴正文」的出现，则收该族，行首出现单独记 drop
  C 数字上界 > refs+5 视为图表/章节号，不收
  D 出现在 図/表/式/Fig/Table/p. 之后的编号不收
输出 sweep_result.json（每篇：族表、逐次出现、与 gold 的三向 diff）。
"""
import collections
import csv
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, ROOT)

TARGETS = os.path.join(ROOT, "coordination", "eval", "tasks_inputs", "gold_cite_30.csv")
GOLD = os.path.join(ROOT, "coordination", "eval", "eval16_gold.json")

RE_LATEX_SUP = re.compile(r"\^\{([^{}]{1,24})\}")
RE_HTML_SUP = re.compile(r"<sup>\s*([^<]{1,16}?)\s*</sup>", re.I)
RE_UNI_SUP = re.compile(u"[\u00b9\u00b2\u00b3\u2070\u2074-\u2079][\u00b9\u00b2\u00b3\u2070\u2074-\u2079,\u2044\-\u2013\uff0c]{0,11}")
RE_BRACKET = re.compile(r"\[(\d{1,3}(?:\s*[,，\-–~〜]\s*\d{1,3})*)\]")
RE_PAREN_NUM = re.compile(u"[（(]\\s*(\\d{1,3}(?:\\s*[,，\\-–~〜]\\s*\\d{1,3})*)\\s*[)）]")
RE_BARE_NUM = re.compile(u"(?<=[^\\s])[（(]?\\s?(\\d{1,3}(?:\\s*[,，\\-–~〜]\\s*\\d{1,3})+|\\d{1,3})\\s?[)）](?=[^\\d])")
RE_AY = re.compile(u"[（(]\\s*([A-Z][A-Za-z\\-\\.' ]{1,40}?(?:\\s+et\\s+al\\.?)?|[ぁ-ヶ一-鿿]{2,10}(?:\\s*ら)?)"
                   u"\\s*[,，]?\\s*((?:19|20)\\d{2}[a-z]?(?:\\s*[,，]\\s*(?:19|20)\\d{2}[a-z]?)*)\\s*[)）]")
RE_BR_YEAR = re.compile(u"[\\[［]\\s*((?:19|20)\\d{2}[a-z]?)\\s*[\\]］]")
RE_AFTER_EXCL = re.compile(u"(?:図|表|式|写真|Fig\\.?|Figure|Table|Eq\\.?|p\\.|pp\\.)\\s*$", re.I)

BODY_TYPES = ("Text", "List-item")
KINDS = ("latex_sup", "html_sup", "uni_sup", "bracket", "paren_num", "bare_num", "author_year", "br_year")


def load(doc, zone):
    for base in (os.path.join(ROOT, "out"), os.path.join(ROOT, "zones", "zone_b", "out")):
        d = os.path.join(base, doc)
        if os.path.isdir(os.path.join(d, "unified")):
            udir = os.path.join(d, "unified")
            pages = sorted(int(m.group(1)) for m in
                           (re.match(r"page_(\d+)\.json$", n) for n in os.listdir(udir)) if m)
            pdata = {p: json.load(io.open(os.path.join(udir, "page_%d.json" % p), encoding="utf-8")) for p in pages}
            mp = os.path.join(d, "metadata.json")
            meta = json.load(io.open(mp, encoding="utf-8")) if os.path.isfile(mp) else {}
            return pages, pdata, meta
    return [], {}, {}


def norm_key(raw):
    s = re.sub(r"</?sup>|\^|\{|\}|\$|<|>", "", raw)
    return re.sub(r"\s+", "", s).replace("，", ",").replace("、", ",")


def nums_in(raw):
    return [int(x) for x in re.findall(r"\d{1,3}", norm_key(raw)) if int(x) < 1000]


def scan(doc, zone):
    pages, pdata, meta = load(doc, zone)
    ref_pages = {p for p in pages if pdata[p].get("in_ref")}
    refs_n = len(meta.get("references") or [])
    occ = []

    def add(raw, p, uid, t, pos, kind):
        pre = t[:pos]
        line_start = (pre == "" or pre.rstrip("\n") == pre and re.search(r"(?:^|\n)\s*$", pre) is not None)
        inline = not line_start and not re.search(r"(?:^|\n)\s*$", pre)
        occ.append({
            "raw": raw, "key": norm_key(raw), "kind": kind, "page": p + 1, "uid": uid,
            "inline": bool(inline),
            "after_excl": bool(RE_AFTER_EXCL.search(t[max(0, pos - 8):pos])),
            "ctx": re.sub(r"\s+", " ", t[max(0, pos - 15):pos + len(raw) + 15]),
        })

    for p in pages:
        if p in ref_pages:
            continue
        for u in pdata[p]["unified"]:
            if u["type"] not in BODY_TYPES:
                continue
            t = u["main_text"] or ""
            if not t.strip():
                continue
            for m in RE_LATEX_SUP.finditer(t):
                add(m.group(0), p, u["uid"], t, m.start(), "latex_sup")
            for m in RE_HTML_SUP.finditer(t):
                if re.match(r"^\s*[A-Za-z]\s*$", m.group(1)):
                    continue
                add(m.group(0), p, u["uid"], t, m.start(), "html_sup")
            for m in RE_UNI_SUP.finditer(t):
                add(m.group(0), p, u["uid"], t, m.start(), "uni_sup")
            for m in RE_BRACKET.finditer(t):
                add(m.group(0), p, u["uid"], t, m.start(), "bracket")
            for m in RE_PAREN_NUM.finditer(t):
                add(m.group(0), p, u["uid"], t, m.start(), "paren_num")
            for m in RE_BARE_NUM.finditer(t):
                add(m.group(0), p, u["uid"], t, m.start(), "bare_num")
            for m in RE_AY.finditer(t):
                add(m.group(0), p, u["uid"], t, m.start(), "author_year")
            for m in RE_BR_YEAR.finditer(t):
                add(m.group(0), p, u["uid"], t, m.start(), "br_year")

    # 逐族判定
    fam = collections.OrderedDict()
    for o in occ:
        fam.setdefault((o["kind"], o["key"]), []).append(o)
    fams = []
    for (kind, key), items in fam.items():
        n_inline = sum(1 for i in items if i["inline"] and not i["after_excl"])
        mx = max(nums_in(key) or [0])
        reasons = []
        keep = True
        if kind in ("paren_num", "bare_num"):
            if n_inline == 0:
                keep = False
                reasons.append("全部落在行首 → 列举编号")
            if refs_n and mx > refs_n + 5:
                keep = False
                reasons.append("编号 %d > refs+5(%d)" % (mx, refs_n + 5))
        if all(i["after_excl"] for i in items):
            keep = False
            reasons.append("全部紧跟 図/表/式 编号")
        if keep:
            reasons.append("正文内紧贴行文 %d 次" % n_inline)
        fams.append({
            "kind": kind, "key": key, "n": len(items), "n_inline": n_inline,
            "max_num": mx, "keep": keep, "reason": "；".join(reasons),
            "first_page": items[0]["page"], "first_uid": items[0]["uid"],
            "ctx": items[0]["ctx"],
            "sample_raw": sorted({i["raw"] for i in items})[:4],
        })
    fams.sort(key=lambda x: (-x["n"], x["key"]))
    return pages, occ, fams, refs_n


def main():
    gold = {d["doc"]: d for d in json.load(io.open(GOLD, encoding="utf-8"))["docs"]}
    rows = list(csv.DictReader(io.open(TARGETS, encoding="utf-8-sig")))
    out = {}
    for r in rows:
        doc, zone = r["doc"].strip(), r["zone"].strip()
        pages, occ, fams, refs_n = scan(doc, zone)
        g = gold.get(doc, {})
        gold_cs = g.get("citation_spans") or []
        gk = collections.Counter(norm_key(x) for x in gold_cs)
        keep_keys = collections.Counter()
        for f in fams:
            if f["keep"]:
                keep_keys[f["key"]] = f["n"]
        all_keys = collections.Counter({f["key"]: f["n"] for f in fams})
        out[doc] = {
            "zone": zone, "pages": len(pages), "strict_ok": r["strict_ok"], "refs_n": refs_n,
            "gold": gold_cs, "fams": fams,
            "n_occ": len(occ),
            "keep_keys": sorted(keep_keys),
            "only_gold": sorted((gk - all_keys).elements()),
            "only_sweep": sorted((all_keys - gk).elements()),
            "keep_only_gold": sorted((gk - keep_keys).elements()),
            "keep_only_sweep": sorted((keep_keys - gk).elements()),
        }
        print("%-42s ok=%s gold=%-3d occ=%-4d fam=%-3d keep=%-3d | gold_only=%-2d sweep_only=%-2d" % (
            doc[:42], r["strict_ok"], len(gold_cs), len(occ), len(fams), len(keep_keys),
            len(out[doc]["keep_only_gold"]), len(out[doc]["keep_only_sweep"])))
    dst = os.path.join(HERE, "sweep_result.json")
    with io.open(dst, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("wrote", dst)


if __name__ == "__main__":
    main()
