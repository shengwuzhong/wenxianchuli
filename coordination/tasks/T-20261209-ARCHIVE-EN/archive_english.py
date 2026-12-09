# -*- coding: utf-8 -*-
"""把全库「纯英文」文献归档（已处理 out/ + 未处理 uploads PDF），备注统一「（纯英文文献）」。

默认 dry-run；--apply 才动文件。判定：
- 已处理：qc.language_of(doc, out_dir) == "英文"（与 corpus_direct_coverage 同口径）
- 未处理：PDF 文本流 zlib 嗅探，拉丁占优且无假名/谚文/汉字 → 英文；否则留待人工
"""
import argparse
import io
import json
import os
import re
import sys
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
import archive  # noqa: E402
import qc  # noqa: E402

NOTE = "（纯英文文献）"
REASON = "纯英文文献"
ZONES = [("A", os.path.join(ROOT, "out")), ("B", os.path.join(ROOT, "zones", "zone_b", "out"))]
OUT_RECORD = os.path.join(ROOT, "coordination", "tasks", "T-20261209-ARCHIVE-EN")


def sniff_pdf_text(fp, limit=400000):
    """粗提 PDF 文本流：解 FlateDecode，抓 Tj/TJ 里 () 与 <> 的内容。"""
    try:
        raw = io.open(fp, "rb").read(limit)
    except OSError:
        return ""
    chunks = []
    for m in re.finditer(rb"stream\r?\n(.*?)endstream", raw, re.S):
        data = m.group(1)
        try:
            data = zlib.decompress(data)
        except Exception:
            continue
        for tm in re.finditer(rb"\((?:[^()\\]|\\.)*\)", data):
            chunks.append(tm.group(0)[1:-1])
        if sum(len(c) for c in chunks) > 20000:
            break
    try:
        return b" ".join(chunks).decode("latin-1", "ignore")
    except Exception:
        return ""


def lang_of_text(t):
    kana = len(re.findall(u"[ぁ-ゖァ-ヶー]", t))
    hangul = len(re.findall(u"[가-힣]", t))
    cjk = len(re.findall(u"[\u4e00-\u9fff]", t))
    alpha = len(re.findall(r"[A-Za-z]", t))
    if alpha == 0:
        return "未知"
    if kana or hangul:
        return "非英文"
    if cjk >= 30:
        return "非英文"
    return "英文" if alpha >= 200 else "未知"


def processed_english():
    out = []
    for zone, root in ZONES:
        if not os.path.isdir(root):
            continue
        for d in sorted(os.listdir(root)):
            dd = os.path.join(root, d)
            if not os.path.isfile(os.path.join(dd, "metadata.json")):
                continue
            try:
                lang = qc.language_of(d, dd)
            except Exception:
                continue
            if lang == "英文":
                out.append((zone, d, root))
    return out


def unprocessed():
    have = set()
    for _, root in ZONES:
        if os.path.isdir(root):
            have |= set(os.listdir(root))
    arch = archive.archived_set()
    res = []
    for f in sorted(os.listdir(os.path.join(ROOT, "uploads"))):
        if not f.lower().endswith(".pdf"):
            continue
        doc = os.path.splitext(f)[0]
        if doc in have or doc in arch:
            continue
        fp = os.path.join(ROOT, "uploads", f)
        lang = lang_of_text(sniff_pdf_text(fp))
        res.append((doc, lang, os.path.getsize(fp)))
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    os.makedirs(OUT_RECORD, exist_ok=True)

    done = processed_english()
    todo, skip = [], []
    for zone, doc, root in done:
        (skip if doc in archive.archived_set() else todo).append((zone, doc, root))

    unp = unprocessed()
    unp_en = [d for d, lang, _ in unp if lang == "英文"]
    unp_other = [(d, lang, s) for d, lang, s in unp if lang != "英文"]

    print("已处理英文 %d 篇（其中已归档 %d，待归档 %d）" % (len(done), len(skip), len(todo)))
    print("未处理 PDF %d 篇：判为英文 %d，非英文/未知 %d" % (len(unp), len(unp_en), len(unp_other)))
    for z, d, _ in todo[:5]:
        print("   [%s] %s" % (z, d))
    for d, lang, s in unp_other[:5]:
        print("   未判英文: %-52s %s %dKB" % (d[:52], lang, s // 1024))

    rec = {"generated": __import__("datetime").datetime.now().astimezone().isoformat(timespec="seconds"),
           "note": NOTE, "reason": REASON,
           "processed_english": [d for _, d, _ in done],
           "unprocessed_english": unp_en,
           "unprocessed_other": [{"doc": d, "lang": lang, "size": s} for d, lang, s in unp_other]}
    with io.open(os.path.join(OUT_RECORD, "candidates.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(rec, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")
    if not a.apply:
        print("(dry-run，加 --apply 才移动文件)")
        return

    results = []
    for zone, root in ZONES:
        docs = [d for z, d, r in todo if z == zone]
        if not docs:
            continue
        res = archive.archive_docs(docs, note=NOTE, reason=REASON, out_root=root)
        results.append({"zone": zone, "ok": len(res["ok"]), "skipped": res["skipped"][:20],
                        "warnings": res["warnings"][:20]})
    res_u = archive.archive_docs(unp_en, note=NOTE, reason=REASON)
    results.append({"zone": "uploads", "ok": len(res_u["ok"]),
                    "skipped": res_u["skipped"][:20], "warnings": res_u["warnings"][:20]})
    with io.open(os.path.join(OUT_RECORD, "apply_result.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump({"generated": __import__("datetime").datetime.now().astimezone().isoformat(timespec="seconds"),
                   "results": results}, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")
    for r in results:
        print("  %-8s ok=%d skipped=%d warnings=%d" % (r["zone"], r["ok"], len(r["skipped"]), len(r["warnings"])))
    print("done; 记录在", OUT_RECORD)


if __name__ == "__main__":
    main()
