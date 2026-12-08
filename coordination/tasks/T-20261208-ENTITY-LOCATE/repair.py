# -*- coding: utf-8 -*-
"""T-20261208-ENTITY-LOCATE / repair.py

输入 CSV 有一行 pred 内含未转义的换行（00568_taiikushi_30_0_30_1），把一条记录劈成两个
物理行。这里按「首字段是否是 cls 词」判定续行，重新拼回一条，并用标准 CSV 转义写回。

只改字段分隔/转义，不改任何字段内容。
"""
import csv
import io
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
INPUT = os.path.join(ROOT, "coordination", "eval", "tasks_inputs", "entity_rule_targets.csv")
CLS = {"数据集", "基金", "软件"}
NCOL = 10


def main():
    txt = io.open(INPUT, encoding="utf-8-sig").read()
    lines = [x for x in txt.split("\n") if x.strip()]
    head = next(csv.reader([lines[0]]))
    assert len(head) == NCOL, head

    recs, merged = [], 0
    for ln in lines[1:]:
        f = next(csv.reader([ln]))
        is_new = f and f[0].strip() in CLS and len(f) >= 4
        if is_new or not recs:
            if len(f) > NCOL:
                raise SystemExit("字段数 %d 超了: %r" % (len(f), ln[:100]))
            f = f + [""] * (NCOL - len(f))
            f.append("")                                # 末位留给续行
            recs.append(f)
        else:
            # 续行：拼到上一条的 pred（第 5 字段），用空格连接（原文是软换行）。
            # 续行本身可能带尾部空列（',,,,,'），只取第 1 字段的文本。
            recs[-1][4] = (recs[-1][4] + " " + (f[0] if f else "").strip()).strip()
            merged += 1
    recs = [r[:NCOL] for r in recs]

    with io.open(INPUT, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(head)
        w.writerows(recs)
    print("拼回续行 %d 处；共 %d 条记录 × %d 列" % (merged, len(recs), NCOL))
    for r in recs:
        if r[1] == "00568_taiikushi_30_0_30_1":
            print("  00568 gold=%r" % r[3][:90])
            print("        pred=%r" % r[4][:130])


if __name__ == "__main__":
    main()
