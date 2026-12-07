# -*- coding: utf-8 -*-
"""非正规论文判定溯源：逐篇记录命中的判据（与 metapy/doc_quality.py:503 同序同条件）。

用法: python coordination/eval/batch_type_trace.py --date 12-04
输出: 控制台表格 + coordination/eval/batch_type_trace.json
"""
import argparse
import io
import json
import os
import re
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ROOTS = [("A", os.path.join(ROOT, "out")), ("B", os.path.join(ROOT, "zones", "zone_b", "out"))]

RE_MAG = re.compile(r"(?:コ_ヒ_ブレ_ク|コヒブレク|コーヒーブレイク|ちょっとしたエッセイ|"
                    r"編集後記|巻頭言|随筆|エッセイ|トピックス|話題|ニュース|news|News)")
RE_TOC_MARK = re.compile(r"(?:^\s*CONTENTS\b|\bCONTENTS\b|^\s*目\s*次\s*$)", re.M | re.I)
RE_TOC_MARK_1K = re.compile(r"(?:^\s*CONTENTS\b|^\s*目\s*次\s*$)", re.M | re.I)
RE_PROG_HEAD = re.compile(r"(?:学会・研究会抄録|研究発表会|プログラム|Program\b)", re.I)
RE_PROG_BODY = re.compile(r"(?:抄録|発表会|^\s*\d+[.．]\s+)", re.M)
RE_ANN_HEAD = re.compile(r"(?:応募|募集|公募|申請要領|申請方法)")
RE_ANN_BODY = re.compile(r"(?:締め?切り|応募期間|対象者|連絡先)")
RE_ANN_600 = re.compile(r"(?:応募|募集|公募)")
RE_VOLN = re.compile(r"(?:Vol\.?|vol\.?)\s*\d")
RE_CODES = re.compile(r"\b\d{2}[A-Za-z]{2,4}-\d+\b")


def val(m, k):
    v = m.get(k)
    return v.get("value") if isinstance(v, dict) else v


def pages_text(dd):
    ud = os.path.join(dd, "unified")
    out = []
    if not os.path.isdir(ud):
        return out
    names = sorted([n for n in os.listdir(ud) if re.match(r"page_\d+\.json$", n)],
                   key=lambda x: int(re.findall(r"\d+", x)[0]))
    for n in names:
        try:
            j = json.load(io.open(os.path.join(ud, n), encoding="utf-8"))
        except Exception:
            out.append("")
            continue
        bl = j.get("unified")
        out.append("\n".join(str(b.get("main_text") or "") for b in bl) if isinstance(bl, list) else "")
    return out


def raw_h1(dd):
    for fn in ("h1.txt", os.path.join("ocr", "h1.txt")):
        fp = os.path.join(dd, fn)
        if os.path.isfile(fp):
            try:
                return io.open(fp, encoding="utf-8").read().strip()
            except Exception:
                return ""
    return ""


def trace(pages, meta):
    txt = "\n".join(pages)
    first = pages[0] if pages else ""
    title = str(val(meta, "title") or "")
    head = "\n".join([title, raw_h1(pages and meta.get("_dd") or "")])
    fired = []

    if RE_TOC_MARK.search(head):
        fired.append(("toc:head_marker", RE_TOC_MARK.search(head).group(0)))
    m = RE_TOC_MARK_1K.search(first[:1200])
    if m:
        pre = first[:m.start()]
        if max((len(x) for x in pre.splitlines()), default=0) < 250:
            fired.append(("toc:first_page_marker_lt250", m.group(0)))

    if RE_PROG_HEAD.search(head) and RE_PROG_BODY.search(first):
        fired.append(("program:head+body", RE_PROG_HEAD.search(head).group(0) + " | " + RE_PROG_BODY.search(first).group(0)))
    if RE_ANN_HEAD.search(head) and RE_ANN_BODY.search(first):
        fired.append(("announcement:head+body", RE_ANN_HEAD.search(head).group(0)))
    if RE_ANN_600.search(first[:600]) and RE_ANN_BODY.search(first):
        fired.append(("announcement:first600+body", RE_ANN_600.search(first[:600]).group(0)))
    if RE_MAG.search(head) or RE_MAG.search(first[:600]):
        fired.append(("magazine:marker", (RE_MAG.search(head) or RE_MAG.search(first[:600])).group(0)))

    # toc page: Vol.N + >=3 lines ending with page number
    if RE_VOLN.search(first):
        lines = [ln.strip() for ln in first.splitlines() if ln.strip()]
        numbered = [ln for ln in lines if len(ln) >= 12 and re.search(r"\s+\d{1,3}$", ln)]
        if len(numbered) >= 3:
            fired.append(("toc:vol+numbered_lines", "Vol+N, %d 行页码" % len(numbered)))

    heads = first.count("研究奨励") + first.count("研究奖励")
    if heads >= 2 and ("年生" in first or "正員" in first):
        fired.append(("multi_abstract:award_page", "研究奨励x%d" % heads))
    if "研究部会" in first and ("複写される方へ" in first or "Notice about" in first):
        fired.append(("announcement:notice_page", "研究部会+複写"))
    if len(first.strip()) < 200 and not head.strip():
        fired.append(("cover:short_no_title", "%d 字" % len(first.strip())))
    codes = RE_CODES.findall(txt)
    if len(codes) >= 2:
        fired.append(("multi_abstract:codes", "编号 %d 个" % len(codes)))
    return fired


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default="12-04")
    ap.add_argument("--json", default=os.path.join(ROOT, "coordination", "eval", "batch_type_trace.json"))
    a = ap.parse_args()

    rows = []
    for zone, r in ROOTS:
        if not os.path.isdir(r):
            continue
        for d in sorted(os.listdir(r)):
            fp = os.path.join(r, d, "metadata.json")
            if not os.path.isfile(fp):
                continue
            if datetime.fromtimestamp(os.path.getmtime(fp)).strftime("%m-%d") != a.date:
                continue
            try:
                m = json.load(io.open(fp, encoding="utf-8"))
            except Exception:
                continue
            dt = str(val(m, "document_type") or "article")
            if dt == "article":
                continue
            dd = os.path.dirname(fp)
            pages = pages_text(dd)
            fired = trace(pages, m)
            rows.append({
                "doc": d, "zone": zone, "type": dt, "chars": len("\n".join(pages)),
                "fired": [{"crit": c, "evidence": e} for c, e in fired],
                "first_lines": [ln.strip() for ln in (pages[0] if pages else "").splitlines() if ln.strip()][:3],
                "title": str(val(m, "title") or "")[:60],
            })

    with io.open(a.json, "w", encoding="utf-8", newline="\n") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")

    print("non-article docs:", len(rows))
    by = {}
    for r in rows:
        by[r["type"]] = by.get(r["type"], 0) + 1
    print("by type:", by)
    print()
    for r in rows:
        crits = "; ".join(x["crit"] for x in r["fired"]) or "(未命中任何判据-按默认?)"
        print("%-46s %-15s %6d  %s" % (r["doc"][:46], r["type"], r["chars"], crits))
        if r["first_lines"]:
            print("      | " + " / ".join(r["first_lines"])[:150])
    print("json:", a.json)


if __name__ == "__main__":
    main()
