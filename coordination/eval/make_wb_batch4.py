# -*- coding: utf-8 -*-
"""派发 T-20261208-TITLE-RULE-LOCATE：标题 59 篇里 fixability=规则 的逐篇定位单。"""
import csv
import io
import json
import os
import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
INP = os.path.join(ROOT, "coordination", "eval", "tasks_inputs")
TASKS = os.path.join(ROOT, "coordination", "tasks")
NOW = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
TASK_ID = "T-20261208-TITLE-RULE-LOCATE"


def main():
    src = os.path.join(ROOT, "coordination", "eval", "title_wrong_59_review.csv")
    rows = [r for r in csv.DictReader(io.open(src, encoding="utf-8-sig"))
            if (r.get("fixability") or "").strip() == "规则"]
    os.makedirs(INP, exist_ok=True)
    outp = os.path.join(INP, "title_rule_targets.csv")
    with io.open(outp, "w", encoding="utf-8", newline="\n") as f:
        f.write("doc,zone,class,sim,gold,pred,block_uid,page,offending,expect_fix,note\n")
        for r in rows:
            f.write("%s,%s,%s,%s,%s,%s,,,,,,\n" % (
                r.get("doc", ""), r.get("zone", "A"), (r.get("class") or "").replace(",", "，"),
                r.get("sim", ""), (r.get("gold") or "").replace(",", "，")[:180],
                (r.get("pred") or "").replace(",", "，")[:180]))
    print("  输入清单 %d 行 -> %s" % (len(rows), outp))

    task = {
        "id": TASK_ID, "title": "标题「可规则修」子集逐篇定位单",
        "priority": "P1", "owner": "workbuddy", "status": "claimed", "depends_on": [],
        "allowed_files": ["coordination/eval/tasks_inputs/title_rule_targets.csv",
                          "coordination/tasks/%s/" % TASK_ID,
                          "coordination/reviews/%s.json" % TASK_ID],
        "forbidden": ["metapy/m3.py", "unify.py", "channels.local.json", "out/", "uploads/",
                      "inbox/", "metapy/front.py", "metapy/issue.py", "metapy/common.py",
                      "metapy/refs.py", "metapy/cspan.py", "metapy/abs.py"],
        "allow_frozen": [], "branch": "agent/workbuddy/" + TASK_ID, "base_commit": "2d8e6ee",
        "acceptance": [
            "对 title_rule_targets.csv 每行填 block_uid/page/offending/expect_fix/note",
            "block_uid 必须能在该篇 unified/page_*.json 定位",
            "按错因汇总（栏目标签/会议信息/副标题丢失/英文题名误取/截断残行/其它）计数",
            "结论：每类应改 metapy/issue.py 还是 else 哪一段",
        ],
        "handoff_to": "deepseek",
        "notes": ("输入 coordination/eval/tasks_inputs/title_rule_targets.csv"
                  "（从 WB 自己的 title_wrong_59 分类里筛 fixability=规则）。"
                  "Integrator 据此改 issue.py；WB 不改代码。"
                  "规则: 只推 agent/workbuddy/<task>, 禁止直推 main; 交付带 review json。"),
        "created_at": NOW, "updated_at": NOW,
    }
    with io.open(os.path.join(TASKS, TASK_ID + ".json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(task, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")
    print("  任务单:", TASK_ID)


if __name__ == "__main__":
    main()
