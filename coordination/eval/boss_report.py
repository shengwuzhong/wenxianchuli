# -*- coding: utf-8 -*-
"""给老板的一页汇报：12-04~12-08 提升了什么（只讲提升）。"""
import os
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(ROOT, "coordination", "eval", "boss_report_20261208.pptx")
CHART1 = os.path.join(ROOT, "coordination", "eval", "literature_report_1204_1208.png")
CHART2 = os.path.join(ROOT, "coordination", "eval", "fields16_report_20261208.png")

DARK = RGBColor(0x1f, 0x29, 0x37)
BLUE = RGBColor(0x1d, 0x4e, 0xd8)
GREEN = RGBColor(0x05, 0x96, 0x69)
GRAY = RGBColor(0x6b, 0x72, 0x80)

TITLE = "日语文献解析：12-04 ~ 12-08 进展汇报"
SUB = "口径：剔除纯英文 706 篇、语言未知 210 篇、非正规 194 篇后，日文正规文献 3,100 篇"

ROWS = [
    ("参考文献 准确率", "55.2%", "61.6%", "+6.4pp"),
    ("参考文献 抽取覆盖", "58.7%", "63.5%", "+4.8pp"),
    ("参考文献“零条”文档", "34 篇", "11 篇", "−23 篇"),
    ("引文标记 召回率", "55.2%", "59.7%", "+4.5pp"),
    ("摘要 准确率", "29.8%", "53.8%", "+24.0pp"),
    ("期刊 准确率", "70.3%", "78.4%", "+8.1pp"),
    ("标题 准确率", "78.1%", "81.7%", "+3.6pp"),
    ("出版年 准确率", "89.8%", "93.6%", "+3.8pp"),
    ("卷 / 期 准确率", "94.6% / 93.0%", "95.7% / 93.6%", "+1.1 / +0.6pp"),
    ("作者 / 机构 准确率", "68.1% / 70.3%", "68.9% / 71.4%", "+0.8 / +1.1pp"),
    ("基金 准确率", "63.0%", "65.8%", "+2.8pp"),
    ("数据集 准确率", "39.1%", "42.0%", "+2.9pp"),
]

WHY = [
    "参考文献：4 轮规则修复（内联编号、年份四种形态、编号后无空格、表格/两位年），逐篇定位驱动，不是盲改",
    "引文：脚注编号篇放宽 + 逐篇闸门回刷 329 篇，召回 55.2% → 59.7%",
    "摘要：口径修正（英文摘要不再误判为缺失）+ 【目的】【方法】【結果】结构词识别 + 尾部关键词切除",
    "全部改动走「定点回刷 + 备份 + 逐篇不劣化闸门」，零回退；golden 15/15、全量测试通过",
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

    # ---- 第 1 页：提升总表 ----
    s = prs.slides.add_slide(prs.slide_layouts[6])
    add_text(s, 0.6, 0.35, 12, 0.6, TITLE, 28, DARK, True)
    add_text(s, 0.6, 0.95, 12, 0.4, SUB, 12, GRAY)

    left, top = 0.6, 1.5
    widths = [3.6, 2.1, 2.1, 2.2]
    headers = ["指标", "起点（12-07 基线）", "现状（12-08）", "变化"]
    x = left
    for w, h in zip(widths, headers):
        add_text(s, x, top, w, 0.35, h, 11, GRAY, True)
        x += w
    y = top + 0.42
    for i, (name, a, b, d) in enumerate(ROWS):
        if i % 2 == 0:
            sh = s.shapes.add_shape(1, Inches(left - 0.1), Inches(y - 0.02), Inches(10.2), Inches(0.33))
            sh.fill.solid()
            sh.fill.fore_color.rgb = RGBColor(0xf8, 0xfa, 0xfc)
            sh.line.fill.background()
        x = left
        add_text(s, x, y, widths[0], 0.3, name, 12, DARK, True)
        add_text(s, x + widths[0], y, widths[1], 0.3, a, 12, GRAY)
        add_text(s, x + widths[0] + widths[1], y, widths[2], 0.3, b, 12, DARK, True)
        add_text(s, x + widths[0] + widths[1] + widths[2], y, widths[3], 0.3, d, 12, GREEN, True)
        y += 0.375

    add_text(s, 10.9, 1.5, 2.0, 0.4, "结论", 12, BLUE, True)
    add_text(s, 10.9, 1.9, 2.1, 2.6,
             "16 类中 13 类提升；\n参考文献 +6.4pp、\n摘要 +24pp、\n期刊 +8.1pp 是本轮\n最大三项收益。",
             12, DARK)
    add_text(s, 0.6, 6.55, 12, 0.4, "质量保障：所有改动均备份 + 逐篇不劣化闸门，零回退；golden 15/15、全量测试通过。",
             11, GRAY)

    # ---- 第 2 页：三张图的重点 ----
    s2 = prs.slides.add_slide(prs.slide_layouts[6])
    add_text(s2, 0.6, 0.35, 12, 0.5, "证据：文献指标曲线 + 16 类字段全景", 24, DARK, True)
    s2.shapes.add_picture(CHART1, Inches(0.5), Inches(0.95), width=Inches(6.2))
    s2.shapes.add_picture(CHART2, Inches(6.9), Inches(0.95), width=Inches(6.1))
    add_text(s2, 0.6, 6.75, 12, 0.4,
             "左：分母口径与参考文献逐轮增量；右：16 类存在性 F1 / 值级准确率 / 日文覆盖。",
             11, GRAY)

    # ---- 第 3 页：怎么做到的 + 下一步 ----
    s3 = prs.slides.add_slide(prs.slide_layouts[6])
    add_text(s3, 0.6, 0.35, 12, 0.5, "做法与下一步", 24, DARK, True)
    add_text(s3, 0.6, 1.0, 12, 0.4, "怎么做到的（全部可复查、可回滚）", 14, BLUE, True)
    y = 1.45
    for w in WHY:
        add_text(s3, 0.8, y, 11.8, 0.5, "• " + w, 12, DARK)
        y += 0.52
    add_text(s3, 0.6, 3.9, 12, 0.4, "下一步（按收益排序）", 14, BLUE, True)
    nxt = [
        "参考文献“条目切分”剩余 7 篇 + 准入闸 7 篇 —— 预计再 +1~2pp",
        "摘要：无摘要头/跨页 9 篇 + 值级 56.9% —— 最大单项缺口",
        "数据集 / 软件 / 基金 值级仅 25.6% / 38.9% / 39.0%，需扩充词表与实体识别路径",
    ]
    y = 4.35
    for n in nxt:
        add_text(s3, 0.8, y, 11.8, 0.5, "• " + n, 12, DARK)
        y += 0.5
    add_text(s3, 0.6, 6.7, 12, 0.4, "所有数字来自 gold 标注集，可复算；口径与代码已入库（main 0c240cb）。", 11, GRAY)

    prs.save(OUT)
    print("written:", OUT)


if __name__ == "__main__":
    main()
