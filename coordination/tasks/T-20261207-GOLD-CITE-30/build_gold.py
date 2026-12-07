# -*- coding: utf-8 -*-
"""T-20261207-GOLD-CITE-30: 生成 gold_cite_complete_30.json（只读产物）。

判定链：
  1) 扫描正文块（排除 in_ref 页、页眉页脚、图表题注）里 5 种体例的标记，每一次出现都留痕；
  2) 数字型标记闸：必须紧贴行文（非行首）、编号 <= 参考文献条数（refs_n>0 时）、不紧跟 図/表/式；
  3) 作者-年型：正则命中即收，但要排除 (文部科学省) 这类无年份括号；
  4) 与 eval16_gold 的 citation_spans 做归一比对，算「文本可确证率」：
        >=0.8 且 refs_n>0 → A 类（文本可信，可给完整清单）
        否则              → B 类（OCR 退化或 refs 缺失，只能给可确证部分 + 差异证据）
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
OUT = os.path.join(ROOT, "coordination", "eval", "gold_cite_complete_30.json")
SPEC = os.path.join(ROOT, "coordination", "eval", "gold_cite_spec.md")

RE_LATEX_SUP = re.compile(r"\^\{([^{}]{1,24})\}")
RE_HTML_SUP = re.compile(r"<sup>\s*([^<]{1,16}?)\s*</sup>", re.I)
RE_UNI_SUP = re.compile(u"[\u00b9\u00b2\u00b3\u2070\u2074-\u2079][\u00b9\u00b2\u00b3\u2070\u2074-\u2079,\u2044\-\u2013\uff0c]{0,11}")
RE_BRACKET = re.compile(r"\[(\d{1,3}(?:\s*[,，\-–~〜]\s*\d{1,3})*)\]")
RE_PAREN_NUM = re.compile(u"[（(]\\s*(\\d{1,3}(?:\\s*[,，\\-–~〜]\\s*\\d{1,3})*)\\s*[)）]")
RE_BARE_NUM = re.compile(u"(?<=[^\\s])[（(]?\\s?(\\d{1,3}(?:\\s*[,，\\-–~〜]\\s*\\d{1,3})+|\\d{1,3})\\s?[)）](?=[^\\d])")
RE_AY = re.compile(u"[（(]\\s*([A-Z][A-Za-z\\-\\.' ]{1,40}?(?:\\s+et\\s+al\\.?)?|[ぁ-ヶ一-鿿]{2,10}(?:\\s*ら)?)"
                   u"\\s*[,，]?\\s*((?:19|20)\\d{2}[a-z]?(?:\\s*[,，]\\s*(?:19|20)\\d{2}[a-z]?)*)\\s*[)）]")
RE_BR_YEAR = re.compile(u"(?<=[^\\s])[\\[［]\\s*((?:19|20)\\d{2}[a-z]?)\\s*[\\]］]")
RE_AFTER_EXCL = re.compile(u"(?:図|表|式|写真|Fig\\.?|Figure|Table|Eq\\.?|p\\.|pp\\.)\\s*$", re.I)
RE_GARBAGE = re.compile(u"[+*]{2,}\\d|,\\*\\*-|\\+33\\d|\\u2020")

BODY_TYPES = ("Text", "List-item")
NUM_KINDS = ("latex_sup", "html_sup", "uni_sup", "bracket", "paren_num", "bare_num")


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


SUP_MAP = {u"\u00b9": "1", u"\u00b2": "2", u"\u00b3": "3", u"\u2070": "0",
           u"\u2074": "4", u"\u2075": "5", u"\u2076": "6", u"\u2077": "7",
           u"\u2078": "8", u"\u2079": "9", u"\u2044": "/"}


def de_sup(raw):
    return "".join(SUP_MAP.get(ch, ch) for ch in raw)


def norm_key(raw):
    s = re.sub(r"</?sup>|\^|\{|\}|\$|<|>", "", de_sup(raw))
    return re.sub(r"\s+", "", s).replace("，", ",").replace("、", ",")


def nums_in(raw):
    return [int(x) for x in re.findall(r"\d{1,3}", norm_key(raw))]


def dkey(raw, kind):
    """比对用键：数字型只看编号集合（1）/（1）/^{1)}/[1] 视为同一个；作者-年看归一字符串。"""
    if kind in NUM_KINDS:
        ns = sorted(set(nums_in(raw)))
        return ",".join(str(n) for n in ns) if ns else norm_key(raw)
    return norm_key(raw).lower()


def scan(doc, zone):
    pages, pdata, meta = load(doc, zone)
    ref_pages = {p for p in pages if pdata[p].get("in_ref")}
    refs_n = len(meta.get("references") or [])
    occ = []

    def add(raw, p, uid, t, pos, kind):
        pre = t[:pos]
        inline = not re.search(r"(?:^|\n)\s*$", pre)
        occ.append({
            "raw": raw, "key": norm_key(raw), "kind": kind, "page": p + 1, "uid": uid,
            "dkey": dkey(raw, kind), "pos": pos,
            "inline": bool(inline), "nums": nums_in(raw),
            "after_excl": bool(RE_AFTER_EXCL.search(t[max(0, pos - 8):pos])),
            "ctx": re.sub(r"\s+", " ", t[max(0, pos - 18):pos + len(raw) + 18]),
        })

    garpage = 0
    sup_spans = {}
    for p in pages:
        if p in ref_pages:
            continue
        for u in pdata[p]["unified"]:
            if u["type"] not in BODY_TYPES:
                continue
            t = u["main_text"] or ""
            if not t.strip():
                continue
            if RE_GARBAGE.search(t):
                garpage += 1
            spans = []
            for m in RE_LATEX_SUP.finditer(t):
                add(m.group(0), p, u["uid"], t, m.start(), "latex_sup")
                spans.append((m.start(), m.end()))
            for m in RE_HTML_SUP.finditer(t):
                if re.match(r"^\s*[A-Za-z]\s*$", m.group(1)):
                    continue
                add(m.group(0), p, u["uid"], t, m.start(), "html_sup")
                spans.append((m.start(), m.end()))
            sup_spans[u["uid"]] = spans
            for m in RE_UNI_SUP.finditer(t):
                add(m.group(0), p, u["uid"], t, m.start(), "uni_sup")
            for m in RE_BRACKET.finditer(t):
                add(m.group(0), p, u["uid"], t, m.start(), "bracket")
            def inside(pos):
                return any(a <= pos < b for a, b in spans)
            for m in RE_PAREN_NUM.finditer(t):
                if not inside(m.start()):
                    add(m.group(0), p, u["uid"], t, m.start(), "paren_num")
            for m in RE_BARE_NUM.finditer(t):
                if not inside(m.start()):
                    add(m.group(0), p, u["uid"], t, m.start(), "bare_num")
            for m in RE_AY.finditer(t):
                add(m.group(0), p, u["uid"], t, m.start(), "author_year")
            for m in RE_BR_YEAR.finditer(t):
                add(m.group(0), p, u["uid"], t, m.start(), "br_year")
    # 同一位置可能被 paren_num/bare_num 双匹配 → 只留最具体的体例
    order = {k: i for i, k in enumerate(("latex_sup", "html_sup", "uni_sup", "bracket",
                                         "author_year", "br_year", "paren_num", "bare_num"))}
    best = {}
    for o in occ:
        kid = (o["uid"], o["pos"])
        if kid not in best or order[o["kind"]] < order[best[kid]["kind"]]:
            best[kid] = o
    occ = sorted(best.values(), key=lambda x: (x["page"], x["pos"]))
    return pages, occ, refs_n, garpage


def guess_kind(raw):
    m = re.match(u"^[（(]\s*([^)）]*)[)）]?$", raw)
    if m and (re.search(r"(?:19|20)\d{2}", m.group(1))
              or re.search(u"[^\\d\\s,，\-–~〜]", m.group(1))):
        return "author_year"
    if re.match(r"^\^\{", raw) or raw.startswith("$"):
        return "latex_sup"
    if re.match(r"^<sup>", raw, re.I):
        return "html_sup"
    if re.match(r"^[\[［]", raw):
        return "bracket"
    if re.match(u"^[（(]", raw):
        return "paren_num"
    if re.match(u"^[\u00b9\u00b2\u00b3\u2070\u2074-\u2079]", raw):
        return "uni_sup"
    return "bare_num"


def judge(occ, refs_n):
    """逐次判定：返回 (accepted, dropped)；每条带 reason。"""
    acc, drop = [], []
    for o in occ:
        r = None
        if o["after_excl"]:
            r = "紧跟 図/表/式 编号"
        elif not o["inline"]:
            r = "落在行首 → 列举编号"
        elif o["kind"] in NUM_KINDS:
            mx = max(o["nums"] or [0])
            if refs_n and mx > refs_n:
                r = "编号 %d > refs %d" % (mx, refs_n)
            elif not o["nums"]:
                r = "无编号（†/上标符号）"
        if r:
            o = dict(o, reason=r)
            drop.append(o)
        else:
            acc.append(dict(o, reason="正文内紧贴行文" + ("，编号<=%d" % refs_n if refs_n and o["kind"] in NUM_KINDS else "")))
    return acc, drop


def main():
    gold = {d["doc"]: d for d in json.load(io.open(GOLD, encoding="utf-8"))["docs"]}
    rows = list(csv.DictReader(io.open(TARGETS, encoding="utf-8-sig")))
    out = {}
    for r in rows:
        doc, zone = r["doc"].strip(), r["zone"].strip()
        pages, occ, refs_n, garpage = scan(doc, zone)
        acc, drop = judge(occ, refs_n)
        # 形态去重：同一 dkey 只留一条（首次出现页 + 代表 raw + 出现次数）
        fam = collections.OrderedDict()
        for o in acc:
            f = fam.setdefault(o["dkey"], {"key": o["dkey"], "kind": o["kind"],
                                           "raws": [], "n": 0, "first_page": o["page"],
                                           "first_uid": o["uid"], "ctx": o["ctx"]})
            f["n"] += 1
            if o["raw"] not in f["raws"]:
                f["raws"].append(o["raw"])
        gold_cs = gold.get(doc, {}).get("citation_spans") or []
        gk = collections.Counter(dkey(x, guess_kind(x)) for x in gold_cs)
        gkset = set(gk)
        fset = set(fam)
        hit = len(gkset & fset)
        cov = (hit / len(gkset)) if gkset else 0.0
        cls = "A" if (cov >= 0.8 and refs_n > 0) else "B"
        kinds = collections.Counter(f["kind"] for f in fam.values())
        out[doc] = {
            "zone": zone, "class": cls, "pages": len(pages), "strict_ok": r["strict_ok"],
            "refs_n": refs_n, "gold_n": len(gold_cs),
            "text_confirm_cov": round(cov, 3), "garbage_blocks": garpage,
            "style": sorted(kinds, key=lambda k: -kinds[k]),
            "n_occ": len(occ), "n_accept": len(acc), "n_drop": len(drop),
            "markers": [{"key": f["key"], "kind": f["kind"], "raws": f["raws"], "n": f["n"],
                         "first_page": f["first_page"], "first_uid": f["first_uid"], "ctx": f["ctx"]}
                        for f in fam.values()],
            "complete_keys": sorted(fset),
            "added_vs_gold": sorted(fset - gkset),
            "missing_vs_gold": sorted(gkset - fset),
            "gold": gold_cs,
            "gold_keys": sorted(gkset),
            "dropped_sample": [{k: o[k] for k in ("raw", "kind", "page", "uid", "ctx", "reason")}
                               for o in drop][:15],
            "notes": "",
        }
        # B 类：只陈述事实（哪些 gold 形态在文本里找不到），不做猜测；个别已核实的写进 notes
        if cls == "B":
            miss_keys = sorted(gkset - fset)
            out[doc]["unresolved_reason"] = "文本未确证 %d 个 gold 形态：%s%s" % (
                len(miss_keys), ", ".join(miss_keys[:8]), " …" if len(miss_keys) > 8 else "")
        else:
            out[doc]["unresolved_reason"] = ""
        out[doc]["asserted_complete"] = sorted(fset | gkset) if cls == "A" else sorted(gkset)
        out[doc]["assert_scope"] = ("A: 文本全量确证，可直接入 gold" if cls == "A"
                                    else "B: 只保留 gold 原文，机器新增项见 added_vs_gold（待看图确认）")
        print("%-42s %s ok=%s refs=%-3d gold=%-3d key=%-3d cov=%-5s add=%-2d miss=%-2d" % (
            doc[:42], cls, r["strict_ok"], refs_n, len(gold_cs), len(fset), "%.2f" % cov,
            len(fset - gkset), len(gkset - fset)))
    with io.open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    A = [k for k, v in out.items() if v["class"] == "A"]
    print("wrote", OUT, "| A=%d B=%d" % (len(A), len(out) - len(A)))


if __name__ == "__main__":
    main()
