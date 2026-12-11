# -*- coding: utf-8 -*-
"""引文召回缺口分类（T-20261211-CITE-RECALL）。

对每篇：gold v2 标记集合 − pred 标记集合 = 漏抽；对每个漏抽标记，在原文里找它的**实际形态**
（`^{n)}` / `<sup>n)</sup>` / `n)` / `[n]` / 作者-年），归类统计，指导规则优先改哪一类。

用法: python analyze_miss.py
产物: coordination/eval/cite_miss_report.json / .md
"""
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
import direct_accuracy as da  # noqa: E402

GOLD = os.path.join(ROOT, "coordination", "eval", "eval16_gold_cite_v2.json")
OUT_JSON = os.path.join(ROOT, "coordination", "eval", "cite_miss_report.json")
OUT_MD = os.path.join(ROOT, "coordination", "eval", "cite_miss_report.md")

FORMS = [
    ("latex_sup", re.compile(r"(?:\$[ ]?)?\^\{(\d{1,3})[^}]*\}(?:[ ]?\$)?"), None),
    ("html_sup", re.compile(r"<sup[^>]{0,40}>\s*[\(（]?\s*(\d{1,3})"), None),
    ("paren", re.compile(r"(?<![\d])(\d{1,3})\s*[\)）]"), None),
    ("bracket", re.compile(r"\[(\d{1,3})(?:[,\-–]\d{1,3})*\]"), None),
    ("ayear", re.compile(u"[（(]([A-Za-z一-龯ぁ-ゖァ-ヶ・\\s\\.\\-]{2,40}?)[,，]\\s*((?:19|20)\\d{2})[）)]"), None),
]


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
        for u in j.get("unified") or []:
            t = (u.get("main_text") or "").strip()
            if t:
                parts.append(t)
    return "\n".join(parts)


def main():
    gold = json.load(io.open(GOLD, encoding="utf-8"))
    agg, rows = {}, []
    for d in gold.get("docs") or []:
        if (d.get("presence") or {}).get("引文句") != "present":
            continue
        gs = da.els(d.get("citation_spans"))
        if not gs:
            continue
        dd = os.path.join(da.ROOTS[d["zone"]], d["doc"])
        try:
            m = json.load(io.open(os.path.join(dd, "metadata.json"), encoding="utf-8"))
        except Exception:
            continue
        gn, gy = da.cite_marks(gs)
        pn, py = da.cite_marks(da.val(m, "citation_spans"))
        gset, pset = gn | gy, pn | py
        miss = gset - pset
        if not miss:
            continue
        txt = doc_text(dd)
        hits = {k: 0 for k, _r, _ in FORMS}
        samples = {}
        for v in sorted(miss):
            found = None
            for kind, rx, _ in FORMS:
                for mm in rx.finditer(txt):
                    if str(v) in mm.groups():
                        found = kind
                        if kind not in samples:
                            samples[kind] = (v, txt[max(0, mm.start() - 30):mm.end() + 30].replace("\n", " "))
                        break
                if found:
                    break
            if found is None:
                found = "unknown"
                hits.setdefault(found, 0)
            hits[found] = hits.get(found, 0) + 1
            agg[found] = agg.get(found, 0) + 1
        rows.append({"doc": d["doc"], "zone": d["zone"], "gold_n": len(gset),
                     "pred_n": len(pset), "miss_n": len(miss), "forms": hits,
                     "samples": {k: list(v) for k, v in samples.items()}})
    total = sum(agg.values())
    rep = {"total_missed": total, "by_form": dict(sorted(agg.items(), key=lambda x: -x[1])),
           "docs": len(rows), "rows": rows}
    with io.open(OUT_JSON, "w", encoding="utf-8", newline="\n") as f:
        json.dump(rep, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")
    with io.open(OUT_MD, "w", encoding="utf-8", newline="\n") as f:
        f.write("# 引文漏抽形态分布\n\n")
        f.write("漏抽标记合计 **%d**，涉及 **%d** 篇。\n\n" % (total, len(rows)))
        f.write("| 形态 | 漏抽数 | 占比 | 样例 |\n|---|---:|---:|---|\n")
        for k, v in rep["by_form"].items():
            f.write("| %s | %d | %.0f%% |  |\n" % (k, v, 100.0 * v / max(1, total)))
        f.write("\n## 逐篇（前 20）\n\n| doc | gold | pred | 漏 | 形态分布 |\n|---|---:|---:|---:|---|\n")
        for r in sorted(rows, key=lambda x: -x["miss_n"])[:20]:
            f.write("| %s | %d | %d | %d | %s |\n"
                    % (r["doc"], r["gold_n"], r["pred_n"], r["miss_n"],
                       ", ".join("%s:%d" % (k, v) for k, v in r["forms"].items() if v)))
    print("漏抽合计 %d（%d 篇）" % (total, len(rows)))
    for k, v in rep["by_form"].items():
        print("  %-10s %4d (%.0f%%)" % (k, v, 100.0 * v / max(1, total)))
    print("written:", OUT_MD)


if __name__ == "__main__":
    main()
