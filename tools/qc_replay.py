# -*- coding: utf-8 -*-
"""A 版全库 QC 重放（只读）。

用法:
  python tools/qc_replay.py --zone all --out coordination/eval/qc_replay_20261204.json
  python tools/qc_replay.py --archive --out coordination/eval/qc_replay_archive_20261204.json

不写 out/、不改 metadata；只输出一份 JSON 供复核，并打印级别/类型汇总。
"""
import argparse
import collections
import io
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import qc  # noqa: E402


def load_history(fp):
    """doc -> 最后一条运行记录。"""
    out = {}
    if not os.path.isfile(fp):
        return out
    with io.open(fp, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            doc = rec.get("doc")
            if doc:
                out[doc] = rec
    return out


def scan_zone(tag, out_root, ner_root, history):
    rows = []
    docs = sorted(d for d in os.listdir(out_root)
                  if os.path.isdir(os.path.join(out_root, d)))
    for i, doc in enumerate(docs, 1):
        if i % 100 == 0:
            sys.stderr.write("[%s] %d/%d\n" % (tag, i, len(docs)))
            sys.stderr.flush()
        dd = os.path.join(out_root, doc)
        if not os.path.isfile(os.path.join(dd, "metadata.json")):
            rows.append({"zone": tag, "doc": doc, "level": "no_meta",
                         "label": "无 metadata", "issues": ["无 metadata.json"]})
            continue
        r = qc.qc_of(doc, out_dir=out_root, ner_root=ner_root,
                     run_state=history.get(doc))
        rows.append({
            "zone": tag, "doc": doc, "level": r.get("level") or "",
            "label": r.get("label") or "", "issues": r.get("issues") or [],
            "doc_class": r.get("doc_class") or "article",
            "type_special": bool(r.get("type_special")),
            "presence": r.get("presence") or {},
            "integrity": r.get("integrity") or {},
            "auto_note": r.get("auto_note") or "",
            "language": r.get("language") or "",
        })
    return rows


def scan_archive(index_fp, history, ner_root, tag):
    rows = []
    if not os.path.isfile(index_fp):
        return rows
    with io.open(index_fp, encoding="utf-8") as fh:
        idx = json.load(fh)
    items = idx.get("items") or {}
    for doc, it in sorted(items.items()):
        if not it.get("has_out"):
            continue
        dd = os.path.join(os.path.dirname(index_fp), doc, "out")
        if not os.path.isfile(os.path.join(dd, "metadata.json")):
            rows.append({"zone": tag, "doc": doc, "level": "no_meta",
                         "label": "无 metadata", "issues": ["无 metadata.json"]})
            continue
        r = qc.qc_of_dir(dd, doc=doc, ner_root=ner_root,
                         run_state=history.get(doc))
        rows.append({
            "zone": tag, "doc": doc, "level": r.get("level") or "",
            "label": r.get("label") or "", "issues": r.get("issues") or [],
            "doc_class": r.get("doc_class") or "article",
            "type_special": bool(r.get("type_special")),
            "presence": r.get("presence") or {},
            "integrity": r.get("integrity") or {},
            "auto_note": r.get("auto_note") or "",
            "language": r.get("language") or "",
            "archived_qc_level": it.get("qc_level") or "",
            "archived_note": it.get("note") or "",
        })
    return rows


def summarize(rows):
    levels = collections.Counter(r["level"] or "pass" for r in rows)
    classes = collections.Counter(r.get("doc_class") or "article" for r in rows)
    nonreg = [r for r in rows if r["level"] == "nonregular"]
    special = [r for r in rows if r.get("type_special")]
    bad = [r for r in rows if r["level"] == "bad"]
    warn = [r for r in rows if r["level"] == "warn"]
    return {
        "n": len(rows), "levels": dict(levels), "classes": dict(classes),
        "type_special": len(special), "bad": len(bad), "warn": len(warn),
        # B 版指标；nonregular 仅用于确认旧档已归零
        "nonregular": len(nonreg),
        "article_type_special": sum(1 for r in special if r.get("doc_class") == "article"),
        "article_nonregular": sum(1 for r in nonreg if r.get("doc_class") == "article"),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--zone", choices=("A", "B", "all"), default="all")
    ap.add_argument("--archive", action="store_true")
    ap.add_argument("--out", default=os.path.join(tempfile.gettempdir(),
                                                  "qc_replay_20261204.json"))
    a = ap.parse_args()

    hist_a = load_history(os.path.join(ROOT, "gui_runs.jsonl"))
    hist_b = load_history(os.path.join(ROOT, "zones", "zone_b", "gui_runs.jsonl"))
    rows = []

    def _dump(path, part):
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with io.open(path, "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"summary": summarize(part), "rows": part}, fh,
                      ensure_ascii=False, indent=1)
            fh.write("\n")

    if a.archive:
        part = scan_archive(os.path.join(ROOT, "archive", "index.json"), hist_a,
                            os.path.join(ROOT, "out_llm_trial"), "ARCH-A")
        rows += part
        _dump(a.out + ".ARCH-A", part)
        part = scan_archive(os.path.join(ROOT, "zones", "zone_b", "archive", "index.json"),
                            hist_b, os.path.join(ROOT, "zones", "zone_b", "out_llm_trial"),
                            "ARCH-B")
        rows += part
        _dump(a.out + ".ARCH-B", part)
    else:
        if a.zone in ("A", "all"):
            part = scan_zone("A", os.path.join(ROOT, "out"),
                             os.path.join(ROOT, "out_llm_trial"), hist_a)
            rows += part
            _dump(a.out + ".A", part)
        if a.zone in ("B", "all"):
            part = scan_zone("B", os.path.join(ROOT, "zones", "zone_b", "out"),
                             os.path.join(ROOT, "zones", "zone_b", "out_llm_trial"), hist_b)
            rows += part
            _dump(a.out + ".B", part)

    summary = summarize(rows)
    _dump(a.out, rows)
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    print("rows:", len(rows), "->", a.out)


if __name__ == "__main__":
    main()
