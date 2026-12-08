# -*- coding: utf-8 -*-
"""16 类实体提取数据可视化：存在性 P/R/F1 + 值级准确率 + 日文分母覆盖率。

数据源：
- coordination/eval/eval16_report.json（206 篇标注，已剔除纯英文；存在性/值级两套口径）
- coordination/eval/corpus_direct_coverage.json（日文正规分母 3100 的覆盖率）
"""
import io
import json
import os
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PNG = os.path.join(ROOT, "coordination", "eval", "fields16_report_20261208.png")
MD = os.path.join(ROOT, "coordination", "eval", "fields16_report_20261208.md")
CSV = os.path.join(ROOT, "coordination", "eval", "fields16_report_20261208.csv")
FONT = r"C:\Windows\Fonts\msyh.ttc"

FIELD_KEY = {"标题": "title", "作者": "authors", "机构": "affiliations", "期刊": "journal",
             "出版年": "year", "卷": "volume", "期": "issue", "页码": "pages",
             "关键词": "keywords", "摘要": "abstract", "正文": "body", "引文句": "citation_spans",
             "参考文献": "references", "基金": "funding", "软件": "software", "数据集": "datasets"}


def load():
    rep = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_report.json"), encoding="utf-8"))
    cov = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "corpus_direct_coverage.json"),
                            encoding="utf-8"))
    rows = []
    for c in rep["classes"]:
        v = cov["fields"].get(FIELD_KEY.get(c["cls"], ""), {})
        rows.append({
            "cls": c["cls"], "n_gold": c["n_gold_pos"], "precision": c["precision"],
            "recall": c["recall"], "f1": c["f1"], "value_rate": c.get("value_rate"),
            "value_ok": c.get("value_ok"), "value_tot": c.get("value_tot"),
            "cover_nonempty": v.get("nonempty"), "cover_base": cov["base"],
        })
    rows.sort(key=lambda r: (r["value_rate"] if r["value_rate"] is not None else 0))
    return rep, cov, rows


def draw(rep, cov, rows):
    W, H = 1660, 1520
    img = Image.new("RGB", (W, H), "white")
    dr = ImageDraw.Draw(img)
    f_t = ImageFont.truetype(FONT, 32)
    f_s = ImageFont.truetype(FONT, 19)
    f_b = ImageFont.truetype(FONT, 18)
    f_sm = ImageFont.truetype(FONT, 15)
    f_xs = ImageFont.truetype(FONT, 13)

    dr.text((40, 24), "16 类字段提取数据（2026-12-08 · 已剔除纯英文文档）", font=f_t, fill="#111111")
    dr.text((40, 66),
            "存在性口径：%d 篇标注（英文 %d 篇单列剔除）；值级口径：gold 有值时值完全对上的比例"
            % (rep["docs_used"], len(rep["english_excluded"])), font=f_s, fill="#555555")

    LAB = 118
    barW = 520
    # ① 左：存在性 F1
    x, y = 60, 130
    dr.text((x, y), "① 存在性 F1（有没有抽到）", font=f_s, fill="#111111")
    y += 36
    for r in rows:
        w = int(barW * r["f1"])
        dr.text((x, y + 2), r["cls"], font=f_b, fill="#111111")
        dr.rectangle([x + LAB, y + 3, x + LAB + w, y + 23], fill="#34d399")
        dr.text((x + LAB + w + 8, y + 4), "%.3f" % r["f1"], font=f_sm, fill="#065f46")
        y += 32

    # ② 右：值级
    x2, y2 = 900, 166
    dr.text((x2, 130), "② 值级准确率（值对不对）", font=f_s, fill="#111111")
    for r in rows:
        vr = r["value_rate"] or 0
        w = int(barW * vr)
        dr.text((x2, y2 + 2), r["cls"], font=f_b, fill="#111111")
        dr.rectangle([x2 + LAB, y2 + 3, x2 + LAB + max(2, w), y2 + 23],
                     fill="#60a5fa" if vr >= 0.6 else "#f87171")
        dr.text((x2 + LAB + max(2, w) + 8, y2 + 4), "%.1f%%" % (100 * vr), font=f_sm, fill="#1e3a8a")
        y2 += 32

    # ③ 下：覆盖率（两列，各 8 类）
    y3 = max(y, y2) + 46
    dr.text((60, y3), "③ 日文正规分母覆盖率（非空 / %d）" % cov["base"], font=f_s, fill="#111111")
    y3 += 36
    for i, r in enumerate(rows):
        col = i // 8
        rowi = i % 8
        bx = 60 + col * 800
        by = y3 + rowi * 32
        base = r["cover_base"] or cov["base"]
        ne = r["cover_nonempty"] or 0
        w = int(340 * (ne / float(base)))
        dr.text((bx, by + 2), r["cls"], font=f_b, fill="#111111")
        dr.rectangle([bx + 100, by + 3, bx + 100 + max(2, w), by + 23], fill="#c4b5fd")
        dr.text((bx + 108 + max(2, w), by + 4), "%d (%.1f%%)" % (ne, 100.0 * ne / base),
                font=f_xs, fill="#4c1d95")

    # ④ 汇总
    gy = y3 + 8 * 32 + 24
    dr.rectangle([60, gy, 1600, gy + 96], fill="#f1f5f9")
    m = rep["macro"]
    mi = rep["micro"]
    dr.text((84, gy + 14), "宏平均：F1 %.3f ｜ 值级 %.1f%%" % (m["f1"], 100 * m["value_rate"]),
            font=f_b, fill="#0f172a")
    dr.text((84, gy + 50), "微平均：P %.3f  R %.3f  F1 %.3f ｜ 值级 %d/%d = %.1f%%"
            % (mi["precision"], mi["recall"], mi["f1"], mi["value_ok"], mi["value_tot"],
               100.0 * mi["value_ok"] / mi["value_tot"]), font=f_b, fill="#0f172a")
    dr.text((1000, gy + 14), "最弱三项（值级）：", font=f_b, fill="#0f172a")
    dr.text((1000, gy + 50), " · ".join("%s %.1f%%" % (r["cls"], 100 * (r["value_rate"] or 0))
                                       for r in rows[:3]), font=f_b, fill="#b91c1c")

    img.save(PNG)
    print("written:", PNG)


def tables(rep, cov, rows):
    out = []
    out.append("# 16 类字段提取数据（2026-12-08）\n\n")
    out.append("口径：存在性 = gold present 为分母、pred 非空为正例；值级 = gold 有值时值完全对上；"
               "已剔除纯英文文档（%d 篇单列）。日文分母 %d 篇。\n\n" % (len(rep["english_excluded"]), cov["base"]))
    out.append("| 类 | gold 篇 | 精确率 | 召回 | F1 | 值级准确率 | 日文覆盖 |\n|---|---:|---:|---:|---:|---:|---:|\n")
    for r in sorted(rows, key=lambda r: r["cls"]):
        base = r["cover_base"] or cov["base"]
        ne = r["cover_nonempty"] or 0
        out.append("| %s | %d | %.3f | %.3f | %.3f | %s | %d (%.1f%%) |\n"
                   % (r["cls"], r["n_gold"], r["precision"], r["recall"], r["f1"],
                      ("%.1f%%" % (100 * r["value_rate"])) if r["value_rate"] is not None else "-",
                      ne, 100.0 * ne / base))
    m, mi = rep["macro"], rep["micro"]
    out.append("\n宏平均：F1 %.3f ｜ 值级 %.1f%%；微平均：P %.3f R %.3f F1 %.3f ｜ 值级 %d/%d = %.1f%%\n"
               % (m["f1"], 100 * m["value_rate"], mi["precision"], mi["recall"], mi["f1"],
                  mi["value_ok"], mi["value_tot"], 100.0 * mi["value_ok"] / mi["value_tot"]))
    out.append("\n![16 类字段提取](fields16_report_20261208.png)\n")
    io.open(MD, "w", encoding="utf-8", newline="\n").write("".join(out))
    print("written:", MD)
    with io.open(CSV, "w", encoding="utf-8", newline="\n") as f:
        f.write("cls,n_gold,precision,recall,f1,value_rate,cover_nonempty,cover_base\n")
        for r in rows:
            f.write("%s,%d,%.4f,%.4f,%.4f,%s,%s,%s\n"
                    % (r["cls"], r["n_gold"], r["precision"], r["recall"], r["f1"],
                       "%.4f" % r["value_rate"] if r["value_rate"] is not None else "",
                       r["cover_nonempty"], r["cover_base"]))
    print("written:", CSV)


if __name__ == "__main__":
    rep, cov, rows = load()
    draw(rep, cov, rows)
    tables(rep, cov, rows)
