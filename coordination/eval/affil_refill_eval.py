# -*- coding: utf-8 -*-
"""机构定点补全评估：只在「存量机构全部出现在首页候选里、且候选更多」时补。"""
import io
import json
import os
import re
import sys

ROOT = os.path.abspath(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
import direct_accuracy as da  # noqa: E402

_ORG = re.compile(u"大学|大学院|研究科|研究所|研究センター|研究部|学部|学科|会社|株式会社|"
                  u"病院|センター|機構|学会|出版|書店|書房| laboratory|Laboratory|University|"
                  u"Institute|College|Inc\\.?|Ltd\\.?|Corp\\.?", re.I)
_SEP = u"[，,、;；・/／]"
_TAIL = re.compile(u"[\\s,，、;；:.。]*$")


def clean(s):
    t = str(s or "").strip()
    t = re.sub(u"[（(][^）)]{0,60}[）)]", "", t)     # 去括号邮编/地址
    t = re.sub(u"〒?\\s*\\d{3}-?\\d{4}[^，,、]*", "", t)
    t = re.sub(u"\\$?\\s*\\^\\{[^}]{0,8}\\}\\s*\\$?", "", t)
    t = _TAIL.sub("", t)
    return t.strip()


def candidates(dd):
    fp = os.path.join(dd, "unified", "page_0.json")
    if not os.path.isfile(fp):
        return []
    try:
        j = json.load(io.open(fp, encoding="utf-8"))
    except Exception:
        return []
    page_h = float(j.get("h") or 1.0) or 1.0
    best = []
    for b in (j.get("unified") or []):
        t = (b.get("main_text") or "").strip()
        if not t:
            continue
        try:
            y0 = float((b.get("box") or [0, 0, 0, 0])[1])
        except Exception:
            y0 = 0.0
        if y0 / page_h > 0.45:
            continue
        for ln in t.split("\n"):
            ln = ln.strip()
            if len(ln) > 300:
                continue
            got = []
            for seg in re.split(_SEP, ln):
                c = clean(seg)
                if 6 <= len(c) <= 90 and _ORG.search(c):
                    got.append(c)
            if len(got) > len(best):
                best = got
    return best


def refill(stored, cand):
    """只补不换；dict 形态按 value 字段处理。"""
    if not cand or not stored:
        return stored
    names = [(x.get("value") if isinstance(x, dict) else x) for x in stored]
    names = [n for n in names if n]
    sf = [da.fold(n) for n in names]
    cf = [da.fold(c) for c in cand]
    if len(cand) <= len(names):
        return stored
    for s in sf:
        if not any(s in c or c in s for c in cf):
            return stored
    return cand


def evaluate():
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"), encoding="utf-8"))
    b = a = n = changed = 0
    gained, lost = [], []
    for d in gold.get("docs") or []:
        if (d.get("presence") or {}).get("机构") != "present":
            continue
        gv = d.get("affiliations")
        if not da.els(gv):
            continue
        dd = os.path.join(da.ROOTS[d["zone"]], d["doc"])
        fp = os.path.join(dd, "metadata.json")
        if not os.path.isfile(fp):
            continue
        meta = json.load(io.open(fp, encoding="utf-8"))
        old = da.val(meta, "affiliations") or []
        new = refill(old, candidates(dd))
        n += 1
        changed += 1 if new != old else 0
        bo, ao = da.same("机构", gv, old), da.same("机构", gv, new)
        b += bo
        a += ao
        if not bo and ao:
            gained.append(d["doc"])
        elif bo and not ao:
            lost.append(d["doc"])
    print("机构定点补全: 分母 %d | 正确 %d -> %d | 补全 %d 篇" % (n, b, a, changed))
    print("  由错变对 %d: %s" % (len(gained), ", ".join(gained[:8])))
    print("  由对变错 %d: %s" % (len(lost), ", ".join(lost[:8])))


if __name__ == "__main__":
    evaluate()
