# -*- coding: utf-8 -*-
"""离线试验「统计资料/数据库后缀」规则对 gold 数据集存在性的影响(不写 out/)。"""
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)

SUF = re.compile(u"[『「]?([\\u4e00-\\u9fff\\u30a1-\\u30f6A-Za-z0-9・\\-ー\\s]{2,28}?"
                 u"(?:白書|年報|統計書|センサス|データベース|調査報告書|調査結果|統計データ|地形図))")
CTX = re.compile(u"統計|調査|データ|集計|出典|引用|件|値|報告書|資料")


def zroot(z):
    return os.path.join(ROOT, "out" if z == "A" else os.path.join("zones", "zone_b", "out"))


def text_of(base):
    ud = os.path.join(base, "unified")
    if not os.path.isdir(ud):
        return ""
    parts = []
    for n in sorted(os.listdir(ud)):
        if n.startswith("page_") and n.endswith(".json"):
            j = json.load(io.open(os.path.join(ud, n), encoding="utf-8"))
            for u in j["unified"]:
                if u.get("in_ref"):
                    continue
                parts.append(u.get("main_text") or "")
    return "\n".join(parts)


def fires(txt):
    for m in SUF.finditer(txt):
        seg = txt[max(0, m.start() - 40):m.end() + 40]
        if CTX.search(seg):
            return m.group(1)
    return None


def main():
    g = json.load(io.open(os.path.join(ROOT, "coordination/eval/eval16_gold.json"), encoding="utf-8"))
    tp = fp = 0
    newly = []
    for d in g["docs"]:
        base = os.path.join(zroot(d["zone"]), d["doc"])
        mp = os.path.join(base, "metadata.json")
        if not os.path.isfile(mp):
            continue
        m = json.load(io.open(mp, encoding="utf-8"))
        ds = m.get("datasets") or []
        pres = (d.get("presence") or {}).get("数据集")
        if ds:
            if pres == "present":
                tp += 1
            else:
                fp += 1
            continue
        got = fires(text_of(base))
        if got and pres == "present":
            tp += 1
            newly.append(("TP", d["doc"], got[:40]))
        elif got:
            fp += 1
            newly.append(("FP", d["doc"], got[:40]))
    print("规则后 TP=%d FP=%d P=%.1f%% (基线 78.7%%)" % (tp, fp, 100.0 * tp / max(1, tp + fp)))
    for x in newly[:20]:
        print("  ", x)


if __name__ == "__main__":
    main()
