# -*- coding: utf-8 -*-
"""用已产出的 OCR 文本判定扫描件语种，英文的归档。"""
import argparse
import io
import json
import os
import re
import sys
import glob
import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
import archive  # noqa: E402

NOTE = "（纯英文文献）"
REASON = "纯英文文献"
REC = os.path.join(ROOT, "coordination", "tasks", "T-20261209-ARCHIVE-EN")
DOCS = ["09985_photopolymer_16_2_16_2_267", "09988_jergo_38spl_0_38spl_0_366",
        "09989_jrcsa_11_1_11_KJ00004364687", "09997_jergo_38spl_0_38spl_0_162"]


def ocr_text(doc):
    parts = []
    for d in ("out", os.path.join("zones", "zone_b", "out")):
        base = os.path.join(ROOT, d, doc, "raw")
        if not os.path.isdir(base):
            continue
        for f in sorted(glob.glob(os.path.join(base, "*", "page_*.md"))):
            try:
                parts.append(io.open(f, encoding="utf-8").read())
            except Exception:
                pass
        if not parts:
            for f in sorted(glob.glob(os.path.join(base, "*", "page_*.json"))):
                try:
                    j = json.load(io.open(f, encoding="utf-8"))
                except Exception:
                    continue

                def walk(o):
                    if isinstance(o, dict):
                        for k, v in o.items():
                            if k in ("text", "content") and isinstance(v, str):
                                parts.append(v)
                            else:
                                walk(v)
                    elif isinstance(o, list):
                        for x in o:
                            walk(x)
                walk(j)
    return " ".join(parts)


def classify(t):
    kana = len(re.findall(u"[ぁ-ゖァ-ヶー]", t))
    hangul = len(re.findall(u"[가-힣]", t))
    cjk = len(re.findall(u"[\u4e00-\u9fff]", t))
    alpha = len(re.findall(r"[A-Za-z]", t))
    if not t.strip():
        return "无OCR文本", {}
    st = {"kana": kana, "hangul": hangul, "cjk": cjk, "alpha": alpha}
    if kana >= 20:
        return "日文", st
    if hangul >= 20:
        return "韩文", st
    if cjk >= 50:
        return "中文", st
    if alpha >= 100:
        return "英文", st
    return "未知", st


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    rows = []
    for doc in DOCS:
        t = ocr_text(doc)
        lang, st = classify(t)
        rows.append({"doc": doc, "lang": lang, "chars": len(t), **st})
        print("  %-44s %-10s chars=%-6d %s" % (doc, lang, len(t), st))
    en = [r["doc"] for r in rows if r["lang"] == "英文"]
    out = os.path.join(REC, "ocr_lang.json")
    with io.open(out, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"generated": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
                   "rows": rows}, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")
    print("判为英文 %d / %d" % (len(en), len(rows)))
    if not a.apply:
        print("(dry-run)")
        return
    if not en:
        return
    # 只归还有 PDF 的（这些是扫描件，PDF 在 uploads）
    res = archive.archive_docs(en, note=NOTE, reason=REASON)
    with io.open(os.path.join(REC, "apply_ocr.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump({"ok": res["ok"], "skipped": res["skipped"], "warnings": res["warnings"]},
                  f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")
    print("归档 ok=%d skipped=%d" % (len(res["ok"]), len(res["skipped"])))


if __name__ == "__main__":
    main()
