# -*- coding: utf-8 -*-
"""T-20261207-TITLE-WRONG-59: 59 篇标题值错分类（只读）。

每篇：算 gold/pred 相似度（difflib ratio）+ 折叠后是否相等，再按人工归类落 CSV。
分类由我逐条看过 gold/pred 对照后填写（LABEL 表），数值列现算，不手填。
"""
import csv
import difflib
import io
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
SRC = os.path.join(ROOT, "coordination", "eval", "tasks_inputs", "title_wrong_targets.csv")
OUT = os.path.join(ROOT, "coordination", "eval", "title_wrong_59_review.csv")

C1 = "邻篇/同页他人标题混入"
C2 = "正文首段/摘要/残行误取"
C3 = "占位或非题名行（机构/单位/作者/元数据/乱码）"
C4 = "栏目标题或会议企划行"
C5 = "英文题名替代日文题名"
C6 = "副题/小节标题误取"
C7 = "字符级差异（非值错）"

# 逐篇判定：doc 序号 -> (类别, 备注, 可修性)
# 可修性: 规则 / 版面 / 归一 / gold订正 / OCR
L = {
 1: (C1, "同一页 4 个讲演，取了相邻条目 P-29", "版面"),
 2: (C4, "取到特集栏「今月のテーマ●」而非论文题", "规则"),
 3: (C1, "同页 4 个摘要，取了隔壁 CeRhIn5 那篇", "版面"),
 4: (C3, "取到图幅说明行（国土地理院…編成）", "规则"),
 5: (C5, "日文题在，取了英文题且字母被空格拆开", "规则"),
 6: (C7, "全角～/半角〜 差异，fold 后相等", "归一"),
 7: (C2, "取到正文首条参考文献行（Cooper JD…）", "规则"),
 8: (C1, "取了相邻论文题（光と音の伝達時間の逆転），本题是栏目「コーヒーブレーク」", "版面"),
 9: (C3, "取到机构行 *Suzuki Dental Clinic", "规则"),
 10: (C3, "取到单位行「1 早大理工，2 九州シンクロトロン…」", "规则"),
 11: (C1, "取了同页另一讲演 25pYL-6", "版面"),
 12: (C6, "取到 1.1 小节标题", "规则"),
 13: (C1, "同页两篇，取了另一篇（バレエの片脚支持…）", "版面"),
 14: (C7, "末尾 一/ー 之差；gold 与原文均疑，需看图定", "gold订正"),
 15: (C5, "日文题在，取了英文题", "规则"),
 16: (C1, "同页两篇，取了隔壁（ソフトコミッティマシン…）并粘上单位", "版面"),
 17: (C7, "～/〜 差异，fold 后相等", "归一"),
 18: (C4, "取到部会案内的（テーマ）/（報告者）行", "规则"),
 19: (C7, "® 丢失，fold 后相等", "归一"),
 20: (C1, "取到相邻栏目 INTERNATIONAL EDITORIAL ADVISORY BOARD", "版面"),
 21: (C2, "取到【はじめに】首段", "规则"),
 22: (C4, "取到学会記事子条目「8) 50周年記念…」", "规则"),
 23: (C1, "同页两篇，取了隔壁（干渉法による X 線レーザー…）", "版面"),
 24: (C2, "取到书评正文残行", "规则"),
 25: (C6, "取到 4) 小节标题", "规则"),
 26: (C5, "日文题在，取了英文题", "规则"),
 27: (C7, "一/— 差异，fold 后相等；gold 写法可疑", "gold订正"),
 28: (C3, "取到「作者 / 刊名 卷号 页 年」页眉式行", "规则"),
 29: (C7, "「く」被 OCR 成「＜」", "规则"),
 30: (C3, "取到作者行 K. NAKAZATO et al", "规则"),
 31: (C7, "pred 丢了希腊字母 β（Wnt/β-catenin → Wnt/ -catenin）", "OCR"),
 32: (C7, "化学式被逐字符拆开（Y B a 2 C u 3 O 7 - +）", "规则"),
 33: (C5, "日文题在，取了英文题", "规则"),
 34: (C3, "取到单位行 5) 東京大学…＋【はじめに】正文", "规则"),
 35: (C6, "取到副题/小节（ファイルメーカーを用いた…）", "版面"),
 36: (C1, "同页两篇，取了隔壁 C-19", "版面"),
 37: (C2, "取到正文首段（2001年1月エネルギー庁に…）", "规则"),
 38: (C7, "―/一 与空格差异，fold 后近似", "归一"),
 39: (C5, "日文题在，取了英文题", "规则"),
 40: (C7, "Effect 缺 t → Efect（OCR 缺字）", "OCR"),
 41: (C2, "取到摘要/正文首段（PrRu4P12のMI転移は…）", "规则"),
 42: (C3, "取到乱码「八八」", "OCR"),
 43: (C5, "日文题在，取了英文题", "规则"),
 44: (C1, "同页两篇，取了隔壁（ロコモティブシンドローム…）", "版面"),
 45: (C2, "取到正文首段（本研究では，…）", "规则"),
 46: (C1, "同页多个讲演，取了隔壁 23pXK-8", "版面"),
 47: (C2, "取到正文首段（鋳造材の組織予測が…）", "规则"),
 48: (C4, "取到企划行「◆企画：第2回…」", "规则"),
 49: (C5, "日文题在，取了英文题", "规则"),
 50: (C2, "取到正文中段（較すると，平均寿命…）", "规则"),
 51: (C3, "取到元数据标签 Article History", "规则"),
 52: (C2, "取到【対象および方法】段", "规则"),
 53: (C7, "gold 错字「老岐」应为「壱岐」；pred 残留 markdown *Mauremys*", "gold订正"),
 54: (C5, "日文题在，取了英文题", "规则"),
 55: (C6, "取到「…お知らせ」副题行", "版面"),
 56: (C5, "日文题在，取了英文题", "规则"),
 57: (C7, "Effect 缺 t → Efect（OCR 缺字）", "OCR"),
 58: (C5, "日文题在，取了英文题", "规则"),
 59: (C1, "同页多个讲演，取了隔壁 27aYN-12", "版面"),
}


def fold(s):
    s = re.sub(r"<[^>]+>|[\$\^\{\}]", "", s or "")
    return "".join(ch for ch in s if ch.isalnum())


def main():
    rows = list(csv.DictReader(io.open(SRC, encoding="utf-8-sig")))
    out = []
    for i, r in enumerate(rows, 1):
        cls, note, fix = L[i]
        g, p = r["gold"], r["pred"]
        sim = difflib.SequenceMatcher(None, g, p).ratio()
        out.append({
            "idx": i, "doc": r["doc"].strip(), "zone": r["zone"].strip(),
            "sim": round(sim, 3), "fold_equal": int(fold(g) == fold(p)),
            "class": cls, "note": note, "fixability": fix,
            "gold": g, "pred": p,
        })
    cols = ["idx", "doc", "zone", "class", "fixability", "sim", "fold_equal", "note", "gold", "pred"]
    with io.open(OUT, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for x in out:
            w.writerow({k: x[k] for k in cols})
    import collections
    c = collections.Counter(x["class"] for x in out)
    f2 = collections.Counter(x["fixability"] for x in out)
    print("wrote", OUT, len(out))
    for k, n in c.most_common():
        print("  %-36s %d" % (k, n))
    print("可修性:", dict(f2))
    print("fold_equal 且并非真值错:", sum(1 for x in out if x["fold_equal"]))


if __name__ == "__main__":
    main()
