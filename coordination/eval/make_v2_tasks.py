# -*- coding: utf-8 -*-
"""V2 计划落地：写 WB 任务单 + 我的 review + 任务状态。"""
import io
import json
import os
import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TASKS = os.path.join(ROOT, "coordination", "tasks")
REVIEWS = os.path.join(ROOT, "coordination", "reviews")
NOW = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
FORBID = ["metapy/m3.py", "unify.py", "channels.local.json", "out/", "uploads/", "inbox/",
          "metapy/refs.py", "metapy/cspan.py"]
RULE = ("规则: 只推 agent/workbuddy/<task> 分支, 禁止直推 main; 交付带 "
        "coordination/reviews/<task>.json; 不碰 metapy/refs.py 与 metapy/cspan.py(Integrator 在改)。")

SPECS = [
    {
        "id": "T-20261207-REF-ZERO-19",
        "title": "19 篇 references=0 逐篇判定（源缺失/图片/规则漏抽）",
        "priority": "P0",
        "allowed_files": ["coordination/eval/ref_zero_19_review.csv",
                          "coordination/tasks/T-20261207-REF-ZERO-19/",
                          "coordination/reviews/T-20261207-REF-ZERO-19.json"],
        "acceptance": [
            "19 篇逐篇给 verdict：源无文献表 / 文献在图片 / 规则漏抽（给页码与块号）",
            "规则漏抽的附 20 字上下文与切分失败点",
            "给出结论：哪几篇应当改判「源缺失」而不是继续修规则",
        ],
        "notes": "输入: coordination/eval/refs_zero_targets.csv（由 Integrator 生成）。"
                 "这是参考文献从 57.3% 往上走的最后一段路，先判性质再改代码。",
    },
    {
        "id": "T-20261207-TITLE-WRONG-59",
        "title": "标题 59 篇值错分类（占位/副标题/英文混入/残行）",
        "priority": "P1",
        "allowed_files": ["coordination/eval/title_wrong_59_review.csv",
                          "coordination/tasks/T-20261207-TITLE-WRONG-59/",
                          "coordination/reviews/T-20261207-TITLE-WRONG-59.json"],
        "acceptance": [
            "59 篇逐篇给错因类别：占位/会议信息混入/副标题丢失/英文题名误取/截断残行/其它",
            "每类 >=3 个实例，附 gold 与 pred 原文对照",
            "结论：哪几类可用规则修，哪几类需要改版面判定",
        ],
        "notes": "输入: coordination/eval/title_wrong_targets.csv。标题 78.1% 是剩余最大的规则类缺口之一。",
    },
    {
        "id": "T-20261207-AUTHOR-AFFIL-40",
        "title": "作者/机构各 40 篇值错分类",
        "priority": "P1",
        "allowed_files": ["coordination/eval/author_affil_40_review.csv",
                          "coordination/tasks/T-20261207-AUTHOR-AFFIL-40/",
                          "coordination/reviews/T-20261207-AUTHOR-AFFIL-40.json"],
        "acceptance": [
            "作者、机构各 40 篇，逐篇标错因（上标未归一/机构串残留/多人漏切/英文名顺序/脚注混入/其它）",
            "每类 >=3 实例，附对照",
            "给出「可规则修 / 需版面修 / 源缺失」三分类计数",
        ],
        "notes": "输入: coordination/eval/author_affil_targets.csv。作者 68.1%、机构 70.3%，是 W2 的主要目标。",
    },
]


def main():
    # 1) WB 任务单
    for s in SPECS:
        task = {"id": s["id"], "title": s["title"], "priority": s["priority"],
                "owner": "workbuddy", "status": "claimed", "depends_on": [],
                "allowed_files": s["allowed_files"], "forbidden": FORBID, "allow_frozen": [],
                "branch": "agent/workbuddy/" + s["id"], "base_commit": "cf562c3",
                "acceptance": s["acceptance"], "handoff_to": "deepseek",
                "notes": s["notes"] + " " + RULE, "created_at": NOW, "updated_at": NOW}
        with io.open(os.path.join(TASKS, s["id"] + ".json"), "w", encoding="utf-8", newline="\n") as f:
            json.dump(task, f, ensure_ascii=False, indent=1, sort_keys=True)
            f.write("\n")
        print("task written:", s["id"])

    # 2) 我对 CITE-EXTRA-REVIEW 的复核结论
    rev = {
        "task": "T-20261207-CITE-EXTRA-REVIEW",
        "reviewer": "deepseek", "owner": "workbuddy", "date": "2026-12-07",
        "verdict": "approve",
        "checks": {
            "scope_match": True,
            "csv_complete": True,
            "distribution_sums": True,
            "spot_check": "随机 30 条，marker 100% 可在其声称的原文页定位",
            "no_code_touched": True,
        },
        "evidence": ("786 行；分布 4b=524/4a=208/5=25/6=15/3=7/2=7/1=0，合计 786 ✓；"
                     "Integrator 独立抽查 30 条：30/30 命中原文页。"),
        "key_finding_accepted": "93.2% 的「多余」是真引文，gold 未标是根因；可安全过滤仅 39 条(5.0%)。",
        "consequence": "引文句以召回率为考核指标；严格全等降为参考；多余率单独压。",
        "must_fix": [],
        "follow_up": ["25 条参考文献区条目由 Integrator 在 cspan 过滤（本轮已列入 V2 计划）"],
    }
    with io.open(os.path.join(REVIEWS, "T-20261207-CITE-EXTRA-REVIEW.json"), "w",
                 encoding="utf-8", newline="\n") as f:
        json.dump(rev, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")
    print("review written: T-20261207-CITE-EXTRA-REVIEW")


if __name__ == "__main__":
    main()
