# -*- coding: utf-8 -*-
"""构建「负样本候选池」：原文疑似确无 fundng/software/datasets 的文档。

机器只能证明"OCR 文本里找不到触发词"，不能证明"原文真没有"。
因此输出的是**候选负例**，每篇附证据摘录与命中计数，供人工快速复核。
人工复核后把 verdict 改成 confirmed_negative / confirmed_positive / unclear。

用法:
    python coordination/eval/negative50/build_negative_set.py --out out --n 50 \
        --json coordination/eval/negative50/negative50.json \
        --md coordination/eval/negative50/negative50_checklist.md
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re

# 触发词：命中任一即视为"原文可能确有该实体"，排除出候选池。
PATTERNS = {
    "funding": re.compile(
        r"科研費|科学研究費|学術振興会|JSPS|KAKENHI|Grant[- ]in[- ]Aid|助成|研究助成|"
        r"研究費|補助金|奨学金|基金|国家自然科学基金|NSFC|社会科学基金|"
        r"연구비|연구과제|지원사업|학술진흥|한국연구재단|"
        r"Fundação|CNPq|FAPESP|\bANR\b|\bDFG\b|\bEPSRC\b|\bERC[- ]grant|\bHorizon 2020\b|"
        r"課題番号|課題ID|JP\d{2}[A-Z]\d{4}|\b(?:19|20)K\d{4}\b|"
        r"Grant No|Grant Number|资助|項目编号|项目编号",
        re.I),
    "software": re.compile(
        r"\bSPSS\b|\bSAS\b|\bStata\b|\bMATLAB\b|\bMathematica\b|\bPython\b|\bEViews\b|"
        r"\bAMOS\b|\bMplus\b|\bNVivo\b|\bAtlas\.ti\b|\bOrigin(?:Pro)?\b|\bImageJ\b|"
        r"\bANSYS\b|\bAbaqus\b|\bSolidWorks\b|\bAutoCAD\b|\bSketchUp\b|\bArcGIS\b|\bQGIS\b|"
        r"\bTensorFlow\b|\bPyTorch\b|\bKeras\b|\bscikit-learn\b|\bOpenCV\b|"
        r"ソフトウェア|解析ソフト|統計ソフト|소프트웨어",
        re.I),
    "datasets": re.compile(
        r"データセット|データベース|\bDBpedia\b|\bNCBI\b|\bGenBank\b|\bGEO\b|\bPDB\b|"
        r"\bKaggle\b|\bUCI\b|公開データ|オープンデータ|統計データ|調査データ|"
        r"데이터셋|데이터베이스|공공데이터|"
        r"\bdataset\b|\bdata set\b|\bcorpus\b|\bbenchmark\b",
        re.I),
}

SECTIONS = []  # 占位，保持结构简单


def _text(v):
    if isinstance(v, dict):
        v = v.get("value")
    return v if isinstance(v, str) else ""


def doc_text(meta):
    parts = [_text(meta.get("title")), _text(meta.get("abstract")), _text(meta.get("body"))]
    refs = meta.get("references") or []
    if isinstance(refs, list):
        parts.extend(_text(r) for r in refs[:40] if isinstance(r, (dict, str)))
    return "\n".join(p for p in parts if p)


def scan(text):
    hits = {}
    for key, pat in PATTERNS.items():
        found = []
        for m in pat.finditer(text):
            s = max(0, m.start() - 40)
            e = min(len(text), m.end() + 40)
            found.append({"match": m.group(0), "ctx": text[s:e].replace("\n", " ")})
            if len(found) >= 3:
                break
        hits[key] = found
    return hits


def stable_key(doc):
    return hashlib.sha1(doc.encode("utf-8")).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="out")
    ap.add_argument("--n", type=int, default=50)
    ap.add_argument("--min-body", type=int, default=3000)
    ap.add_argument("--json", default="coordination/eval/negative50/negative50.json")
    ap.add_argument("--md", default="coordination/eval/negative50/negative50_checklist.md")
    a = ap.parse_args()

    rows = []
    for doc in sorted(os.listdir(a.out)):
        fp = os.path.join(a.out, doc, "metadata.json")
        if not os.path.isfile(fp):
            continue
        try:
            meta = json.load(io.open(fp, encoding="utf-8-sig"))
        except Exception:
            continue
        body = _text(meta.get("body"))
        if len(body) < a.min_body:
            continue
        empty = all(k in meta and not meta.get(k) for k in ("funding", "software", "datasets"))
        if not empty:
            continue
        text = doc_text(meta)
        hits = scan(text)
        clean = all(not hits[k] for k in hits)
        rows.append({
            "doc": doc,
            "body_chars": len(body),
            "document_type": meta.get("document_type"),
            "hits": {k: len(v) for k, v in hits.items()},
            "evidence": {k: v for k, v in hits.items() if v},
            "clean": clean,
        })

    clean_rows = [r for r in rows if r["clean"]]
    suspects = [r for r in rows if not r["clean"]]

    # 按正文长度分层，确定性抽样
    clean_rows.sort(key=lambda r: r["body_chars"])
    n = min(a.n, len(clean_rows))
    step = max(1, len(clean_rows) // n)
    picks = clean_rows[::step][:n]
    while len(picks) < n:                      # 步长取整后补齐
        for r in clean_rows:
            if r not in picks:
                picks.append(r)
            if len(picks) >= n:
                break

    for r in picks:
        r.update({"verdict": None, "reviewed_by": None, "reviewed_at": None, "note": ""})

    os.makedirs(os.path.dirname(a.json) or ".", exist_ok=True)
    payload = {
        "purpose": "三类实体(funding/software/datasets)的负样本候选池；机器初筛，需人工复核 verdict",
        "definition": "负样本 = 原文确实没有该实体。confirmed_negative 才可计入精确率分母。",
        "generated_at": __import__("datetime").datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "sampling": {"pool_all3_absent_with_body": len(rows),
                     "pool_clean_no_trigger": len(clean_rows),
                     "pool_suspect_has_trigger": len(suspects),
                     "picked": len(picks),
                     "min_body_chars": a.min_body,
                     "method": "正文长度升序分层 + 固定步长"},
        "docs": picks,
        "suspects_excluded": [
            {"doc": r["doc"], "hits": r["hits"],
             "evidence": {k: [x["match"] for x in v] for k, v in r["evidence"].items()}}
            for r in suspects
        ],
    }
    with io.open(a.json, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1)

    lines = ["# 负样本复核清单（50 篇）", "",
             "> 机器初筛：正文/题名/摘要/参考文献里**没有任何**资助、软件、数据集触发词。",
             "> 人工只需确认一件事：原文确实没有这三类实体。确认无误把 `verdict` 改为 `confirmed_negative`。",
             "", "| # | doc | 正文字数 | 类型 | 复核 |", "| --- | --- | --- | --- | --- |"]
    for i, r in enumerate(picks, 1):
        lines.append("| %d | `%s` | %d | %s | ☐ |" % (
            i, r["doc"], r["body_chars"], r["document_type"] or "-"))
    lines += ["", "确认后在 `negative50.json` 里把对应 `verdict` 改为 `confirmed_negative`；",
              "若发现原文其实有（机器漏检），改 `confirmed_positive` 并填 `note`。"]
    with io.open(a.md, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")

    print(json.dumps({"pool_all3_absent_with_body": len(rows),
                      "pool_clean": len(clean_rows),
                      "pool_suspect": len(suspects),
                      "picked": len(picks),
                      "json": a.json, "md": a.md}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
