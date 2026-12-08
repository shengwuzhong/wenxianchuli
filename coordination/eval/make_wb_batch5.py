# -*- coding: utf-8 -*-
"""派发 T-20261208-ENTITY-LOCATE：数据集/基金/软件 值错逐篇定位单。"""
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

INP = os.path.join(ROOT, "coordination", "eval", "tasks_inputs")
TASKS = os.path.join(ROOT, "coordination", "tasks")
NOW = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
TASK_ID = "T-20261208-ENTITY-LOCATE"


def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"), encoding="utf-8"))
    rows = []
    for d in gold.get("docs") or []:
        pres = d.get("presence") or {}
        for cls, gfield, pfield in (("数据集", "datasets", "datasets"),
                                    ("基金", "funding", "funding"),
                                    ("软件", "software", "software")):
            if pres.get(cls) != "present":
                continue
            gv = d.get(gfield)
            if not da.els(gv):
                continue
            fp = os.path.join(da.ROOTS[d["zone"]], d["doc"], "metadata.json")
            if not os.path.isfile(fp):
                continue
            meta = json.load(io.open(fp, encoding="utf-8"))
            pv = da.val(meta, pfield)
            if da.same(cls, gv, pv):
                continue
            rows.append({
                "cls": cls, "doc": d["doc"], "zone": d["zone"],
                "gold": " | ".join(str(x) for x in da.els(gv))[:200].replace(",", "，"),
                "pred": " | ".join(str(x) for x in da.els(pv))[:200].replace(",", "，"),
            })
    os.makedirs(INP, exist_ok=True)
    outp = os.path.join(INP, "entity_rule_targets.csv")
    with io.open(outp, "w", encoding="utf-8", newline="\n") as f:
        f.write("cls,doc,zone,gold,pred,block_uid,page,offending,expect_fix,note\n")
        for r in rows:
            f.write("%s,%s,%s,%s,%s,,,,,\n" % (r["cls"], r["doc"], r["zone"], r["gold"], r["pred"]))
    from collections import Counter
    print("  输入清单 %d 行 -> %s" % (len(rows), outp))
    print("  分布:", dict(Counter(r["cls"] for r in rows)))

    task = {
        "id": TASK_ID, "title": "数据集/基金/软件 值错逐篇定位单",
        "priority": "P1", "owner": "workbuddy", "status": "claimed", "depends_on": [],
        "allowed_files": ["coordination/eval/tasks_inputs/entity_rule_targets.csv",
                          "coordination/tasks/%s/" % TASK_ID,
                          "coordination/reviews/%s.json" % TASK_ID],
        "forbidden": ["metapy/m3.py", "unify.py", "channels.local.json", "out/", "uploads/",
                      "inbox/", "metapy/front.py", "metapy/issue.py", "metapy/common.py",
                      "metapy/refs.py", "metapy/cspan.py", "metapy/abs.py", "metapy/entity.py"],
        "allow_frozen": [], "branch": "agent/workbuddy/" + TASK_ID, "base_commit": "280b918",
        "acceptance": [
            "对 entity_rule_targets.csv 每行填 block_uid/page/offending（原文里的实际表述）/expect_fix",
            "按错因分类：值截断 / 多值粘连 / 命中错误行 / 语种混用 / 应判无(源缺失) / 其它",
            "给出结论：每类应改 metapy/entity.py 的哪一段",
            "标注哪些是「gold 本身有问题」（查无实据）",
        ],
        "handoff_to": "deepseek",
        "notes": ("输入 coordination/eval/tasks_inputs/entity_rule_targets.csv"
                  "（数据集/基金/软件 三类值错，来自 gold 实测）。"
                  "Integrator 据此改 metapy/entity.py；WB 不改代码。"
                  "规则: 只推 agent/workbuddy/<task>, 禁止直推 main; 交付带 review json。"),
        "created_at": NOW, "updated_at": NOW,
    }
    with io.open(os.path.join(TASKS, TASK_ID + ".json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(task, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")
    print("  任务单:", TASK_ID)


if __name__ == "__main__":
    main()
