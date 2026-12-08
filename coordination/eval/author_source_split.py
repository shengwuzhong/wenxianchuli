# -*- coding: utf-8 -*-
"""作者/机构来源拆分：把存量值按「OCR 抽取」与「官方回填(J-STAGE)」分开统计准确率。

依据 out/<doc>/official_fill.json 的 applied 字段（T-20261204-JP-OFFICIAL-FILL 写入）。
输出：每类在 OCR 子集 / 回填子集上的 gold 准确率，以及全库计数。
"""
import io
import json
import os
import sys

ROOT = os.path.abspath(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
import direct_accuracy as da  # noqa: E402


def applied_fields(dd):
    p = os.path.join(dd, "official_fill.json")
    if not os.path.isfile(p):
        return set()
    try:
        j = json.load(io.open(p, encoding="utf-8"))
    except Exception:
        return set()
    ap = j.get("applied") or []
    if isinstance(ap, dict):
        return set(k for k, v in ap.items() if v)
    return set(str(x) for x in ap)


def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"), encoding="utf-8"))
    stat = {}
    for cls, gfield, pfield in (("作者", "authors", "authors"), ("机构", "affiliations", "affiliations")):
        stat[cls] = {"ocr": [0, 0], "official": [0, 0], "doc_ocr": 0, "doc_official": 0}
    for d in gold.get("docs") or []:
        pres = d.get("presence") or {}
        dd = os.path.join(da.ROOTS[d["zone"]], d["doc"])
        fp = os.path.join(dd, "metadata.json")
        if not os.path.isfile(fp):
            continue
        meta = json.load(io.open(fp, encoding="utf-8"))
        ap = applied_fields(dd)
        for cls, gfield, pfield in (("作者", "authors", "authors"), ("机构", "affiliations", "affiliations")):
            if pres.get(cls) != "present":
                continue
            gv = d.get(gfield)
            if not da.els(gv):
                continue
            pv = da.val(meta, pfield)
            bucket = "official" if cls in ap else "ocr"
            stat[cls][bucket][1] += 1
            stat[cls][bucket][0] += da.same(cls, gv, pv)
            stat[cls]["doc_" + bucket] += 1
    out = {}
    for cls, s in stat.items():
        row = {}
        for bucket in ("ocr", "official"):
            ok, n = s[bucket]
            row[bucket] = {"correct": ok, "n": n, "acc": round(ok / n, 4) if n else None}
        out[cls] = row
        print("%s: OCR 子集 %d/%d = %s | 回填子集 %d/%d = %s"
              % (cls, row["ocr"]["correct"], row["ocr"]["n"],
                 ("%.1f%%" % (100 * row["ocr"]["acc"])) if row["ocr"]["acc"] is not None else "-",
                 row["official"]["correct"], row["official"]["n"],
                 ("%.1f%%" % (100 * row["official"]["acc"])) if row["official"]["acc"] is not None else "-"))
    p = os.path.join(ROOT, "coordination", "eval", "author_affil_source_split.json")
    with io.open(p, "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")
    print("written:", p)


if __name__ == "__main__":
    main()
