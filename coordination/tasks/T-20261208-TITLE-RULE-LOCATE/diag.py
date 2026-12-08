# -*- coding: utf-8 -*-
"""T-20261208-TITLE-RULE-LOCATE / diag.py

对每篇：复刻 front._pick_title 的打分循环，回答「含 gold 的那一块为什么没被选成日文题」。
只读 out/，只写本任务目录下的 diag.txt。
"""
import csv
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, ROOT)

from metapy import front as F            # noqa: E402
from metapy.common import (TITLE_ZONE, TITLE_EN_ZONE, HEAD_EXCLUDE,  # noqa: E402
                           _fold, _japanese_ratio, _hangul_ratio)

INPUT = os.path.join(ROOT, "coordination", "eval", "tasks_inputs", "title_rule_targets.csv")
OUT = os.path.join(HERE, "diag.txt")


def load_p0(doc, zone):
    base = os.path.join(ROOT, "out") if zone == "A" else os.path.join(ROOT, "zones", "zone_b", "out")
    p = os.path.join(base, doc, "unified", "page_0.json")
    if not os.path.isfile(p):
        return None
    return json.load(io.open(p, encoding="utf-8"))


def why_skip(j, u, want_japanese):
    """返回该块在 _pick_title 里被跳过的第一个原因；能参与打分则返回 None。"""
    H = float(j["h"])
    if u.get("cross_page", {}).get("role"):
        return "cross_page.role=%s" % u["cross_page"]["role"]
    if u["type"] in ("Page-header", "Page-footer", "Page-number"):
        return "type=%s" % u["type"]
    t = (u["main_text"] or "").strip()
    if not t:
        return "空块"
    if t.startswith("<") and "<table" in t:
        return "目录表格"
    t = t.split("\n")[0].strip()
    f = _fold(t)
    if not (10 <= len(f) <= 220):
        return "fold 长度 %d 越界(10-220)" % len(f)
    y1 = u["box"][1] / H
    hi = TITLE_ZONE[1] if want_japanese else TITLE_EN_ZONE[1]
    if not (TITLE_ZONE[0] <= y1 <= hi):
        return "y1=%.2f 不在标题区 %.2f-%.2f" % (y1, TITLE_ZONE[0], hi)
    hr, jr = _hangul_ratio(t), _japanese_ratio(t)
    if want_japanese:
        if jr < 0.1 or hr >= 0.3:
            return "want_japanese 但 jr=%.2f(<0.1) / hr=%.2f(>=0.3)" % (jr, hr)
    else:
        if hr > 0.35 or jr > 0.1 or re.search(u"[一-鿿々〆]", t):
            return "want_en 但含 CJK/仮名(jr=%.2f,汉字=%s)" % (
                jr, bool(re.search(u"[一-鿿々〆]", t)))
        if F.looks_like_author_line(t):
            return "want_en 但 looks_like_author_line"
        if F.is_address_line(t) or F.is_formula_line(t) or F.is_reference_line(t) \
                or F.is_contact_line(t):
            return "want_en 但 地址/公式/参考文献/联系行"
    first = t.strip()[:12]
    if HEAD_EXCLUDE.match(t.strip()) or HEAD_EXCLUDE.match(first):
        return "HEAD_EXCLUDE 命中头词"
    if u["type"] == "Section-header" and t in ((u2["main_text"] or "") for u2 in j["unified"]
                                               if u2["type"] == "Page-header"):
        return "与 Page-header 完全同文（按 running 头复写排除）"
    return None


def score_of(j, u):
    H = float(j["h"])
    t = (u["main_text"] or "").strip().split("\n")[0].strip()
    f = _fold(t)
    y1 = u["box"][1] / H
    s = 0.0
    s += 3.0 if u["type"] == "Section-header" else 1.0
    s += min(2.0, (u["box"][2] - u["box"][0]) / j["w"] * 3)
    s += 2.0 - abs(y1 - 0.20) * 4
    s += min(1.5, len(f) / 80.0)
    return s, t


def find_gold_block(j, gold):
    fg = _fold(gold)
    for probe in (fg, fg[:12], fg[:8]):
        if len(probe) < 6:
            continue
        for u in j["unified"]:
            if probe in _fold(u["main_text"] or ""):
                return u
    return None


def main():
    rows = list(csv.DictReader(io.open(INPUT, encoding="utf-8-sig")))
    buf = []
    for i, r in enumerate(rows, 1):
        doc, zone = r["doc"].strip(), r["zone"].strip()
        j = load_p0(doc, zone)
        buf.append("=" * 100)
        buf.append("[%02d] %s %s class=%s" % (i, doc, zone, r["class"]))
        buf.append("  G: " + (r["gold"] or "")[:90])
        buf.append("  P: " + (r["pred"] or "")[:90])
        if j is None:
            buf.append("  !! 无 page_0")
            continue
        jp_lead = _japanese_ratio(_fold("".join((u["main_text"] or "") for u in j["unified"]))) >= 0.05
        buf.append("  jp_lead=%s  H=%.0f W=%.0f" % (jp_lead, j["h"], j["w"]))
        for lbl, want_ja in (("JA", True), ("EN", False)):
            pick = (F._pick_title(j, True, want_japanese=True) if want_ja
                    else F._pick_title(j, False))
            if pick is None:
                buf.append("  _pick_title(%s) -> None" % lbl)
            else:
                sc, tt = score_of(j, pick)
                buf.append("  _pick_title(%s) -> %s/%s score=%.2f | %s"
                           % (lbl, pick["uid"], pick["type"], sc, tt[:80]))
        g = find_gold_block(j, r["gold"])
        if g is None:
            buf.append("  GOLD 不在 page_0")
        else:
            sc, tt = score_of(j, g)
            skip = why_skip(j, g, True)
            buf.append("  GOLD 块 %s/%s y1=%.2f kana=%.2f score=%.2f | %s"
                       % (g["uid"], g["type"], g["box"][1] / float(j["h"]),
                          _japanese_ratio(tt), sc, tt[:70]))
            buf.append("      跳过原因(按 JA 口径): %s" % (skip or "未被跳过 → 只是分数不够"))
    io.open(OUT, "w", encoding="utf-8").write("\n".join(buf) + "\n")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
