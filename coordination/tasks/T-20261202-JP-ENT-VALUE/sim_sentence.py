# -*- coding: utf-8 -*-
"""模拟 2：用「当前已过守卫的实体记录」回推所在原文语句，看值级能到多少。

只用 metadata 里现存的 funding/software/datasets 记录（已是 FP 收敛后的结果），
按 location 的 (page, uid, slice) 找回归属块，取所在句/所在行，折叠去重。
这样不引入新噪声，测的是「换一个值形态」的上限。
"""
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)

from metapy import entity as E  # noqa: E402
from coordination.eval.eval_16class import fold  # noqa: E402


def block_index(base, doc, include_ref=True, types=None):
    idx = {}
    for b in E.load_body_blocks(doc, base, include_ref=include_ref, types=types):
        idx.setdefault(b["uid"], b["text"])
    return idx


def sent_of(text, slice_):
    if not slice_:
        return ""
    i = text.find(slice_)
    if i < 0:
        # 再试折叠后的定位（全角/半角差异）
        return ""
    # 句子边界：。．.!? 或换行
    starts = [0]
    for m in re.finditer(u"[。．！？!?\\n]", text):
        starts.append(m.end())
    st = max([s for s in starts if s <= i] or [0])
    ends = [m.start() for m in re.finditer(u"[。．！？!?\\n]", text[i:])]
    en = i + ends[0] + 1 if ends else len(text)
    return text[st:en].strip()


def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"),
                             encoding="utf-8"))
    res = {}
    for cls, f, kind in (("基金", "funding", "funding"), ("软件", "software", "software"),
                         ("数据集", "datasets", "dataset")):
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
            if isinstance(recs, dict):
                recs = recs.get("value") or []
            if not recs:
                continue
            bidx = block_index(base, doc, include_ref=True) if kind == "funding" else block_index(base, doc, include_ref=False)
            vals = []
            for r in recs:
                nm = r.get("name_model") or ""
                s = None
                for loc in r.get("locations") or []:
                    for seg in loc.get("segments") or []:
                        t = bidx.get(seg.get("uid"))
                        if not t:
                            continue
                        s = sent_of(t, seg.get("slice") or "") or None
                        if s:
                            break
                    if s:
                        break
                vals.append(s or nm)
            seen, uniq = set(), []
            for v in vals:
                k = fold(v)
                if k and k not in seen:
                    seen.add(k)
                    uniq.append(v)
            gs = [str(x) for x in (d.get(f + "_normalized") or d.get(f) or []) if str(x).strip()]
            ok = sorted(fold(x) for x in gs) == sorted(fold(x) for x in uniq)
            rows.append({"doc": doc, "ok": ok, "gold": gs, "vals": uniq})
        n = len(rows)
        k = sum(1 for r in rows if r["ok"])
        res[cls] = {"n": n, "ok": k, "rate": round(k / float(n), 4) if n else None, "rows": rows}
        print("%s: %d/%d = %.1f%%" % (cls, k, n, 100.0 * k / max(1, n)))
    with io.open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "sim_sentence.json"),
                 "w", encoding="utf-8") as fh:
        json.dump(res, fh, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
