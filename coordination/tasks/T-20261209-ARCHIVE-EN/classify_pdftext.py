# -*- coding: utf-8 -*-
"""对文本流不可解的 PDF 用 pypdfium2 抽前 3 页文本判语种，纯英文的归档。

默认 dry-run；--apply 才归档。备注统一「（纯英文文献）」。
"""
import argparse
import io
import json
import os
import re
import sys
import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
import archive  # noqa: E402
import pypdfium2 as pdfium  # noqa: E402

NOTE = "（纯英文文献）"
REASON = "纯英文文献"
REC = os.path.join(ROOT, "coordination", "tasks", "T-20261209-ARCHIVE-EN")


def text_of(fp, pages=3):
    try:
        pdf = pdfium.PdfDocument(fp)
    except Exception as ex:
        return "", str(ex)
    parts = []
    for i in range(min(pages, len(pdf))):
        try:
            parts.append(pdf[i].get_textpage().get_text_range())
        except Exception:
            pass
    try:
        pdf.close()
    except Exception:
        pass
    return " ".join(parts), None


def classify(t):
    kana = len(re.findall(u"[ぁ-ゖァ-ヶー]", t))
    hangul = len(re.findall(u"[가-힣]", t))
    cjk = len(re.findall(u"[\u4e00-\u9fff]", t))
    alpha = len(re.findall(r"[A-Za-z]", t))
    if not t.strip():
        return "无文本(扫描件)", {}
    if len(t.strip()) < 400:
        return "文本过短(封面/扫描)", {}
    stat = {"kana": kana, "hangul": hangul, "cjk": cjk, "alpha": alpha}
    if kana >= 20:
        return "日文", stat
    if hangul >= 20:
        return "韩文", stat
    if cjk >= 50:
        return "中文", stat
    if alpha >= 100 and alpha > 3 * max(1, cjk):
        return "英文", stat
    return "未知", stat


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    cand = json.load(io.open(os.path.join(REC, "candidates.json"), encoding="utf-8"))
    docs = [x["doc"] for x in cand["unprocessed_other"]]
    rows = []
    for doc in docs:
        fp = os.path.join(ROOT, "uploads", doc + ".pdf")
        if not os.path.isfile(fp):
            rows.append({"doc": doc, "lang": "缺文件"})
            continue
        t, err = text_of(fp)
        lang, stat = classify(t)
        rows.append({"doc": doc, "lang": lang, "chars": len(t), **stat})
        print("  %-52s %-14s chars=%-6d %s" % (doc[:52], lang, len(t), stat))
    en = [r["doc"] for r in rows if r["lang"] == "英文"]
    print("\n判为英文 %d / %d" % (len(en), len(rows)))
    out = os.path.join(REC, "pdf_text_lang.json")
    with io.open(out, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"generated": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
                   "note": NOTE, "rows": rows}, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")
    print("written:", out)
    if not a.apply:
        print("(dry-run)")
        return
    if not en:
        print("无英文可归档")
        return
    res = archive.archive_docs(en, note=NOTE, reason=REASON)
    with io.open(os.path.join(REC, "apply_pdftext.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump({"generated": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
                   "ok": res["ok"], "skipped": res["skipped"], "warnings": res["warnings"]},
                  f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")
    print("归档 ok=%d skipped=%d warnings=%d" % (len(res["ok"]), len(res["skipped"]), len(res["warnings"])))


if __name__ == "__main__":
    main()
