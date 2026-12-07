# -*- coding: utf-8 -*-
"""T-20261207-ABS-MISSING-86: 摘要缺失归因（只读，结果写回 tasks_inputs 的副本）。

输入：tasks_inputs/abs_missing_86.csv（86 行，pred 摘要为空）
判定：
  ① gold 也没有日文摘要（gold_abs_len=0）           → 无日文摘要（非漏抽）
  ② gold 有、pred 空、abstract_en 有                → 规则漏抽·日英双摘要只取了英文
  ③ gold 有、pred 空、abstract_en 也空              → 看正文有没有日文摘要块：
        找到 → 规则漏抽（页码+块号）；没找到且有图块 → 图片里；否则 → 无摘要
输出：coordination/eval/abs_missing_86.csv（填 verdict / citable_rule / evidence）
"""
import collections
import csv
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, ROOT)

SRC = os.path.join(ROOT, "coordination", "eval", "tasks_inputs", "abs_missing_86.csv")
OUT = os.path.join(ROOT, "coordination", "eval", "abs_missing_86.csv")

RE_ABS_HEAD = re.compile(u"^\\s*[#>*\\-\\s　【\\[]*"
                         u"(?:要\\s*旨|概\\s*要|抄\\s*録|梗\\s*概|요약|초록|Abstract|ABSTRACT|SUMMARY|Summary)"
                         u"\\s*[:：\\]】]?\\s*$")
RE_JA = re.compile(u"[ぁ-ヶ一-鿿]")
RE_ABS_INLINE = re.compile(u"^\\s*[#>*\\-\\s　]*【?\\s*(?:要\\s*旨|概\\s*要|抄\\s*録|梗\\s*概)"
                           u"\\s*[】]?\\s*[:：]?\\s*")


def load(doc):
    for base in (os.path.join(ROOT, "out"), os.path.join(ROOT, "zones", "zone_b", "out")):
        d = os.path.join(base, doc)
        if os.path.isdir(os.path.join(d, "unified")):
            udir = os.path.join(d, "unified")
            pages = sorted(int(m.group(1)) for m in
                           (re.match(r"page_(\d+)\.json$", n) for n in os.listdir(udir)) if m)
            pdata = {p: json.load(io.open(os.path.join(udir, "page_%d.json" % p), encoding="utf-8")) for p in pages}
            mp = os.path.join(d, "metadata.json")
            meta = json.load(io.open(mp, encoding="utf-8")) if os.path.isfile(mp) else {}
            return pages, pdata, meta
    return [], {}, {}


def find_abs(pages, pdata):
    """在首页/次页找日文摘要：标题块 → 后续 1-3 块，或摘要头块后的块。"""
    for p in pages[:2]:
        blocks = [u for u in pdata[p]["unified"] if u["type"] in ("Text", "Section-header")]
        for i, u in enumerate(blocks):
            t = (u["main_text"] or "").strip()
            # 内联头：【要旨】…／要旨：… 后直接跟正文
            mi = RE_ABS_INLINE.match(t)
            if mi and len(t) - mi.end() >= 100:
                return p + 1, u["uid"], None, t[:60]
            if RE_ABS_HEAD.match(t):
                nxt = [b for b in blocks[i + 1:i + 3] if len((b["main_text"] or "").strip()) >= 80
                       and RE_JA.search(b["main_text"] or "")]
                if nxt:
                    return p + 1, u["uid"], nxt[0]["uid"], (nxt[0]["main_text"] or "")[:60]
                return p + 1, u["uid"], None, t[:60]
    return None


RE_AUTH_GLUE = re.compile(u"<sup>|\\^\\{|†|\\*\\d|<\s*/?\s*sup")


def find_glue(pages, pdata):
    """作者行与摘要粘连：Text 块里先出现上标/†，紧随 120+ 字日文正文。"""
    for p in pages[:2]:
        for u in pdata[p]["unified"]:
            t = (u["main_text"] or "").strip()
            if u["type"] != "Text" or len(t) < 120:
                continue
            m = RE_AUTH_GLUE.search(t)
            if not m:
                continue
            tail = t[m.end():]
            if len(tail) >= 120 and len(RE_JA.findall(tail)) > 60:
                return p + 1, u["uid"], tail[:60]
    return None


def main():
    rows = list(csv.DictReader(io.open(SRC, encoding="utf-8-sig")))
    out = []
    cnt = collections.Counter()
    for r in rows:
        doc, zone = r["doc"].strip(), r["zone"].strip()
        pages, pdata, meta = load(doc)
        a = ((meta.get("abstract") or {}).get("value") or "")
        ae = ((meta.get("abstract_en") or {}).get("value") or "")
        g = int(r["gold_abs_len"] or 0)
        hit = find_abs(pages, pdata)
        glue = find_glue(pages, pdata) if not hit else None
        npic = sum(1 for p in pages[:2] for u in pdata[p]["unified"]
                   if (u["type"] or "").startswith(("Image", "Picture", "Figure")))
        if g == 0:
            verdict = "无摘要"
            rule = ("gold.abstract=None；abstract_en 已抽到 → 字段口径问题，不是漏抽" if ae
                    else "gold.abstract=None 且 abstract_en 空")
        elif hit or glue:
            verdict = "规则漏抽"
            parts = []
            if ae:
                parts.append("abstract 空但 abstract_en 有值（日英并存只取英文）")
            if hit:
                parts.append("摘要头 p%d %s%s｜%s" % (
                    hit[0], hit[1], (" → %s" % hit[2]) if hit[2] else "", hit[3]))
            if glue:
                parts.append("作者行与摘要粘连 p%d %s｜%s" % (glue[0], glue[1], glue[2]))
            rule = "；".join(parts)
        elif npic:
            verdict = "图片里"
            rule = "首页/次页无日文摘要文本块，图块 %d 个" % npic
        else:
            verdict = "无摘要"
            rule = "首页/次页无摘要文本块、无图块（abstract_en 亦空）"
        cnt[verdict] += 1
        out.append({"doc": doc, "zone": zone, "gold_abs_len": r["gold_abs_len"], "refs": r["refs"],
                    "verdict": verdict, "citable_rule": rule,
                    "pred_abs_len": len(a), "pred_abs_en_len": len(ae),
                    "pages": len(pages), "pic_blocks": npic})

    cols = ["doc", "zone", "gold_abs_len", "refs", "verdict", "citable_rule",
            "pred_abs_len", "pred_abs_en_len", "pages", "pic_blocks"]
    with io.open(OUT, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for x in out:
            w.writerow(x)
    print("wrote", OUT, len(out))
    for k, n in cnt.most_common():
        print("  %-28s %d" % (k, n))
    # 可修样例（>=10）
    fix = [x for x in out if x["verdict"].startswith("规则漏抽")]
    print("规则漏抽可修 %d 篇，前 12 例：" % len(fix))
    for x in fix[:12]:
        print("   %-40s %s" % (x["doc"][:40], x["citable_rule"][:90]))


if __name__ == "__main__":
    main()
