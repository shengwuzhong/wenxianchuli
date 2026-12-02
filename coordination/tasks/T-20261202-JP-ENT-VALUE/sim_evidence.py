# -*- coding: utf-8 -*-
"""评估「粒度无关」口径下三类实体的值级上限（不改 eval，只算数）。

规则（evidence-scope）：
  文档通过 = ① 每个 gold 条目都有 pred 条目落在它内部（词边界包含或全等）
            ② 每个 pred 条目都落在某个 gold 条目内部（没有无据多产）
  别名表只用于比较：SPSS/IBM SPSS、Excel/エクセル、MATLAB/MATLAB・Simulink 等。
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

ALIAS = [
    ("spssstatistics", "spss"), ("ibmspss", "spss"), ("エクセル", "excel"),
    ("microsoftexcel", "excel"), ("adobephotoshop", "photoshop"), ("photoshop", "photoshop"),
    ("microsoftword", "word"), ("microsoftpowerpoint", "powerpoint"),
]


def nrm(s):
    f = fold(s)
    for a, b in ALIAS:
        f = f.replace(a, b)
    return f


def contains(hay, needle):
    """needle 是否在 hay 内（词/字边界完整）。"""
    if not needle or not hay:
        return False
    if needle == hay:
        return True
    if re.fullmatch(r"[0-9a-z .\-]+", needle):
        return bool(re.search(r"(?<![0-9a-z])" + re.escape(needle) + r"(?![0-9a-z])", hay))
    return needle in hay


def load_pred(zone, doc):
    rel = "out" if zone == "A" else os.path.join("zones", "zone_b", "out")
    fp = os.path.join(ROOT, rel, doc, "metadata.json")
    if not os.path.isfile(fp):
        return None
    return json.load(io.open(fp, encoding="utf-8"))


def vals(m, f):
    out = []
    for r in (m.get(f) or []):
        out.append(str(r.get("raw") or r.get("name_model") or "") if isinstance(r, dict) else str(r))
    return [x for x in out if x.strip()]


def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"),
                             encoding="utf-8"))
    res = {}
    for cls, f in (("基金", "funding"), ("软件", "software"), ("数据集", "datasets")):
        n = ok = 0
        rows = []
        for d in gold.get("docs") or []:
            if (d.get("presence") or {}).get(cls) != "present":
                continue
            m = load_pred(d.get("zone"), d.get("doc"))
            if not m:
                continue
            pv = vals(m, f)
            if not pv:
                continue
            gs = [str(x) for x in (d.get(f + "_normalized") or d.get(f) or []) if str(x).strip()]
            gp = [nrm(g) for g in gs]
            pp = [nrm(p) for p in pv]
            c1 = all(any(contains(g, p) for p in pp) for g in gp)
            c2 = all(any(contains(g, p) for g in gp) for p in pp)
            n += 1
            if c1 and c2:
                ok += 1
            else:
                rows.append({"doc": d.get("doc"), "c1": c1, "c2": c2, "gold": gs, "pred": pv})
        res[cls] = {"n": n, "ok": ok, "rate": round(ok / float(n), 4) if n else None, "rows": rows}
        print("%s evidence-scope: %d/%d = %.1f%%" % (cls, ok, n, 100.0 * ok / max(1, n)))
    with io.open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "sim_evidence.json"),
                 "w", encoding="utf-8") as fh:
        json.dump(res, fh, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
