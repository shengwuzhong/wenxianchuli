# -*- coding: utf-8 -*-
"""只读诊断: 用当前 issue 代码重算单篇 journal, 与落盘旧值、J-STAGE 官名三方对照。

不写任何文件。用于把「out/ 存量漂移」与「当前代码仍错」分开, 否则会把已修好的
形态重复修一遍。

用法:
  python tools/jname_diag.py --docs-file disagree_docs.txt --root <语料根>
  python tools/jname_diag.py --doc 00068_bpb_43_10_43_b20-00050 --root <语料根>
"""
from __future__ import print_function

import argparse
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import metapy.issue as issue                            # noqa: E402

DICT = os.path.join(ROOT, "metapy", "data", "jstage_journals.json")


def _val(f):
    if isinstance(f, dict):
        return f.get("value")
    return f


def _fold(s):
    return re.sub(r"[\s\u3000·・,、。.()（）\[\]【】\-–—_/]+", "", (s or "")).lower()


def jstage_code(doc):
    p = doc.split("_")
    return p[1] if len(p) > 1 else ""


def build_source(doc_dir):
    """复刻 issue_doc 的来源行收集(不含任何写盘)。"""
    udir = os.path.join(doc_dir, "unified")
    if not os.path.isdir(udir):
        return None, None
    pages = sorted(int(m.group(1)) for m in
                   (re.match(r"page_(\d+)\.json$", f) for f in os.listdir(udir)) if m)
    pdata = {}
    for p in pages:
        with io.open(os.path.join(udir, "page_%d.json" % p), encoding="utf-8") as f:
            pdata[p] = json.load(f)
    source = []
    for p in pages:
        j = pdata[p]
        for u in j["unified"]:
            t = u["main_text"] or ""
            if u["type"] in issue.STRUCT_TYPES or (p == 0 and u["box"][1] < 0.12 * j["h"]):
                if u["type"] == "Page-header":
                    kind = "header"
                elif u["type"] == "Page-footer":
                    kind = "footer"
                elif p == 0 and u["box"][1] < 0.12 * j["h"]:
                    kind = "top"
                else:
                    kind = "text"
                for ln in t.split("\n"):
                    if ln.strip():
                        source.append((p, u["uid"], ln.strip(), kind))
            elif p == 0 and u["type"] == "Text":
                for ln in t.split("\n"):
                    ln = ln.strip()
                    if ln and issue._text_pub_year(ln):
                        source.append((p, u["uid"], ln, "text"))
    return source, len(pages)


def recalc(doc, root):
    doc_dir = os.path.join(root, doc)
    with io.open(os.path.join(doc_dir, "metadata.json"), encoding="utf-8") as f:
        meta = json.load(f)
    source, n_pages = build_source(doc_dir)
    if source is None:
        return None
    excluded = set()
    for k in ("title", "title_en"):
        v = _val(meta.get(k))
        if v:
            excluded.add(_fold(v))
    for a in meta.get("authors") or []:
        if a.get("name"):
            excluded.add(_fold(a["name"]))
    res = issue.extract(source, n_pages, excluded)
    for k in ("_audit", "_internal"):
        res.pop(k, None)
    return {
        "doc": doc,
        "code": jstage_code(doc),
        "old": _val(meta.get("journal")),
        "old_en": _val(meta.get("journal_en")),
        "old_src": ((meta.get("journal") or {}).get("confidence") or {}).get("source"),
        "now": res["journal"]["value"],
        "now_en": res["journal_en"]["value"],
        "cands": (res["_internal"] if "_internal" in res else {}),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=os.path.dirname(ROOT))
    ap.add_argument("--doc")
    ap.add_argument("--docs-file")
    ap.add_argument("--csv")
    args = ap.parse_args()

    docs = []
    if args.doc:
        docs = [args.doc]
    elif args.docs_file:
        with io.open(args.docs_file, encoding="utf-8") as f:
            docs = [ln.strip() for ln in f if ln.strip()]
    if not docs:
        ap.error("需要 --doc 或 --docs-file")

    dict_ = {}
    if os.path.isfile(DICT):
        with io.open(DICT, encoding="utf-8") as f:
            dict_ = json.load(f)

    rows = []
    for d in docs:
        # 两区定位
        for rel in ("out", os.path.join("zones", "zone_b", "out")):
            if os.path.isdir(os.path.join(args.root, rel, d)):
                r = recalc(d, os.path.join(args.root, rel))
                if r:
                    r["zone"] = "A" if rel == "out" else "B"
                    rows.append(r)
                break

    cats = {"已修好(现值=官名)": 0, "仍错": 0, "仍空": 0, "无官名": 0}
    for r in rows:
        off = (dict_.get(r["code"]) or {}).get("ja")
        r["off"] = off
        if not off:
            r["verdict"] = "无官名"
        elif r["now"] and _fold(r["now"]) == _fold(off):
            r["verdict"] = "已修好(现值=官名)"
        elif not r["now"]:
            r["verdict"] = "仍空"
        else:
            r["verdict"] = "仍错"
        cats[r["verdict"]] += 1

    print("诊断 %d 篇" % len(rows))
    for k, v in cats.items():
        print("  %-18s %d" % (k, v))
    print("\n仍错明细:")
    for r in rows:
        if r["verdict"] == "仍错":
            print("  %-42s %-14s 现=%-30s -> 代码=%-30s 官=%s"
                  % (r["doc"][:42], r["code"], str(r["old"])[:30], str(r["now"])[:30],
                     str(r["off"])[:22]))
    print("\n仍空明细:")
    for r in rows:
        if r["verdict"] in ("仍空",):
            print("  %-42s %-14s 旧=%-28s 官=%s"
                  % (r["doc"][:42], r["code"], str(r["old"])[:28], str(r["off"])[:22]))
    print("\n已修好但产物没更新(需回刷):")
    for r in rows:
        if r["verdict"] == "已修好(现值=官名)" and _fold(r["old"]) != _fold(r["now"]):
            print("  %-42s 旧=%-30s -> %s"
                  % (r["doc"][:42], str(r["old"])[:30], str(r["now"])[:28]))

    if args.csv:
        import csv
        with io.open(args.csv, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["zone", "doc", "code", "old", "now",
                                              "now_en", "off", "verdict"],
                               extrasaction="ignore")
            w.writeheader()
            for r in rows:
                w.writerow(r)
        print("\n明细 -> %s" % args.csv)


if __name__ == "__main__":
    main()
