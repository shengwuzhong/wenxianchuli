# -*- coding: utf-8 -*-
"""PaddleOCR-VL 1.6 vs 1.8 结构对比探针。

只读 uploads/*.pdf, 产物一律落本任务目录 run/<model>/<doc>/, **不写 out/ 任何文件**。
模型名通过临时替换 pipeline_io.load_cfg 的返回值注入, 不修改 channels*.json
(channels.local.json 是三处 worktree 的硬链接, 改它会影响正在跑的 GUI)。

比较维度(只比结构, 不比业务字段):
  1. 页数 / 块数 / 每页块数
  2. category(label) 分布是否一致 —— label 枚举变了, merge_out 的 CAT 映射会静默错位
  3. bbox 空间: min/max 是否仍在 0-1 —— 坐标空间变了我方对齐会整体偏移
  4. 表格块数量 —— 本次引入 1.8 的主要动机
  5. 同篇文本差异率(按 bbox 阅读序拼接后 difflib) —— 识别本身变了多少

用法:
  python coordination/tasks/T-20261204-JP-PADDLE18-CMP/paddle18_cmp.py
"""
import io
import json
import os
import re
import sys
import time
import difflib
import collections

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, ROOT)
import pipeline_io as pio  # noqa: E402

RUN = os.path.join(HERE, "run")
OUT_JSON = os.path.join(HERE, "paddle18_cmp.json")
OUT_MD = os.path.join(HERE, "paddle18_cmp.md")
MODELS = ("PaddleOCR-VL-1.6", "PaddleOCR-VL-1.8")

# 5 篇: 2 篇多表格(arepj/analsci) + 1 篇英文(brte) + 1 篇短稿(ktpps) + 1 篇常规日文(nisshoshi)
DOCS = [
    ("out", "00010_arepj_53_0_53_199"),          # 6 页, 3 个表格块
    ("out", "00054_analsci_20_3_20_3_575"),      # 3 页, 4 个表格块
    ("out", "00021_brte_24_1_24_7"),             # 6 页, 2 个表格块
    ("out", "00082_ktpps_2018_65_2018_26"),      # 3 页, 3 个表格块
    ("out", "00046_nisshoshi_105_4_105_4_494"),  # 8 页, 2 个表格块
]


def _patch(model):
    """返回 (restore, patched) —— 临时把 paddle_api.model 换成指定版本。"""
    orig = pio.load_cfg

    def patched():
        cfg = orig() or {}
        pa = dict(cfg.get("paddle_api") or {})
        pa["model"] = model
        cfg["paddle_api"] = pa
        return cfg

    return orig, patched


def read_pages(doc_dir):
    pages = []
    if not os.path.isdir(doc_dir):
        return pages
    for name in sorted(os.listdir(doc_dir)):
        m = re.match(r"page_(\d+)\.json$", name)
        if not m:
            continue
        try:
            with io.open(os.path.join(doc_dir, name), encoding="utf-8") as f:
                pages.append((int(m.group(1)), json.load(f)))
        except Exception:
            continue
    return sorted(pages)


def stats(pages):
    nblock = 0
    cats = collections.Counter()
    xmin = ymin = 1e9
    xmax = ymax = -1e9
    tables = 0
    chars = 0
    texts = []
    for _pn, blocks in pages:
        for b in blocks:
            nblock += 1
            cats[b.get("category") or "?"] += 1
            bb = b.get("bbox") or [0, 0, 0, 0]
            if len(bb) == 4:
                xmin = min(xmin, bb[0]); ymin = min(ymin, bb[1])
                xmax = max(xmax, bb[2]); ymax = max(ymax, bb[3])
            if (b.get("category") or "") == "Table":
                tables += 1
            t = b.get("text") or ""
            chars += len(t)
            texts.append(t)
    # 阅读序拼接: 按页 -> bbox 的 y 再 x
    ordered = []
    for _pn, blocks in pages:
        for b in sorted(blocks, key=lambda z: ((z.get("bbox") or [0, 0, 0, 0])[1],
                                               (z.get("bbox") or [0, 0, 0, 0])[0])):
            ordered.append(re.sub(r"\s+", "", b.get("text") or ""))
    return {
        "pages": len(pages),
        "blocks": nblock,
        "per_page": round(nblock / max(len(pages), 1), 1),
        "tables": tables,
        "chars": chars,
        "cats": dict(cats),
        "bbox_range": [round(xmin, 3), round(ymin, 3), round(xmax, 3), round(ymax, 3)],
        "text": "".join(ordered),
    }


def main():
    rows = []
    for zone, doc in DOCS:
        pdf = os.path.join(ROOT, "uploads", doc + ".pdf")
        if not os.path.isfile(pdf):
            print(u"[skip] PDF 缺失: %s" % doc)
            continue
        rec = {"doc": doc, "zone": zone, "models": {}}
        for model in MODELS:
            outdir = os.path.join(RUN, model.replace(".", "_"), doc, "paddle_api")
            if os.path.isdir(outdir) and os.listdir(outdir):
                print(u"[cache] %s %s" % (doc, model))
            else:
                print(u"[run ] %s %s ..." % (doc, model))
                orig, patched = _patch(model)
                pio.load_cfg = patched
                t0 = time.time()
                try:
                    pio.fetch_paddle_api(pdf, outdir)
                    rec.setdefault("elapsed", {})[model] = round(time.time() - t0, 1)
                except Exception as e:                       # noqa: BLE001
                    rec.setdefault("error", {})[model] = "%s: %s" % (type(e).__name__, str(e)[:160])
                    print(u"[fail] %s %s -> %s" % (doc, model, e))
                finally:
                    pio.load_cfg = orig
            pages = read_pages(outdir)
            if pages:
                st = stats(pages)
                st.pop("text")
                rec["models"][model] = st
                rec.setdefault("_text", {})[model] = stats(pages)["text"]
        if len(rec.get("_text") or {}) == 2:
            a = rec["_text"].get(MODELS[0]) or ""
            b = rec["_text"].get(MODELS[1]) or ""
            rec["text_similarity"] = round(difflib.SequenceMatcher(None, a, b).quick_ratio(), 4)
            rec["chars_delta"] = len(b) - len(a)
        rec.pop("_text", None)
        rows.append(rec)

    with io.open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump({"models": list(MODELS), "docs": rows}, f, ensure_ascii=False, indent=1)

    md = [u"# PaddleOCR-VL 1.6 vs 1.8 结构对比", u"",
          u"| 文档 | 版本 | 页 | 块 | 块/页 | 表 | 字符 | bbox 范围 |", u"|---|---|---|---|---|---|---|---|"]
    for r in rows:
        for model in MODELS:
            s = (r.get("models") or {}).get(model)
            if not s:
                md.append(u"| %s | %s | 失败 | — | — | — | — | — |" % (r["doc"], model))
                continue
            md.append(u"| %s | %s | %d | %d | %.1f | %d | %d | %s |" % (
                r["doc"], model.split("-")[-1], s["pages"], s["blocks"], s["per_page"],
                s["tables"], s["chars"], s["bbox_range"]))
        if r.get("text_similarity") is not None:
            md.append(u"| %s | **相似度** | | | | | Δ字符 %+d | **%.4f** |" % (
                r["doc"], r["chars_delta"], r["text_similarity"]))
    with io.open(OUT_MD, "w", encoding="utf-8") as f:
        f.write(u"\n".join(md) + u"\n")
    print(u"\n=== 汇总 ===")
    for r in rows:
        s1 = (r.get("models") or {}).get(MODELS[0]) or {}
        s2 = (r.get("models") or {}).get(MODELS[1]) or {}
        print(u"%-42s 块 %s->%s 表 %s->%s sim=%s err=%s" % (
            r["doc"], s1.get("blocks"), s2.get("blocks"), s1.get("tables"), s2.get("tables"),
            r.get("text_similarity"), list((r.get("error") or {}).values())[:1]))
    print(u"报告: %s" % OUT_MD)


if __name__ == "__main__":
    sys.exit(main())
