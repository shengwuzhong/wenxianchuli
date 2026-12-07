# -*- coding: utf-8 -*-
"""T-20261207-REF-ZERO-19: 19 篇 references=0 逐篇诊断（只读，不改产物）。

对每篇输出：
  pages 总页数 / 正文块数 / 末页文本长度
  全文里所有疑似文献标题行（含页码、块类型、原文）
  标题行之后的「著录行」计数（编号型 / 作者-年型）
  refs.py 抽取结果条数
  in_ref 页标分布
最后落 CSV，供人工判定：源无文献表 / 文献在图片 / 规则漏抽。
"""
import csv
import io
import json
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
TARGETS = os.path.join(ROOT, "coordination", "eval", "tasks_inputs", "refs_zero_targets.csv")
OUT_CSV = os.path.join(ROOT, "coordination", "eval", "ref_zero_19_review.csv")

RE_HEAD = re.compile(
    r"^\s*(?:\d+\s*[\.\)]\s*)?[\[【（(]?\s*"
    r"(参考文献|引用文献|參考文獻|主要文献|参考資料|引用・参考文献|文献|References?|REFERENCES|"
    r"Bibliography|BIBLIOGRAPHY|Literature Cited|LITERATURE CITED|References and Notes)"
    r"\s*[\]】）)]?\s*$",
    re.I,
)
# 允许标题行带前后缀（如 “5. 参考文献”“参考文献 References”）
RE_HEAD_LOOSE = re.compile(
    r"(参考文献|引用文献|參考文獻|主要文献|参考資料|文献一覧|References|Bibliography|Literature\s+Cited)", re.I
)
RE_NUM_ENTRY = re.compile(r"^\s*(?:[\[（(]?\d{1,3}[\]）)]|\d{1,3}\.)\s*\S")
RE_YEAR = re.compile(r"(19|20)\d{2}[a-z]?[\)\]\.、,，]?")


def load_pages(doc):
    udir = os.path.join(ROOT, "out", doc, "unified")
    if not os.path.isdir(udir):
        udir = os.path.join(ROOT, "zones", "zone_b", "out", doc, "unified")
    pages = []
    for name in os.listdir(udir):
        m = re.match(r"page_(\d+)\.json$", name)
        if not m:
            continue
        with io.open(os.path.join(udir, name), encoding="utf-8") as f:
            d = json.load(f)
        blocks = []
        for b in d.get("unified") or []:
            t = (b.get("main_text") or "").strip()
            blocks.append((b.get("page"), b.get("type"), t))
        pages.append({"page": int(m.group(1)), "in_ref": d.get("in_ref"), "blocks": blocks})
    pages.sort(key=lambda x: x["page"])
    return pages


def load_meta(doc):
    for base in (os.path.join(ROOT, "out", doc), os.path.join(ROOT, "zones", "zone_b", "out", doc)):
        p = os.path.join(base, "metadata.json")
        if os.path.isfile(p):
            with io.open(p, encoding="utf-8") as f:
                return json.load(f), base
    return None, None


def analyze(doc, zone):
    meta, base = load_meta(doc)
    if meta is None:
        return {"doc": doc, "zone": zone, "verdict_hint": "产物缺失"}
    pages = load_pages(doc)
    rows = []
    for pg in pages:
        for (pno, typ, txt) in pg["blocks"]:
            if txt:
                rows.append((pg["page"], typ, txt))
    n_blocks = len(rows)
    total_chars = sum(len(t) for _, _, t in rows)
    last_page = pages[-1]["page"] if pages else -1
    last_text = " / ".join(t for (p, _, t) in rows if p == last_page + 1)[:300]
    in_ref = [(pg["page"] + 1, pg["in_ref"]) for pg in pages if pg["in_ref"]]

    heads = []
    for i, (pno, typ, txt) in enumerate(rows):
        flat = txt.replace("\n", " ").strip()
        if len(flat) > 40:
            continue
        if RE_HEAD.match(flat) or (RE_HEAD_LOOSE.search(flat) and len(flat) <= 24):
            heads.append((i, pno, typ, flat))

    # 标题行之后的著录行计数（取第一个命中位置）
    entry_num = entry_year = 0
    after_preview = ""
    if heads:
        i0, p0, _, h = heads[0]
        tail = rows[i0 + 1: i0 + 200]
        entry_num = sum(1 for _, _, t in tail if RE_NUM_ENTRY.match(t))
        entry_year = sum(1 for _, _, t in tail if RE_YEAR.search(t))
        after_preview = " | ".join(t.replace("\n", " ")[:70] for _, _, t in tail[:4])

    refs = meta.get("references") or []
    refs_n = len(refs)
    types = {}
    for _, typ, _ in rows:
        typ = (typ or "").split("-")[0]
        types[typ] = types.get(typ, 0) + 1
    img_blocks = sum(v for k, v in types.items() if k in ("Image", "Figure", "Table"))

    # 末两页文本密度（判「文献在图片」）
    tail_chars = sum(len(t) for (p, _, t) in rows if p >= last_page)
    hint = []
    if heads and entry_num + entry_year >= 5:
        hint.append("规则漏抽")
    elif not heads and tail_chars < 120:
        hint.append("源无文献表/整页图片")
    elif not heads:
        hint.append("无文献标题(可能无表)")
    else:
        hint.append("标题在但著录行少")
    return {
        "doc": doc,
        "zone": zone,
        "pages": last_page + 1,
        "blocks": n_blocks,
        "chars": total_chars,
        "tail_chars": tail_chars,
        "img_blocks": img_blocks,
        "refs_n": refs_n,
        "in_ref_pages": ";".join(f"p{p}:{v}" for p, v in in_ref) or "",
        "head_count": len(heads),
        "head_page": heads[0][1] + 1 if heads else "",
        "head_text": heads[0][3] if heads else "",
        "entries_num": entry_num,
        "entries_year": entry_year,
        "after_preview": after_preview,
        "verdict_hint": "/".join(hint),
        "out_dir": os.path.relpath(base, ROOT),
    }


def main():
    with io.open(TARGETS, encoding="utf-8-sig") as f:
        targets = list(csv.DictReader(f))
    results = [analyze(r["doc"].strip(), r["zone"].strip()) for r in targets]
    cols = ["doc", "zone", "pages", "blocks", "chars", "tail_chars", "img_blocks", "refs_n",
            "in_ref_pages", "head_count", "head_page", "head_text", "entries_num",
            "entries_year", "verdict_hint", "after_preview", "out_dir"]
    with io.open(OUT_CSV, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in results:
            w.writerow({k: r.get(k, "") for k in cols})
    print("wrote", OUT_CSV, len(results))
    for r in results:
        print("%-46s p=%-3s refs=%-2s head=%-2s(%s) num=%-3s yr=%-3s tail=%-5s hint=%s" % (
            r["doc"][:46], r.get("pages"), r.get("refs_n"), r.get("head_count"),
            r.get("head_text", "")[:14], r.get("entries_num"), r.get("entries_year"),
            r.get("tail_chars"), r.get("verdict_hint")))


if __name__ == "__main__":
    sys.exit(main())
