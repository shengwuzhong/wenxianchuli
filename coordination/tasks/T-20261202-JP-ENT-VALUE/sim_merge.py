# -*- coding: utf-8 -*-
"""模拟 5：原文 span 取值 + 同文档「被更长写法包含」去重，测三类值级上限。

去重规则（maximal-span）：同一 kind 内，若 A 的规范化形式被 B 以词/字边界包含，
且 B 更长，则丢弃 A（证据位置并入 B）。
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

_TOK = re.compile(r"[0-9a-z\u3040-\u30ff\u3400-\u9fff]+")
_CJK = re.compile(u"[\u3040-\u30ff\u3400-\u9fff]")


def norm(s):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(s or "")).lower()).strip()


def subsumed(a, b):
    """a 是否被 b 包含（a 更短，且边界完整）。"""
    na, nb = norm(a), norm(b)
    if not na or not nb or len(na) >= len(nb):
        return False
    ta, tb = _TOK.findall(na), _TOK.findall(nb)
    if ta and len(ta) <= len(tb):
        for i in range(len(tb) - len(ta) + 1):
            if tb[i:i + len(ta)] == ta:
                return True
    if len(ta) == 1 and _CJK.search(ta[0]) and ta[0] in nb:
        return True
    # ASCII 单词边界包含（SPSS ⊂ IBM SPSS Ver.18）
    if re.fullmatch(r"[0-9a-z .]+", na) and len(na) >= 2:
        if re.search(r"(?<![0-9a-z])" + re.escape(na) + r"(?![0-9a-z])", nb):
            return True
    return False


def trim_quotes(s):
    return re.sub(u"^[『「\"'（(【]+", "", (s or "").strip()).strip()


def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"),
                             encoding="utf-8"))
    out = {}
    for cls, f in (("基金", "funding"), ("软件", "software"), ("数据集", "datasets")):
        rows = []
        for d in gold.get("docs") or []:
            if (d.get("presence") or {}).get(cls) != "present":
                continue
            zone, doc = d.get("zone"), d.get("doc")
            base = os.path.join(ROOT, "out" if zone == "A" else os.path.join("zones", "zone_b", "out"))
            mp = os.path.join(base, doc, "metadata.json")
            if not os.path.isfile(mp):
                continue
            m = json.load(io.open(mp, encoding="utf-8"))
            recs = m.get(f) or []
            if not recs:
                continue
            vals = []
            for r in recs:
                sl = ""
                for loc in r.get("locations") or []:
                    for seg in loc.get("segments") or []:
                        if seg.get("slice"):
                            sl = seg["slice"]
                            break
                    if sl:
                        break
                vals.append(sl or r.get("name_model") or "")
            if cls == "数据集":
                vals = [trim_quotes(v) for v in vals]
            # maximal-span 去重
            keep = []
            for i, v in enumerate(vals):
                drop = False
                for j, w in enumerate(vals):
                    if i != j and subsumed(v, w):
                        drop = True
                        break
                if not drop:
                    keep.append(v)
            seen, uniq = set(), []
            for v in keep:
                k = fold(v)
                if k and k not in seen:
                    seen.add(k)
                    uniq.append(v)
            gs = [str(x) for x in (d.get(f + "_normalized") or d.get(f) or []) if str(x).strip()]
            ok = sorted(fold(x) for x in gs) == sorted(fold(x) for x in uniq)
            rows.append({"doc": doc, "ok": ok, "gold": gs, "vals": uniq})
        n = len(rows)
        k = sum(1 for r in rows if r["ok"])
        out[cls] = {"n": n, "ok": k, "rate": round(k / float(n), 4), "rows": rows}
        print("%s: %d/%d = %.1f%%" % (cls, k, n, 100.0 * k / max(1, n)))
    with io.open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "sim_merge.json"),
                 "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
