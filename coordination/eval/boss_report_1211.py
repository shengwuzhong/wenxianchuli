# -*- coding: utf-8 -*-
"""给老板的汇报（2026-12-11）：12-09 ~ 12-11 的提升，含引文口径更正。"""
import json
import os

from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(ROOT, "coordination", "eval", "boss_report_20261211.pptx")
CHART = os.path.join(ROOT, "coordination", "eval", "fields16_report_20261208.png")

DARK = RGBColor(0x1f, 0x29, 0x37)
BLUE = RGBColor(0x1d, 0x4e, 0xd8)
GREEN = RGBColor(0x05, 0x96, 0x69)
RED = RGBColor(0xb9, 0x1c, 0x1c)
GRAY = RGBColor(0x6b, 0x72, 0x80)

TITLE = "日语文献解析：12-09 ~ 12-11 进展汇报"
SUB = ("口径：gold 标注集（日文正规文献），分母只算「该字段在原文存在」的篇；"
       "英文文献已归档，不进评测")

ROWS = [
    ("摘要 准确率", "52.0%", "80.0%", "+28.0pp"),
    ("作者 准确率", "68.3%", "91.8%", "+23.6pp"),
    ("机构 准确率", "69.7%", "83.6%", "+13.9pp"),
    ("软件 准确率", "69.3%", "87.1%", "+17.8pp"),
    ("数据集 准确率", "45.6%", "63.2%", "+17.6pp"),
    ("基金 准确率", "65.2%", "78.3%", "+13.0pp"),
    ("正文 准确率", "80.5%", "92.9%", "+12.4pp"),
    ("期刊 准确率", "80.7%", "88.3%", "+7.6pp"),
    ("页码 准确率", "90.9%", "97.5%", "+6.6pp"),
    ("参考文献 准确率", "58.7%", "62.8%", "+4.1pp"),
    ("标题 准确率", "78.9%", "82.6%", "+3.8pp"),
    ("卷 / 期 / 出版年 / 关键词", "96.0 / 93.2 / 91.9 / 87.2%", "不变", "0"),
]

CITE = [
    ("引文标记 召回率", "62.6%", "54.1%", "口径更正"),
    ("引文标记 多余率", "37.0%", "21.1%", "口径更正"),
]


def add_text(slide, x, y, w, h, text, size=16, color=DARK, bold=False, align=PP_ALIGN.LEFT):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.alignment = align
    r = p.add_run()
    r.text = text
    r.font.size = Pt(size)
    r.font.color.rgb = color
    r.font.bold = bold
    r.font.name = "Microsoft YaHei"
    return tb


def main():
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)

    # ---- 第 1 页 ----
    s = prs.slides.add_slide(prs.slide_layouts[6])
    add_text(s, 0.6, 0.3, 12, 0.6, TITLE, 28, DARK, True)
    add_text(s, 0.6, 0.9, 12, 0.4, SUB, 11, GRAY)

    left, top = 0.6, 1.42
    widths = [4.0, 1.9, 1.7, 1.8]
    headers = ["指标", "起点", "现在", "变化"]
    x = left
    for w, h in zip(widths, headers):
        add_text(s, x, top, w, 0.3, h, 10.5, GRAY, True)
        x += w
    y = top + 0.36
    for i, (name, a, b, d) in enumerate(ROWS):
        if i % 2 == 0:
            sh = s.shapes.add_shape(1, Inches(left - 0.1), Inches(y - 0.02), Inches(9.4), Inches(0.29))
            sh.fill.solid()
            sh.fill.fore_color.rgb = RGBColor(0xf8, 0xfa, 0xfc)
            sh.line.fill.background()
        add_text(s, left, y, widths[0], 0.26, name, 11, DARK, True)
        add_text(s, left + widths[0], y, widths[1], 0.26, a, 11, GRAY)
        add_text(s, left + widths[0] + widths[1], y, widths[2], 0.26, b, 11, DARK, True)
        add_text(s, left + widths[0] + widths[1] + widths[2], y, widths[3], 0.26, d, 11, GREEN, True)
        y += 0.325

    add_text(s, 10.1, 1.42, 2.8, 0.3, "本轮最大三项", 11, BLUE, True)
    add_text(s, 10.1, 1.75, 2.9, 1.4,
             "摘要 +28.0pp\n作者 +23.6pp\n数据集 +17.6pp\n软件 +17.8pp", 11, DARK)
    add_text(s, 10.1, 3.2, 2.9, 0.3, "16 类汇总", 11, BLUE, True)
    add_text(s, 10.1, 3.5, 2.9, 1.2,
             "macro F1 0.9087 → 0.9306\nmicro F1 0.9274 → 0.9416\n值级 1512 → 1620 / 2216", 10.5, DARK)
    add_text(s, 0.6, 6.55, 12.2, 0.4,
             "质量保障：所有改动均定点回刷 + 逐篇不劣化闸门 + sha256 备份 + 审计，零回退；golden 15/15。",
             10.5, GRAY)

    # ---- 第 2 页：引文口径更正 ----
    s2 = prs.slides.add_slide(prs.slide_layouts[6])
    add_text(s2, 0.6, 0.35, 12, 0.5, "口径更正：引文标记的两个数字（重要）", 24, DARK, True)
    add_text(s2, 0.6, 1.0, 12, 0.9,
             "之前的「引文召回 62.6% / 多余率 37.0%」建立在**抽样标注**的 gold 上：抽样只标了一部分真引文，"
             "导致我们把大量真引文当成「多余」，同时把漏抽算少了。本轮用 LLM 逐条取证（每条必须附原文引文，"
             "抽样复核 30 条精度 93.3%），把 gold 补全后重新测量：", 12, DARK)
    y = 2.2
    for name, a, b, note in CITE:
        add_text(s2, 0.9, y, 3.6, 0.4, name, 14, DARK, True)
        add_text(s2, 4.6, y, 1.6, 0.4, a, 14, GRAY)
        add_text(s2, 5.9, y, 1.2, 0.4, "→", 14, GRAY)
        add_text(s2, 6.4, y, 1.8, 0.4, b, 14, RED, True)
        y += 0.5
    add_text(s2, 0.9, y + 0.2, 11.8, 1.2,
             "结论：引文比原先以为的更干净（多余 21%），但漏抽更多（召回 54%）。今后以 54.1% / 21.1% 为准，"
             "旧的 62.6% / 37.0% 作废。这项更正的方向是「更保守」，不是「更好看」。", 12, DARK, True)
    add_text(s2, 0.9, y + 1.5, 11.8, 1.6,
             "取证覆盖：238 篇引文标注里 190 篇有产物，全部取证完毕；新增 486 个真引文标记。"
             "复算命令与产物都在 coordination/eval/gold_cite_v2_METHOD.md。", 11, GRAY)

    # ---- 第 3 页 ----
    s3 = prs.slides.add_slide(prs.slide_layouts[6])
    add_text(s3, 0.6, 0.35, 12, 0.5, "怎么做到的 / 下一步", 24, DARK, True)
    add_text(s3, 0.6, 0.95, 12, 0.4, "做法（全部可复查、可回滚）", 13, BLUE, True)
    why = [
        "规则层：摘要不再被英文 Abstract 挡死、支持尾页和文要旨；参考文献剥掉粘进首作者的编号；★姓名(所属)作者行；文献区续页；作者-年方括号切分",
        "LLM 定点（zjlab DeepSeek-V4.1-Flash，十批）：摘要起点、正文起点、作者/机构补全、数据集/基金/软件提名、页码起止、标题校正、期刊全称、参考文献年份",
        "统一安全闸：抽取项必须是原文逐字片段、可定位；只增不删；只改目标字段；逐篇备份 + sha256 + RESTORE + 审计",
        "指标侧：显式剔除已归档英文文献（否则云端批次会把分母搞漂）；引文 gold 用 LLM 取证重建并抽样复核",
    ]
    y = 1.4
    for w in why:
        add_text(s3, 0.8, y, 11.9, 0.62, "• " + w, 11, DARK)
        y += 0.64
    add_text(s3, 0.6, 4.3, 12, 0.4, "下一步（按收益排序）", 13, BLUE, True)
    nxt = [
        "引文召回 54.1% → 60%+：裸编号 n) 与 LaTeX 上标两类占漏抽的 62%，需在「召回 vs 多余」间做灰度实验",
        "参考文献 62.8%：条数比容差（0.8–1.2）决定必须切分到接近精确，规则层仍在攻",
        "标题 82.6% / 机构 83.6%：残余是一页多讲演的切片问题，需版面层改造（评估中）",
    ]
    y = 4.7
    for n in nxt:
        add_text(s3, 0.8, y, 11.9, 0.55, "• " + n, 11, DARK)
        y += 0.58
    add_text(s3, 0.6, 6.9, 12, 0.35,
             "所有数字来自 gold 标注集，可复算；代码与口径已入库。", 10, GRAY)

    prs.save(OUT)
    print("written:", OUT)


if __name__ == "__main__":
    main()
