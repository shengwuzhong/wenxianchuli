# -*- coding: utf-8 -*-
"""12-04 ~ 12-08 文献处理报告：日文正规文献口径（剔除纯英文/非正规），出图 + 表格。

数据来源：
- 准确率：git 历史里的 coordination/eval/direct_accuracy_after.json（gold 232 篇可核验子集）
- 覆盖率：coordination/eval/corpus_direct_coverage.json（base=3100 日文非英文 article）
- 排除项：英文 706、语言未知 210、多摘要 143、目录 23、封面 10、程序 11、杂志 4、通知 3
"""
import io
import json
import os
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT_PNG = os.path.join(ROOT, "coordination", "eval", "literature_report_1204_1208.png")
OUT_MD = os.path.join(ROOT, "coordination", "eval", "literature_report_1204_1208.md")
OUT_CSV = os.path.join(ROOT, "coordination", "eval", "literature_report_1204_1208.csv")

FONT = r"C:\Windows\Fonts\msyh.ttc"

# 参考文献 gold 准确率（232 篇可核验子集），来自各提交的 direct_accuracy_after.json
REFS = [("12-07 12:46", 128), ("12-07 16:03", 133), ("12-07 16:51", 135),
        ("12-08 10:29", 136), ("12-08 14:39", 140), ("12-08 16:25", 142),
        ("12-08 17:11", 143)]
REF_DENOM = 232

DAYS = [
    ("12-04", "官方回填 P1/P3（作者/机构/页码）+ QC A/B 基建；当日无指标快照"),
    ("12-05", "dots.ocr 云端 500 停用；渠道矩阵跑批 2400 篇"),
    ("12-06", "WB 交付：gold 引文 30 篇补全、refs=0 的 19 篇逐篇归因、引文多余项复核"),
    ("12-07", "参考文献：括号编号 (1)(2) 128→130、繁体/无头兜底覆盖 58.7→63.5、方括号年 84 篇 0→20、"
              "裸点号年份+水印 57.3→58.2；引文：脚注编号放宽 召回 55.2→59.7；"
              "摘要：口径修正 29.8→49.2 + 结构词摘要"),
    ("12-08", "参考文献 58.2→58.6（Table+两位年）→60.3（内联编号）→61.2（年份形态）→61.6（编号缺空）；"
              "摘要尾切 53.8；度量对齐（摘要 abstract_en 回退、基金 name_model）"),
]
# 引文句召回（同一 232 篇分母，mean_recall）
CITE = [("12-07 16:03", 59.7), ("12-07 17:11", 59.7), ("12-08 17:11", 59.7)]


def load_cov():
    d = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "corpus_direct_coverage.json"),
                          encoding="utf-8"))
    return d


def fmt_pct(x):
    return "%.1f%%" % (100.0 * x)


def draw():
    d = load_cov()
    total = d["corpus_total"]
    base = d["base"]
    exc = d["excluded"]
    jp = d["fields"]
    en = d["english"]["fields"]

    W, H = 1500, 1080
    img = Image.new("RGB", (W, H), "#ffffff")
    dr = ImageDraw.Draw(img)
    f_title = ImageFont.truetype(FONT, 34)
    f_sub = ImageFont.truetype(FONT, 20)
    f_body = ImageFont.truetype(FONT, 19)
    f_small = ImageFont.truetype(FONT, 16)

    dr.text((40, 26), "文献处理进展（2026-12-04 ~ 12-08 · 日文正规文献口径）", font=f_title, fill="#111111")
    dr.text((40, 70), "剔除纯英文 706 篇、语言未知 210 篇、非正规（多摘要/目录/封面/程序/杂志/通知）194 篇", font=f_sub, fill="#555555")

    # —— 面板 1：分母漏斗 ——
    x0, y0, bw = 60, 130, 560
    dr.text((x0, y0), "① 分母口径（篇）", font=f_sub, fill="#111111")
    steps = [("语料总量", total, "#94a3b8"),
             ("− 纯英文", -exc["english"], "#f87171"),
             ("− 语言未知", -exc["unknown_lang"], "#fb923c"),
             ("− 多摘要/非正规", -(total - base - exc["english"] - exc["unknown_lang"]), "#fbbf24"),
             ("= 日文正规文献", base, "#34d399")]
    y = y0 + 44
    for label, val, color in steps:
        w = int(bw * (abs(val) / float(total)))
        if val >= 0:
            dr.rectangle([x0, y, x0 + max(4, w), y + 30], fill=color)
            dr.text((x0 + max(4, w) + 10, y + 4), "%s  %d" % (label, val), font=f_body, fill="#111111")
        else:
            dr.rectangle([x0, y, x0 + max(4, w), y + 30], fill=color)
            dr.text((x0 + max(4, w) + 10, y + 4), "%s  %d" % (label, val), font=f_body, fill="#111111")
        y += 44

    # —— 面板 2：参考文献准确率折线 ——
    px, py, pw, ph = 60, 430, 640, 250
    dr.text((px, py - 34), "② 参考文献准确率（gold 可核验 232 篇）", font=f_sub, fill="#111111")
    dr.line([px, py + ph, px + pw, py + ph], fill="#9ca3af", width=2)
    dr.line([px, py, px, py + ph], fill="#9ca3af", width=2)
    lo, hi = 120, 150            # 130 -> 143 区间
    n = len(REFS)
    pts = []
    for i, (lab, v) in enumerate(REFS):
        cx = px + 30 + i * (pw - 60) / max(1, n - 1)
        cy = py + ph - (v - lo) / float(hi - lo) * ph
        pts.append((cx, cy, lab, v))
    dr.line([(p[0], p[1]) for p in pts], fill="#2563eb", width=3)
    for cx, cy, lab, v in pts:
        dr.ellipse([cx - 5, cy - 5, cx + 5, cy + 5], fill="#2563eb")
        dr.text((cx - 16, cy - 30), str(v), font=f_small, fill="#1e3a8a")
        dr.text((cx - 30, py + ph + 8), lab, font=ImageFont.truetype(FONT, 13), fill="#374151")
    dr.text((px + pw - 150, py - 30), "%% = %s" % fmt_pct(REFS[-1][1] / float(REF_DENOM)),
            font=f_body, fill="#1e3a8a")

    # —— 面板 3：覆盖率（日文 vs 英文） ——
    bx, by, bwid = 760, 430, 640
    dr.text((bx, by - 34), "③ 字段覆盖率（非空篇数 / 该口径分母）", font=f_sub, fill="#111111")
    rows = [("参考文献", jp["references"]["nonempty"], base, en["references"]["nonempty"], exc["english"]),
            ("引文标记", jp["citation_spans"]["nonempty"], base, en["citation_spans"]["nonempty"], exc["english"]),
            ("摘要", jp["abstract"]["nonempty"], base, en["abstract"]["nonempty"], exc["english"])]
    y = by + 6
    for label, j, jd, e, ed in rows:
        jw = int((bwid - 180) * j / float(jd))
        ew = int((bwid - 180) * e / float(ed))
        dr.text((bx, y), label, font=f_body, fill="#111111")
        dr.rectangle([bx + 100, y, bx + 100 + jw, y + 22], fill="#34d399")
        dr.text((bx + 108, y + 1), "日文 %d/%d = %s" % (j, jd, fmt_pct(j / float(jd))), font=f_small, fill="#064e3b")
        y += 34
        dr.rectangle([bx + 100, y, bx + 100 + ew, y + 22], fill="#93c5fd")
        dr.text((bx + 108, y + 1), "英文 %d/%d = %s（单列，不计入日文口径）" % (e, ed, fmt_pct(e / float(ed))),
                font=f_small, fill="#1e3a8a")
        y += 54

    # —— 面板 4：今日改动带来的增量 ——
    gx, gy = 60, 780
    dr.text((gx, gy - 34), "④ 12-07 ~ 12-08 参考文献逐轮增量（准确率，gold 232）", font=f_sub, fill="#111111")
    rounds = [("12-07 前", 55.2), ("括号编号\n(1)(2)", 57.3), ("无头兜底", 58.2),
              ("Table+两位年", 58.6), ("内联编号", 60.3), ("年份形态", 61.2), ("编号缺空", 61.6)]
    bw2 = 150
    maxv = 62.0
    for i, (lab, v) in enumerate(rounds):
        x = gx + i * (bw2 + 26)
        h = int((v - 50) / (maxv - 50) * 200)
        dr.rectangle([x, gy + 200 - h, x + bw2 - 20, gy + 200], fill="#60a5fa" if i < 6 else "#1d4ed8")
        dr.text((x + 6, gy + 200 - h - 22), "%.1f%%" % v, font=f_small, fill="#1e3a8a")
        for k, part in enumerate(lab.split("\n")):
            dr.text((x, gy + 206 + k * 16), part, font=ImageFont.truetype(FONT, 13), fill="#374151")
    dr.text((gx + 7 * (bw2 + 26) + 10, gy + 120), "↑ +6.4pp", font=f_sub, fill="#1d4ed8")

    img.save(OUT_PNG)
    print("written:", OUT_PNG)

    # —— Markdown + CSV ——
    lines = []
    lines.append("# 文献处理进展（2026-12-04 ~ 12-08，日文正规文献口径）\n")
    lines.append("## 一句话结论\n")
    lines.append("**口径说明**：12-04 ~ 12-06 的产出是回填（作者/机构/页码）与归因（refs=0 19 篇、引文 30 篇补标），"
                 "没有指标快照；可测序列从 12-07 12:46 开始。\n\n")
    lines.append("剔除纯英文（706 篇）与语言未知（210 篇）、非正规（多摘要/目录/封面/程序/杂志/通知 194 篇）后，"
                 "**日文正规文献 %d 篇**；其中参考文献 gold 准确率 %s（232 篇可核验子集，"
                 "起 55.2%% → 收 %s），参考文献非空覆盖 %s，引文召回 %s。\n"
                 % (base, fmt_pct(REFS[-1][1] / float(REF_DENOM)), fmt_pct(REFS[-1][1] / float(REF_DENOM)),
                    fmt_pct(jp["references"]["nonempty"] / float(base)), fmt_pct(CITE[-1][1] / 100.0)))
    lines.append("## 分母口径\n")
    lines.append("| 项 | 篇数 |\n|---|---:|\n")
    lines.append("| 语料总量 | %d |\n" % total)
    lines.append("| − 纯英文 | %d |\n" % exc["english"])
    lines.append("| − 语言未知 | %d |\n" % exc["unknown_lang"])
    rest = total - base - exc["english"] - exc["unknown_lang"]
    lines.append("| − 非正规（多摘要 %d / 目录 %d / 封面 %d / 程序 %d / 杂志 %d / 通知 %d） | %d |\n"
                 % (exc["multi_abstract"], exc["toc"], exc["cover"], exc["program"],
                    exc["magazine"], exc["announcement"], rest))
    lines.append("| **= 日文正规文献** | **%d** |\n\n" % base)
    lines.append("## 参考文献准确率进展（gold %d 篇）\n\n" % REF_DENOM)
    lines.append("| 时点 | 正确 | 准确率 |\n|---|---:|---:|\n")
    for lab, v in REFS:
        lines.append("| %s | %d | %s |\n" % (lab, v, fmt_pct(v / float(REF_DENOM))))
    lines.append("\n## 覆盖率（日文分母 %d）\n\n" % base)
    lines.append("| 字段 | 非空 | 覆盖 |\n|---|---:|---:|\n")
    for key, name in (("references", "参考文献"), ("citation_spans", "引文标记"), ("abstract", "摘要")):
        v = jp[key]["nonempty"]
        lines.append("| %s | %d | %s |\n" % (name, v, fmt_pct(v / float(base))))
    lines.append("\n英文单列（不计入日文口径）：参考文献 %d/%d = %s。\n"
                 % (en["references"]["nonempty"], exc["english"],
                    fmt_pct(en["references"]["nonempty"] / float(exc["english"]))))
    lines.append("\n## 逐日做了什么\n\n")
    for day, what in DAYS:
        lines.append("- **%s**：%s\n" % (day, what))
    lines.append("\n")
    lines.append("\n![文献处理进展](literature_report_1204_1208.png)\n")
    io.open(OUT_MD, "w", encoding="utf-8", newline="\n").write("".join(lines))
    print("written:", OUT_MD)

    with io.open(OUT_CSV, "w", encoding="utf-8", newline="\n") as f:
        f.write("kind,label,value\n")
        f.write("denom,total,%d\n" % total)
        f.write("denom,english,%d\n" % exc["english"])
        f.write("denom,unknown_lang,%d\n" % exc["unknown_lang"])
        f.write("denom,nonregular,%d\n" % rest)
        f.write("denom,jp_base,%d\n" % base)
        for lab, v in REFS:
            f.write("refs_accuracy,%s,%d\n" % (lab.replace(" ", "_"), v))
        for key in ("references", "citation_spans", "abstract"):
            f.write("coverage_jp,%s,%d\n" % (key, jp[key]["nonempty"]))
            f.write("coverage_en,%s,%d\n" % (key, en[key]["nonempty"]))
    print("written:", OUT_CSV)


if __name__ == "__main__":
    draw()
