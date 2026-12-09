# -*- coding: utf-8 -*-
"""全库英文文献复检：out/（未归档）+ archive/（已归档）+ uploads/（未处理）。

判定不只看 qc.language_of，还看元数据文本（标题/摘要/关键词/正文前 800 字）的字符构成：
  英文 = 无假名、无谚文、拉丁 >= 150 且汉字 <= 20
  疑似英文 = 拉丁占优但汉字 21~120（列出来人工确认）
默认只读；--apply-archive 才把 out/ 里的英文归档；--apply-note 才给已归档英文补备注。
"""
import argparse
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
import qc  # noqa: E402
import archive  # noqa: E402

NOTE = "（纯英文文献）"
REASON = "纯英文文献"
REC = os.path.join(ROOT, "coordination", "tasks", "T-20261209-ARCHIVE-EN")
ZONES = [("A", os.path.join(ROOT, "out")), ("B", os.path.join(ROOT, "zones", "zone_b", "out"))]


def val(m, k):
    v = (m or {}).get(k)
    return v.get("value") if isinstance(v, dict) else v


def text_of_meta(m):
    parts = []
    for k in ("title", "title_en", "abstract", "abstract_en", "keywords"):
        v = val(m, k)
        if isinstance(v, (list, tuple)):
            parts.extend(str(x) for x in v)
        elif v:
            parts.append(str(v))
    for k in ("authors", "affiliations"):
        v = val(m, k)
        if isinstance(v, list):
            parts.extend(str(x.get("name") if isinstance(x, dict) else x) for x in v)
    body = val(m, "body") or ""
    if isinstance(body, str):
        parts.append(body[:800])
    return " ".join(parts)


def script_stat(t):
    return {"kana": len(re.findall(u"[ぁ-ゖァ-ヶー]", t)),
            "hangul": len(re.findall(u"[가-힣]", t)),
            "cjk": len(re.findall(u"[\u4e00-\u9fff]", t)),
            "latin": len(re.findall(r"[A-Za-z]", t))}


def classify(m, dd=None, doc=None):
    st = script_stat(text_of_meta(m))
    ql = None
    if dd and doc:
        try:
            ql = qc.language_of(doc, dd)
        except Exception:
            ql = None
    if ql == "日文":
        return "非英文", st, ql          # qc 读的是正文页, 比元数据更可信
    if st["kana"] >= 5 or st["hangul"] >= 5:
        return "非英文", st, ql
    if st["latin"] >= 150 and st["cjk"] <= 20:
        return "英文", st, ql
    if st["latin"] >= 120 and st["cjk"] <= 120:
        return "疑似英文", st, ql
    return "非英文", st, ql


def scan_dirs():
    """返回 (out 英文, out 疑似, 已归档英文未备注, 已归档疑似)."""
    out_en, out_maybe = [], []
    for zone, root in ZONES:
        if not os.path.isdir(root):
            continue
        for d in sorted(os.listdir(root)):
            dd = os.path.join(root, d)
            fp = os.path.join(dd, "metadata.json")
            if not os.path.isfile(fp):
                continue
            try:
                m = json.load(io.open(fp, encoding="utf-8"))
            except Exception:
                continue
            lang, st, ql = classify(m, dd, d)
            if lang == "英文":
                out_en.append({"zone": zone, "doc": d, "qc": ql, **st})
            elif lang == "疑似英文":
                out_maybe.append({"zone": zone, "doc": d, "qc": ql, **st,
                                  "title": str(val(m, "title"))[:80]})
    arch_en, arch_maybe = [], []
    items = archive.load_index()["items"]
    for doc, it in items.items():
        note = it.get("note") or ""
        out_dir = os.path.join(ROOT, "archive", doc, "out")
        fp = os.path.join(out_dir, "metadata.json")
        if os.path.isfile(fp):
            try:
                m = json.load(io.open(fp, encoding="utf-8"))
            except Exception:
                m = {}
            lang, st, ql = classify(m, out_dir, doc)
        else:
            # 无 out 产物的归档（纯 PDF）：看 index 里的 title/authors
            t = " ".join([str(it.get("title") or ""), " ".join(it.get("authors") or [])])
            st = script_stat(t)
            lang = ("英文" if st["latin"] >= 40 and st["kana"] == 0 and st["hangul"] == 0
                    and st["cjk"] <= 10 else "非英文")
            ql = None
        if lang == "英文" and note != NOTE:
            arch_en.append({"doc": doc, "note": note, "reason": it.get("reason"), "qc": ql, **st})
        elif lang == "疑似英文" and note != NOTE:
            arch_maybe.append({"doc": doc, "note": note, "qc": ql, **st})
    return out_en, out_maybe, arch_en, arch_maybe


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply-archive", action="store_true")
    ap.add_argument("--apply-note", action="store_true")
    a = ap.parse_args()
    out_en, out_maybe, arch_en, arch_maybe = scan_dirs()
    print("out/ 英文 %d 篇；out/ 疑似 %d 篇" % (len(out_en), len(out_maybe)))
    print("archive/ 英文但备注不是『（纯英文文献）』%d 篇；archive/ 疑似 %d 篇"
          % (len(arch_en), len(arch_maybe)))
    for r in out_maybe[:8]:
        print("   疑似(out): %-44s cjk=%d latin=%d title=%s"
              % (r["doc"][:44], r["cjk"], r["latin"], r["title"][:36]))
    for r in arch_maybe[:8]:
        print("   疑似(arch): %-44s cjk=%d latin=%d note=%s"
              % (r["doc"][:44], r["cjk"], r["latin"], r["note"][:18]))

    rep = {"generated": __import__("datetime").datetime.now().astimezone().isoformat(timespec="seconds"),
           "out_english": out_en, "out_maybe": out_maybe,
           "archive_english_unnoted": arch_en, "archive_maybe": arch_maybe}
    with io.open(os.path.join(REC, "recheck.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(rep, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")
    print("written:", os.path.join(REC, "recheck.json"))

    if a.apply_archive and out_en:
        by_zone = {}
        for r in out_en:
            by_zone.setdefault(r["zone"], []).append(r["doc"])
        for zone, root in ZONES:
            docs = by_zone.get(zone) or []
            if not docs:
                continue
            res = archive.archive_docs(docs, note=NOTE, reason=REASON, out_root=root)
            print("  归档 %s: ok=%d skipped=%d" % (zone, len(res["ok"]), len(res["skipped"])))
    if a.apply_note and arch_en:
        idx = archive.load_index()
        for r in arch_en:
            it = idx["items"].get(r["doc"])
            if not it:
                continue
            it["note"] = NOTE
            it["reason"] = it.get("reason") or REASON
        archive.save_index(idx)
        print("  已给 %d 篇归档英文补备注" % len(arch_en))


if __name__ == "__main__":
    main()
