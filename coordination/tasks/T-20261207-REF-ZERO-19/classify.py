# -*- coding: utf-8 -*-
"""T-20261207-REF-ZERO-19: 19 篇归类（只读）。

对每篇统计：
  ref 区页 / 来源（in_ref、标题兜底、无）
  区内候选项行数（>=20 字、含年份、含著录线索）
    其中「条目头可被 _ay_head 认出」与「认不出（裸点号年份式 Name X.Y. 2006.）」各多少
  区内块数与最长块字数（判「整块粘成一条」）
  末 3 页文本密度与图片块数（判「文献在图片」）
最后按固定优先级给 verdict + 失败点。
"""
import csv
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, ROOT)

from metapy import refs as R  # noqa: E402
from metapy.common import YEAR_RE  # noqa: E402

TARGETS = os.path.join(ROOT, "coordination", "eval", "tasks_inputs", "refs_zero_targets.csv")
OUT = os.path.join(ROOT, "coordination", "eval", "ref_zero_19_review.csv")
RE_HEAD = re.compile(u"^(?:参\\s*考\\s*文\\s*[献獻]|引\\s*用\\s*文\\s*[献獻]|文\\s*[献獻]|"
                     u"References?|REFERENCES|Bibliography|Literatures?)\\s*[:：]?\\s*$")
HINT = re.compile(u"誌|學會|学会|研究所|出版|書店|書房|Press|Journal|Vol\\.|pp?\\.|頁|편|호|권|"
                  u"pp?\\s|University|Springer|Wiley|Elsevier|doi|DOI|https?://")


def load(doc, zone):
    base = os.path.join(ROOT, "out") if zone == "A" else os.path.join(ROOT, "zones", "zone_b", "out")
    d = os.path.join(base, doc)
    udir = os.path.join(d, "unified")
    pages = sorted(int(m.group(1)) for m in
                   (re.match(r"page_(\d+)\.json$", n) for n in os.listdir(udir)) if m)
    pdata = {p: json.load(io.open(os.path.join(udir, "page_%d.json" % p), encoding="utf-8")) for p in pages}
    meta = {}
    mp = os.path.join(d, "metadata.json")
    if os.path.isfile(mp):
        meta = json.load(io.open(mp, encoding="utf-8"))
    return d, pages, pdata, meta


def region(pdata, pages):
    ref = [p for p in pages if pdata[p].get("in_ref")]
    if ref:
        return ref, "in_ref"
    last = None
    for p in pages:
        for u in pdata[p]["unified"]:
            if u["type"] not in ("Section-header", "Page-header", "Text"):
                continue
            first = re.sub(u"^[#>*\\-\\s　]+", "", (u["main_text"] or "").split("\n")[0]).strip()
            if RE_HEAD.match(first):
                last = p
    if last is not None:
        return list(range(last, max(pages) + 1)), "标题兜底"
    fb = R._noheader_ref_pages(pdata, pages)
    if fb:
        return fb, "著录行兜底"
    return [], "无"


def scan_lines(texts):
    ok = bad = 0
    examples = []
    for t in texts:
        for ln in t.split("\n"):
            ln = ln.strip()
            if len(ln) < 20 or not YEAR_RE.search(ln) or not HINT.search(ln):
                continue
            if R._ay_head(ln):
                ok += 1
            else:
                bad += 1
                if len(examples) < 2:
                    examples.append(ln[:70])
    return ok, bad, examples


def main():
    rows = []
    for r in csv.DictReader(io.open(TARGETS, encoding="utf-8-sig")):
        doc, zone = r["doc"].strip(), r["zone"].strip()
        d, pages, pdata, meta = load(doc, zone)
        reg, src = region(pdata, pages)
        bl = []
        for p in reg:
            for u in pdata[p]["unified"]:
                if u["type"] in ("Text", "Footnote", "List-item"):
                    t = (u["main_text"] or "").strip()
                    if t:
                        bl.append((p, u["uid"], t))
        ok, bad, ex = scan_lines([t for _, _, t in bl])
        # 无 ref 区时，用末 3 页正文扫一遍，判「有表但没认出来」
        if not reg:
            tail = [p for p in pages][-3:]
            tt = [(p, u["uid"], (u["main_text"] or "").strip()) for p in tail for u in pdata[p]["unified"]
                  if u["type"] in ("Text", "Footnote") and (u["main_text"] or "").strip()]
            ok, bad, ex = scan_lines([t for _, _, t in tt])
        maxblk = max([len(t) for _, _, t in bl], default=0)
        tail_txt = sum(len((u["main_text"] or "").strip()) for p in pages[-2:] for u in pdata[p]["unified"])
        imgblk = sum(1 for p in pages[-2:] for u in pdata[p]["unified"]
                     if (u["type"] or "").startswith(("Image", "Figure", "Table", "Picture")))
        refs_n = len(meta.get("references") or [])

        if reg and ok + bad >= 3:
            if ok == 0 or ok * 4 < bad:
                v = "规则漏抽"
                fp = "条目头裸点号年份式(Name X.Y. 2006.)不匹配 AY_HEAD/_JA_AY_HEAD → 整块当1条 → 无编号闸拒"
            elif maxblk > 1200 and ok < 2:
                v = "规则漏抽"
                fp = "块内条目粘连(最长块 %d 字), 行内无条目头可切" % maxblk
            else:
                v = "规则漏抽"
                fp = "区内有 %d 条候选行, 切分/闸门产出 %d 条" % (ok + bad, refs_n)
        elif not reg and ok + bad >= 3:
            v = "规则漏抽"
            fp = "无文献标题且著录行兜底未触发(末3页 %d 条候选行)" % (ok + bad)
        elif not reg and tail_txt < 400:
            v = "文献在图片"
            fp = "末2页正文仅 %d 字, 图块 %d 个" % (tail_txt, imgblk)
        elif not reg:
            v = "源无文献表"
            fp = "全文无文献标题; 末3页无著录行(候选0)"
        else:
            v = "源无文献表"
            fp = "区内在场但无著录行(候选0)"
        rows.append({"doc": doc, "zone": zone, "pages": len(pages), "refs_now": refs_n,
                     "region": ";".join("p%d" % (p + 1) for p in reg), "region_src": src,
                     "cand": ok + bad, "ay_ok": ok, "ay_bad": bad, "max_block": maxblk,
                     "tail_chars": tail_txt, "img_blocks": imgblk,
                     "verdict": v, "fail_point": fp,
                     "evidence": (ex[0] if ex else "")})
    cols = ["doc", "zone", "pages", "refs_now", "region", "region_src", "cand", "ay_ok", "ay_bad",
            "max_block", "tail_chars", "img_blocks", "verdict", "fail_point", "evidence"]
    with io.open(OUT, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for x in rows:
            w.writerow(x)
    for x in rows:
        print("%-44s %-6s reg=%-10s src=%-8s cand=%-3d ay_ok=%-3d ay_bad=%-3d max=%-5d %s" % (
            x["doc"][:44], x["verdict"], x["region"][:10], x["region_src"], x["cand"], x["ay_ok"],
            x["ay_bad"], x["max_block"], x["fail_point"][:60]))
    print("wrote", OUT)


if __name__ == "__main__":
    main()
