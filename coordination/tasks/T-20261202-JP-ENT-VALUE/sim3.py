# -*- coding: utf-8 -*-
"""二轮模拟：把实体值从"词典命中片段"扩成"原文资助短语/资料名短语"。

基金：gold 记的是原文那句资助声明或其中的名词短语（不是机构名）。
数据集：gold 记的是资料名 + 紧跟的限定语（括号/年度/accession/の統計情報）。

本脚本只做离线模拟：读 out/ 的 metadata 与正文块，按候选规则重算值，再比 gold。
"""
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)

from coordination.eval.eval_16class import fold  # noqa: E402
from metapy import entity as E  # noqa: E402

GOLD = os.path.join(ROOT, "coordination", "eval", "eval16_gold.json")
OUT = os.path.join(ROOT, "coordination", "tasks", "T-20261202-JP-ENT-VALUE", "sim3.json")

SENT_END = u"。．.!?！？\n"
# 尾部的"助成を受けた"类动词短语（gold 多数不含）
TAIL_VERB = re.compile(
    u"(?:の|による|によって|より)?\\s*(?:助成|交付|支援|補助|援助|研究助成|受託研究費)"
    u"?(?:を|の)?\\s*(?:受け|うけ|受|され|された|得|え)?[^。]*$"
    u"|\\s*(?:was|were|is|are|has been|have been)\\s+(?:supported|funded|partially).*$",
    re.I)
# 起点左侧的引导语（gold 多数不含）
LEAD = re.compile(
    u"(?:本研究(?:の一部)?|本稿|本論文|本調査|本報|本プロジェクト|本研究課題|この研究|今回の研究)"
    u"(?:は|が|も)?[、,]?\\s*$"
    u"|(?:This (?:work|study|research|paper)|The present (?:study|work))"
    u"(?:\\s+(?:was|were|is|are|has been|have been))?"
    u"(?:\\s+(?:partially|partly|in part))?"
    u"(?:\\s+(?:supported|funded|carried out|conducted|made possible))?"
    u"(?:\\s+(?:in part))?(?:\\s+(?:by|under|with|from|through|as part of))?\\s*$",
    re.I)
BOUND_L = re.compile(u"[。．.!?！？\\n、,;；:：\\[\\]【】]")
# 名称左侧的"编号引导词"
NUM_LEAD = re.compile(u"(?:grant\\s*(?:no\\.?|number)|課題番号|研究番号|受付番号|No\\.?|#|ID\\s*(?:No\\.)?)\\s*[:：]?\\s*$", re.I)
# 值右侧可继续吸收的成分
CONT = re.compile(
    u"^(?:[\\s、,，・/／]*(?:および|及び|and|&)?[\\s]*)"
    u"(?:"
    u"[（(][^）)]{1,120}[）)]"                                   # 括号限定语
    u"|(?:JP|JST|JSPS)?[\\s]?\\d{2,3}[\\s]?[A-Z]?[\\s]?\\d{3,}"   # 课题号
    u"|[A-Z]{1,5}[\\s]?\\d{3,}(?:[\\s]?[-－][\\s]?[A-Z0-9]+)?"     # DEB-9521883 / 90AS-5.1.1
    u"|\\d{4}\\s*[~〜\\-–]\\s*\\d{4}\\s*年度?"
    u"|の(?:統計情報|データ|データベース|統計|調査結果|結果|値)"
    u"|(?:accession|Accession)\\s*(?:no\\.?|number)?\\s*[:：]?\\s*[A-Z0-9_.]+"
    u")")


def els_gold(gv):
    return [str(x) for x in (gv or []) if str(x).strip()]


def load_blocks(doc, zone):
    base = "out" if zone == "A" else os.path.join("zones", "zone_b", "out")
    return {b["uid"]: b["text"] for b in E.load_body_blocks(doc, base, include_ref=True, types=None)}


def cluster_window(text, needles, max_width=400):
    """找覆盖最多 needle 的最小窗口（避免跨段取到远处同名词）。"""
    occ = []
    for n in dict.fromkeys(needles):
        if not n:
            continue
        for m in re.finditer(re.escape(n), text):
            occ.append((m.start(), m.end(), n))
    if not occ:
        return None
    occ.sort()
    best = None
    for i, (s, _e, _n) in enumerate(occ):
        seen, hi, cnt = set(), _e, 0
        for (s2, e2, n2) in occ[i:]:
            if s2 - s > max_width:
                break
            seen.add(n2)
            hi = max(hi, e2)
        cnt = len(seen)
        key = (-cnt, hi - s)
        if best is None or key < best[0]:
            best = (key, s, hi)
    return best[1], best[2]


def extend_left(text, start):
    lim = 60
    while True:
        seg = text[max(0, start - lim):start]
        m = LEAD.search(seg)
        if m:
            return start - (len(seg) - m.start())
        m = NUM_LEAD.search(seg)
        if m:
            return start - (len(seg) - m.start())
        return start


def extend_right(text, end, mode):
    """mode: 'phrase' 吸收右侧课题号/括号；'sent' 直接吃到句末。"""
    if mode == "sent":
        m = re.compile(u"[。．.!?！？\\n]").search(text, end)
        return m.start() if m else len(text)
    pos = end
    while True:
        m = CONT.match(text[pos:pos + 160])
        if not m:
            break
        pos += m.end()
    return pos


def trim_value(s):
    s = re.sub(u"^[\\s、,:：;；\\-–—・「『（(【\\[]+", "", s or "")
    s = re.sub(u"[\\s、,:：;；\\-–—・」』）)】\\]]+$", "", s)
    return s


def build_values(recs, blocks, mode="phrase", drop_tail_verb=True):
    by_uid = {}
    for r in recs:
        for loc in r.get("locations") or []:
            for seg in loc.get("segments") or []:
                uid = seg.get("uid")
                sl = (seg.get("slice") or "").strip()
                if uid and sl:
                    by_uid.setdefault(uid, []).append(sl)
    vals = []
    for uid, needles in by_uid.items():
        t = blocks.get(uid) or ""
        if not t:
            continue
        w = cluster_window(t, needles)
        if not w:
            continue
        s, e = w
        s = extend_left(t, s)
        e = extend_right(t, e, mode)
        v = t[s:e]
        if drop_tail_verb:
            v2 = TAIL_VERB.sub("", v)
            if v2.strip():
                v = v2
        vals.append(trim_value(v))
    return [v for v in vals if v]


def main():
    gold = json.load(io.open(GOLD, encoding="utf-8"))
    res = {}
    for cls, f in (("基金", "funding"), ("数据集", "datasets")):
        rows = []
        for d in gold["docs"]:
            if (d.get("presence") or {}).get(cls) != "present":
                continue
            zone, doc = d["zone"], d["doc"]
            mp = os.path.join("out" if zone == "A" else os.path.join("zones", "zone_b", "out"),
                              doc, "metadata.json")
            if not os.path.isfile(mp):
                continue
            m = json.load(io.open(mp, encoding="utf-8"))
            recs = [r for r in (m.get(f) or []) if isinstance(r, dict)]
            if not recs:
                continue
            gv = d.get(f + "_normalized")
            if gv is None:
                gv = d.get(f)
            gvals = els_gold(gv)
            if not gvals:
                continue
            blocks = load_blocks(doc, zone)
            row = {"doc": doc, "gold": gvals, "var": {}}
            for mode in ("phrase", "sent"):
                for dtv in (True, False):
                    vs = build_values(recs, blocks, mode, dtv)
                    row["var"]["%s%s" % (mode, "" if dtv else "-raw")] = {
                        "ok": sorted(fold(x) for x in vs) == sorted(fold(x) for x in gvals),
                        "vals": vs}
            rows.append(row)
        res[cls] = rows
        n = len(rows)
        print("== %s 篇 %d" % (cls, n))
        for k in ("phrase", "phrase-raw", "sent", "sent-raw"):
            c = sum(1 for r in rows if r["var"][k]["ok"])
            print("   %-10s 值级对 %2d (%.1f%%)" % (k, c, 100.0 * c / n))
    json.dump(res, io.open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("wrote", OUT)


if __name__ == "__main__":
    main()
