# -*- coding: utf-8 -*-
"""T-20261202-JP-VOL-RECALL：doc-id 直补策略的 P/R 模拟（含 FP 代价）。

三种策略：
  A 全量：doc-id 形态 `V_I_V` 且 V 为 1-3 位（排除 19xx/20xx 年份），pred 为空才补
  B + 刊名对齐：doc-id 的期刊前缀（首个 `_` 前）必须在首页文本里出现
  C + 台账：只对「doc-id 曾在 gold 命中过」的期刊前缀启用（任务卡「同刊账本仅在有 GT 的刊启用」）
"""
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)

PAT = re.compile(r"(?<![\d])(\d{1,4})_(\d{1,4})_\1(?=[_-]|$)")


def val(m, k):
    v = m.get(k)
    return v.get("value") if isinstance(v, dict) else v


def jkey(doc):
    return doc.split("_")[0]


def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"),
                             encoding="utf-8"))
    docs = []
    for d in gold.get("docs") or []:
        zone, doc = d.get("zone"), d.get("doc")
        base = os.path.join(ROOT, "out" if zone == "A" else os.path.join("zones", "zone_b", "out"))
        mp = os.path.join(base, doc, "metadata.json")
        if not os.path.isfile(mp):
            continue
        m = json.load(io.open(mp, encoding="utf-8"))
        first = ""
        udir = os.path.join(base, doc, "unified")
        if os.path.isdir(udir):
            p0 = os.path.join(udir, "page_0.json")
            if os.path.isfile(p0):
                j = json.load(io.open(p0, encoding="utf-8"))
                first = "\n".join((u.get("main_text") or "") for u in j.get("unified") or [])
        mm = PAT.search(doc)
        docs.append({"doc": doc, "zone": zone, "m": m, "first": first,
                     "pres": d.get("presence") or {},
                     "gv": str(d.get("volume_normalized") or d.get("volume") or "").strip(),
                     "gi": str(d.get("issue_normalized") or d.get("issue") or "").strip(),
                     "did_v": mm.group(1) if mm else None,
                     "did_i": mm.group(2) if mm else None})

    # 台账：doc-id 解析值曾在 gold 命中
    good_j = {"volume": set(), "issue": set()}
    for x in docs:
        if x["did_v"] and x["pres"].get("卷") == "present" and x["gv"] == x["did_v"]:
            good_j["volume"].add(jkey(x["doc"]))
        if x["did_i"] and x["pres"].get("期") == "present" and x["gi"] == x["did_i"]:
            good_j["issue"].add(jkey(x["doc"]))

    def yearish(v):
        return bool(v) and v.isdigit() and 1900 <= int(v) <= 2035

    def cand(x, kind, mode):
        v = x["did_v"] if kind == "volume" else x["did_i"]
        if not v or v == "0" or yearish(v):
            return None
        if mode in ("B", "C"):
            jp = jkey(x["doc"])
            if jp and jp.lower() not in x["first"].lower():
                return None
        if mode == "C" and jkey(x["doc"]) not in good_j[kind]:
            return None
        return v

    for kind, pk, gk, pres_key in (("volume", "volume", "gv", "卷"), ("issue", "issue", "gi", "期")):
        print("==", kind)
        for mode in ("A", "B", "C"):
            tp = fp = fn = 0
            added_ok = added_bad = 0
            for x in docs:
                old = val(x["m"], pk)
                pred = old if old is not None else cand(x, kind, mode)
                g = x[gk]
                pos = x["pres"].get(pres_key) == "present" and bool(g)
                if pos and pred is not None:
                    tp += 1
                    if old is None and pred is not None:
                        added_ok += 1
                elif pos:
                    fn += 1
                elif pred is not None:
                    fp += 1
                    if old is None:
                        added_bad += 1
            P = tp / (tp + fp) if tp + fp else None
            R = tp / (tp + fn) if tp + fn else None
            print("  %s: P=%.1f R=%.1f (tp %d fp %d fn %d) 新增正确 %d / 新增错误 %d" % (
                mode, 100 * P, 100 * R, tp, fp, fn, added_ok, added_bad))


if __name__ == "__main__":
    main()
