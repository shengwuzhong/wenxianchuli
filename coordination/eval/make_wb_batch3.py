# -*- coding: utf-8 -*-
"""派发 1 个琐碎任务给 WB：作者/机构「可规则修」子集的逐篇定位单。"""
import csv
import io
import json
import os
import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
INP = os.path.join(ROOT, "coordination", "eval", "tasks_inputs")
TASKS = os.path.join(ROOT, "coordination", "tasks")
NOW = datetime.datetime.now().astimezone().isoformat(timespec="seconds")

TASK_ID = "T-20261208-AUTHOR-AFFIL-LOCATE"


def main():
    rows = []
    for name, cls in (("author_40_review.csv", "作者"), ("affil_40_review.csv", "机构")):
        p = os.path.join(ROOT, "coordination", "eval", name)
        if not os.path.isfile(p):
            continue
        for r in csv.DictReader(io.open(p, encoding="utf-8-sig")):
            if (r.get("fix") or "").strip() != "规则":
                continue
            rows.append({
                "cls": cls, "doc": r.get("doc", ""), "zone": r.get("zone", "A"),
                "gold": (r.get("gold") or "").replace("\n", " ")[:200],
                "pred": (r.get("pred") or "").replace("\n", " ")[:200],
                "miss": (r.get("miss") or "")[:120], "extra": (r.get("extra") or "")[:120],
                "primary": (r.get("primary") or "")[:24],
            })
    os.makedirs(INP, exist_ok=True)
    outp = os.path.join(INP, "author_affil_rule_targets.csv")
    with io.open(outp, "w", encoding="utf-8", newline="\n") as f:
        f.write("cls,doc,zone,primary,gold,pred,miss,extra,block_uid,page,offending,note\n")
        for r in rows:
            f.write("%s,%s,%s,%s,%s,%s,%s,%s,,,,,\n" % (
                r["cls"], r["doc"], r["zone"], r["primary"], r["gold"].replace(",", "，"),
                r["pred"].replace(",", "，"), r["miss"].replace(",", "，"),
                r["extra"].replace(",", "，")))
    print("  输入清单 %d 行 -> %s" % (len(rows), outp))

    task = {
        "id": TASK_ID,
        "title": "作者/机构「可规则修」子集逐篇定位单",
        "priority": "P0", "owner": "workbuddy", "status": "claimed", "depends_on": [],
        "allowed_files": ["coordination/eval/tasks_inputs/author_affil_rule_targets.csv",
                          "coordination/tasks/%s/" % TASK_ID,
                          "coordination/reviews/%s.json" % TASK_ID],
        "forbidden": ["metapy/m3.py", "unify.py", "channels.local.json", "out/", "uploads/",
                      "inbox/", "metapy/front.py", "metapy/common.py", "metapy/refs.py",
                      "metapy/cspan.py", "metapy/abs.py"],
        "allow_frozen": [],
        "branch": "agent/workbuddy/" + TASK_ID,
        "base_commit": "7061846",
        "acceptance": [
            "对 author_affil_rule_targets.csv 每行填 block_uid/page/offending/note",
            "block_uid 必须能在该篇 unified/page_*.json 里定位到原文块",
            "按错因汇总计数：漏切 / 粘连截断 / 上标残留 / 机构串含职称 / 英文名顺序 / 其它",
            "给出结论：每类应改哪个函数（metapy/front.py 的哪一段）",
        ],
        "handoff_to": "deepseek",
        "notes": ("输入 coordination/eval/tasks_inputs/author_affil_rule_targets.csv"
                  "（已从 WB 自己的 40+40 分类里筛出 fix=规则 的行）。"
                  "Integrator 据此改 metapy/front.py；WB 不改代码。"
                  "规则: 只推 agent/workbuddy/<task> 分支, 禁止直推 main; 交付带 review json。"),
        "created_at": NOW, "updated_at": NOW,
    }
    with io.open(os.path.join(TASKS, TASK_ID + ".json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(task, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")
    print("  任务单:", TASK_ID)


if __name__ == "__main__":
    main()
