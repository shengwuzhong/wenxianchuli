# -*- coding: utf-8 -*-
"""摘要 FP 归因 + 三种结构信号的全库影响评估(只读, 不写 out/)。

用法: python diag_abs.py            # gold 295 上的信号表 + 全库清理量
"""
import io
import json
import os
import re
import unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
import sys
sys.path.insert(0, ROOT)
from metapy.common import ABS_HEAD_EN, KW_LINE  # noqa: E402

HEAD = re.compile(u"^(?:要\\s*旨|概\\s*要|抄\\s*録|要\\s*約|Summary|ABSTRACT|Abstract|概要|あらまし)")
BODY = re.compile(u"^(?:[1１ⅠⅡⅢⅣⅤ][\\.．、\\s]|はじめに|緒\\s*言|序\\s*論|背\\s*景|目\\s*的|方\\s*法|"
                  u"対象と|結\\s*果|考\\s*察|結\\s*論|ま\\s*と\\s*め|引\\s*用|参考文献|文\\s*献|References)")


def fold(s):
    s = unicodedata.normalize("NFKC", str(s or "")).lower()
    return re.sub(u"[\\s\u3000.,，、;；:：・·\\-—―‐–_/\\\\()\\[\\]{}<>「」『』（）【】〈〉《》*＊#＃]", "", s)


def zroot(z):
    return os.path.join(ROOT, "out" if z == "A" else os.path.join("zones", "zone_b", "out"))


def page(j, i):
    fp = os.path.join(j, "unified", "page_%d.json" % i)
    return json.load(io.open(fp, encoding="utf-8")) if os.path.isfile(fp) else None


def has_head(pages):
    for j in pages:
        if not j:
            continue
        for u in j["unified"]:
            t = (u.get("main_text") or "").strip()
            if HEAD.match(t) or ABS_HEAD_EN.match(t.split("\n")[0].strip()):
                return True
    return False


def locate(pages, a):
    probe = fold(a)[:14]
    for j in pages:
        if not j:
            continue
        for u in j["unified"]:
            if probe in fold(u.get("main_text") or ""):
                return j, u
    return None, None


def judge(base, a, mode):
    pages = [page(base, 0), page(base, 1)]
    if has_head(pages):
        return "keep"
    j0, u0 = locate(pages, a)
    if u0 is None:
        return "keep"
    below = [u for j in pages if j for u in j["unified"]
             if not (j is j0 and u["box"][1] <= u0["box"][1] + 2)]
    if mode == "kw_head_below":
        ok = any(KW_LINE.match(l.strip()) for u in below for l in (u.get("main_text") or "").split("\n")) \
            or any(u["type"] == "Section-header" and BODY.match((u.get("main_text") or "").strip()) for u in below)
        return "keep" if ok else "clear"
    if mode == "head_above":
        bad = any(u["type"] == "Section-header" and BODY.match((u.get("main_text") or "").strip())
                  and u["box"][1] < u0["box"][1] - 2 for u in j0["unified"])
        return "clear" if bad else "keep"
    return "keep"


def main():
    g = json.load(io.open(os.path.join(ROOT, "coordination/eval/eval16_gold.json"), encoding="utf-8"))
    for mode in ("kw_head_below", "head_above"):
        from collections import Counter
        c = Counter()
        for d in g["docs"]:
            base = os.path.join(zroot(d["zone"]), d["doc"])
            mp = os.path.join(base, "metadata.json")
            if not os.path.isfile(mp):
                continue
            a = (json.load(io.open(mp, encoding="utf-8")).get("abstract") or {})
            a = a.get("value") if isinstance(a, dict) else a
            if not a:
                continue
            pres = "TP" if (d.get("presence") or {}).get("摘要") == "present" else "FP"
            c[(pres, judge(base, a, mode))] += 1
        tp, fp_ = c[("TP", "keep")], c[("FP", "keep")]
        print("%-14s 保留 TP=%d FP=%d -> P=%.1f%% R=%.1f%%" % (
            mode, tp, fp_, 100.0 * tp / max(1, tp + fp_), 100.0 * tp / 218))
        tot = cl = 0
        for z in ("A", "B"):
            r = zroot(z)
            for d in sorted(os.listdir(r)):
                base = os.path.join(r, d)
                mp = os.path.join(base, "metadata.json")
                if not os.path.isfile(mp):
                    continue
                a = (json.load(io.open(mp, encoding="utf-8")).get("abstract") or {})
                a = a.get("value") if isinstance(a, dict) else a
                if not a:
                    continue
                tot += 1
                if judge(base, a, mode) == "clear":
                    cl += 1
        print("   全库: 非空 %d, 会清 %d -> %.2f%%" % (tot, cl, 100.0 * (tot - cl) / 2334))


if __name__ == "__main__":
    main()
