# -*- coding: utf-8 -*-
"""VALUE-NORM 离线评估：形态清洗前/后 value-strict + 失配分桶（不写 out/）。

口径与 coordination/eval/eval_16class.py v3 一致：
  * 列表字段：折叠后多重集相等；
  * 关键词：两边再按分隔符/空白拆开比较（v3）；
  * value_tot = gold present 且 pred 非空。

分桶（作者/参考文献/机构）：
  形态可修   —— 清洗后相等（base 不等）
  内容或召回 —— 清洗后 gold 有元素在 pred 里找不到（漏）或 pred 多出内容（多抽）
  gold表示差异 —— 元素表只差切分/连接方式（去分隔符后整串相等），不是抽取错

用法: python coordination/tasks/T-20261202-JP-VALUE-NORM/measure_values.py
"""
import io
import json
import os
import re
import sys
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, ROOT)
from metapy.valuenorm import apply_values  # noqa: E402

PUNCT = re.compile(u"[\\s\u3000.,;:!?，。；：！？、·・\\-—―‐–_/\\\\()\\[\\]{}<>「」『』（）【】〈〉《》"
                   u"“”\"'’‘*＊#＃]+")
KW_SPLIT = re.compile(u"[，,、;；・/／\\s]+")


def fold(s):
    return PUNCT.sub("", unicodedata.normalize("NFKC", str(s or "")).lower())


def els(xs):
    out = []
    for x in (xs or []):
        if isinstance(x, dict):
            out.append(str(x.get("raw") or x.get("title") or x.get("name") or ""))
        else:
            out.append(str(x))
    return [y for y in out if y.strip()]


def kw_tokens(xs):
    out = []
    for x in (xs or []):
        s = x if not isinstance(x, dict) else (x.get("text") or x.get("name") or "")
        for part in KW_SPLIT.split(str(s)):
            f = fold(part)
            if f:
                out.append(f)
    return sorted(out)


def values(m):
    return {
        "机构": els(m.get("affiliations")),
        "作者": [(a.get("name") if isinstance(a, dict) else a) for a in (m.get("authors") or [])
                if (a.get("name") if isinstance(a, dict) else a)],
        "关键词": els(m.get("keywords")),
        "参考文献": els(m.get("references")),
    }


def ok(cls, gv, pv):
    if cls == "关键词":
        return kw_tokens(gv) == kw_tokens(pv)
    return sorted(fold(x) for x in gv) == sorted(fold(x) for x in pv)


def bucket(cls, gv, pv):
    g = [fold(x) for x in gv]
    p = [fold(x) for x in pv]
    sg, sp = set(g), set(p)
    if sg == sp or "".join(sorted(g)) == "".join(sorted(p)):
        return "gold表示差异"
    if sg - sp and sp - sg:
        return "内容或召回"
    if sg - sp:
        return "内容或召回"
    return "内容或召回"


def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination/eval/eval16_gold.json"), encoding="utf-8"))
    rows = []
    for cls in ("机构", "作者", "关键词", "参考文献"):
        tot = base = new = 0
        cats = {}
        samples = []
        for d in gold.get("docs") or []:
            if (d.get("presence") or {}).get(cls) != "present":
                continue
            rel = "out" if d["zone"] == "A" else os.path.join("zones", "zone_b", "out")
            fp = os.path.join(ROOT, rel, d["doc"], "metadata.json")
            if not os.path.isfile(fp):
                continue
            m = json.load(io.open(fp, encoding="utf-8-sig"))
            pv = values(m)[cls]
            if not pv:
                continue
            tot += 1
            gv = els(d.get("affiliations" if cls == "机构" else
                          "authors" if cls == "作者" else
                          "keywords" if cls == "关键词" else "references"))
            if cls == "作者":
                gv = [str(x) for x in (d.get("authors") or [])]
            base_ok = ok(cls, gv, pv)
            if base_ok:
                base += 1
            m2, changed = apply_values(m)
            pv2 = values(m2)[cls]
            new_ok = bool(pv2) and ok(cls, gv, pv2)
            if new_ok:
                new += 1
            if not new_ok:
                b = bucket(cls, gv, pv2)
                cats[b] = cats.get(b, 0) + 1
                if len(samples) < 6:
                    samples.append({"doc": d["doc"], "bucket": b,
                                    "gold": gv[:6], "pred": pv2[:6],
                                    "changed": changed})
        rows.append({"cls": cls, "value_tot": tot,
                     "base_ok": base, "base_rate": round(base / tot * 100, 1),
                     "new_ok": new, "new_rate": round(new / tot * 100, 1),
                     "delta_pp": round((new - base) / tot * 100, 1),
                     "buckets": cats, "samples": samples})

    out = os.path.join(HERE, "measure_values.json")
    with io.open(out, "w", encoding="utf-8") as f:
        json.dump({"rows": rows}, f, ensure_ascii=False, indent=1)
    for r in rows:
        print("%-5s tot=%-4d base=%3d(%5.1f%%) -> new=%3d(%5.1f%%)  %+5.1fpp  buckets=%s" % (
            r["cls"], r["value_tot"], r["base_ok"], r["base_rate"], r["new_ok"], r["new_rate"],
            r["delta_pp"], r["buckets"]))
    print("written", out)


if __name__ == "__main__":
    main()
