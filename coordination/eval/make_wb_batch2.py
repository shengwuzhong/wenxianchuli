# -*- coding: utf-8 -*-
"""派发 3 个琐碎任务给 WB：生成输入清单 + 任务单。"""
import csv
import io
import json
import os
import sys
import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
import direct_accuracy as da  # noqa: E402

EV = os.path.join(ROOT, "coordination", "eval")
INP = os.path.join(EV, "tasks_inputs")
TASKS = os.path.join(ROOT, "coordination", "tasks")
NOW = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
FORBID = ["metapy/m3.py", "unify.py", "channels.local.json", "out/", "uploads/", "inbox/",
          "metapy/refs.py", "metapy/cspan.py", "metapy/abs.py"]
RULE = ("规则: 只推 agent/workbuddy/<task> 分支, 禁止直推 main; 交付带 "
        "coordination/reviews/<task>.json; 不碰 metapy/refs.py、cspan.py、abs.py(Integrator 在改)。")


def gen_abs_25():
    rows = list(csv.DictReader(io.open(os.path.join(EV, "abs_missing_86.csv"), encoding="utf-8-sig")))
    pick = [r for r in rows if r["verdict"] == "规则漏抽"]
    p = os.path.join(INP, "abs_rule_miss_targets.csv")
    with io.open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write("doc,zone,citable_rule,pages,pred_abs_len,pred_abs_en_len,block_uid,expect_start,note\n")
        for r in pick:
            f.write("%s,%s,%s,%s,%s,%s,,,,,\n" % (
                r["doc"], r["zone"], (r["citable_rule"] or "").replace(",", "，")[:160],
                r.get("pages", ""), r.get("pred_abs_len", ""), r.get("pred_abs_en_len", "")))
    print("  abs_rule_miss_targets.csv %d 行" % len(pick))
    return len(pick)


def gen_missing_90():
    d = json.load(io.open(os.path.join(EV, "gold_cite_complete_30.json"), encoding="utf-8"))
    rows = []
    for doc, v in d.items():
        for k in (v.get("missing_vs_gold") or []):
            rows.append((doc, v.get("zone", "A"), k))
    p = os.path.join(INP, "goldcite_missing_vs_gold.csv")
    with io.open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write("doc,zone,missing_key,verdict,evidence\n")
        for doc, zone, k in rows:
            f.write("%s,%s,%s,,\n" % (doc, zone, k))
    print("  goldcite_missing_vs_gold.csv %d 行" % len(rows))
    return len(rows)


def gen_gui_20():
    gold = json.load(io.open(os.path.join(EV, "eval16_gold.json"), encoding="utf-8"))
    docs = [d for d in gold["docs"] if (d.get("presence") or {}).get("卷") == "present"]
    docs.sort(key=lambda d: d["doc"])
    pick = docs[::max(1, len(docs) // 20)][:20]
    p = os.path.join(INP, "gui_badge_blind20.csv")
    with io.open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write("doc,zone,vol_source,iss_source,expect_badge,actual_badge,verdict\n")
        for d in pick:
            fp = os.path.join(da.ROOTS[d["zone"]], d["doc"], "metadata.json")
            vs = isr = ""
            if os.path.isfile(fp):
                m = json.load(io.open(fp, encoding="utf-8"))
                for fld, slot in (("volume", "vol"), ("issue", "iss")):
                    v = m.get(fld) or {}
                    src = (v.get("confidence") or {}).get("source") if isinstance(v, dict) else ""
                    if slot == "vol":
                        vs = src or ""
                    else:
                        isr = src or ""
            f.write("%s,%s,%s,%s,,,\n" % (d["doc"], d["zone"], vs, isr))
    print("  gui_badge_blind20.csv %d 行" % len(pick))
    return len(pick)


SPECS = [
    {"id": "T-20261207-ABS-25-LOCATE",
     "title": "摘要 25 篇「规则漏抽」逐篇定位单",
     "priority": "P0",
     "allowed_files": ["coordination/eval/abs_rule_miss_targets.csv",
                       "coordination/tasks/T-20261207-ABS-25-LOCATE/",
                       "coordination/reviews/T-20261207-ABS-25-LOCATE.json"],
     "acceptance": ["25 篇逐篇填 block_uid 与 expect_start（摘要首句原文前 30 字）",
                    "标出被误当成摘要的块（作者行/关键词行/正文首段）",
                    "给出「摘要头缺失/粘连/边界错」三分类计数"],
     "notes": "输入 tasks_inputs/abs_rule_miss_targets.csv（25 行，来自 WB 自己的 ABS 归因）。"
              "Integrator 据此改 metapy/abs.py，不需要 WB 改代码。"},
    {"id": "T-20261207-GOLDCITE-MISS90",
     "title": "gold 引文补全的 90 条 missing_vs_gold 判定",
     "priority": "P0",
     "allowed_files": ["coordination/eval/goldcite_missing_vs_gold.csv",
                       "coordination/tasks/T-20261207-GOLDCITE-MISS90/",
                       "coordination/reviews/T-20261207-GOLDCITE-MISS90.json"],
     "acceptance": ["90 条逐条判：gold 抽样遗漏 / WB 漏收 / 形态差异(如 8,10 与 8、10)",
                    "漏收的给出现位置（页码+上下文 20 字）",
                    "三分类计数 + 结论（基准是否可用）"],
     "notes": "输入 tasks_inputs/goldcite_missing_vs_gold.csv。这决定 gold_cite_complete_30 能否"
              "作为引文召回的可信基准。"},
    {"id": "T-20261207-GUI-BADGE-BLIND20",
     "title": "来源标签/冲突角标盲测 20 篇",
     "priority": "P1",
     "allowed_files": ["coordination/eval/gui_badge_blind20.csv",
                       "coordination/tasks/T-20261207-GUI-BADGE-BLIND20/",
                       "coordination/reviews/T-20261207-GUI-BADGE-BLIND20.json"],
     "acceptance": ["20 篇逐篇截图 + 填 actual_badge 与 verdict(对/错/该有没显示)",
                    "列出错判的具体形态（如 通巻角标缺失、来源颜色错）",
                    "汇总：正确率、错误类型计数"],
     "notes": "输入 tasks_inputs/gui_badge_blind20.csv（20 篇，含卷/期来源）。"
              "只看显示正确性，不改代码；发现问题的由 Integrator 修 viewer.py。"},
]


def main():
    os.makedirs(INP, exist_ok=True)
    gen_abs_25()
    gen_missing_90()
    gen_gui_20()
    for s in SPECS:
        task = {"id": s["id"], "title": s["title"], "priority": s["priority"],
                "owner": "workbuddy", "status": "claimed", "depends_on": [],
                "allowed_files": s["allowed_files"], "forbidden": FORBID, "allow_frozen": [],
                "branch": "agent/workbuddy/" + s["id"], "base_commit": "50c46ba",
                "acceptance": s["acceptance"], "handoff_to": "deepseek",
                "notes": s["notes"] + " " + RULE, "created_at": NOW, "updated_at": NOW}
        with io.open(os.path.join(TASKS, s["id"] + ".json"), "w", encoding="utf-8", newline="\n") as f:
            json.dump(task, f, ensure_ascii=False, indent=1, sort_keys=True)
            f.write("\n")
        print("task:", s["id"])


if __name__ == "__main__":
    main()
