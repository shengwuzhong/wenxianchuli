# -*- coding: utf-8 -*-
"""生成交给 WorkBuddy 的 4 个任务单（coordination/tasks/T-20261207-*.json）。"""
import io
import json
import os
import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TASKS = os.path.join(ROOT, "coordination", "tasks")
NOW = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
COMMON_FORBIDDEN = ["metapy/m3.py", "unify.py", "channels.local.json", "out/", "uploads/", "inbox/"]
COMMON_NOTE = ("规则: 只在自己的分支 agent/workbuddy/<task> 上工作, 禁止直推 main; "
               "交付时写 coordination/reviews/<task>.json(verdict=approve/request_changes); "
               "不改 metapy/refs.py 与 metapy/cspan.py(Integrator 正在改)。")

SPECS = [
    {
        "id": "T-20261207-CITE-EXTRA-REVIEW",
        "title": "引文「多余」标记归因采样（40 篇）",
        "priority": "P0",
        "allowed_files": ["coordination/eval/cite_extra_review.csv",
                          "coordination/eval/tasks_inputs/",
                          "coordination/tasks/T-20261207-CITE-EXTRA-REVIEW/",
                          "coordination/reviews/T-20261207-CITE-EXTRA-REVIEW.json"],
        "acceptance": [
            "覆盖 cite_extra_targets.csv 中 extra_n 最大的 40 篇",
            "每条多余标记分类：①图/表/式号 ②作者/机构上标 ③页位/年份残留 ④gold 未标(实为真引文) ⑤其它",
            "每类 >=3 个实例，附前后 20 字上下文",
            "给出结论：哪几类可规则过滤、哪几类不可",
        ],
        "notes": "输入: coordination/eval/tasks_inputs/cite_extra_targets.csv（107 篇池，按 extra_n 降序）。"
                 "输出 CSV 列: doc,page,marker,kind,context,category,evidence。"
                 "这是 Integrator 下一步写过滤规则的唯一依据，分类要可复核。",
    },
    {
        "id": "T-20261207-GOLD-CITE-30",
        "title": "gold 引文句标注补全（30 篇，pass/fail 各半）",
        "priority": "P0",
        "allowed_files": ["coordination/eval/gold_cite_complete_30.json",
                          "coordination/eval/gold_cite_spec.md",
                          "coordination/eval/tasks_inputs/",
                          "coordination/tasks/T-20261207-GOLD-CITE-30/",
                          "coordination/reviews/T-20261207-GOLD-CITE-30.json"],
        "acceptance": [
            "30 篇逐页核对，citation_spans 补成「正文全部标记的完整清单」",
            "上标(^{n)}、[n]、<sup>)与作者-年(著者 [年]、著者（年）)都收；页位(p.13/pp.4-5)不带",
            "与现有 eval16_gold 的差异逐条说明（新增/近似/判定理由）",
            "产出 gold_cite_spec.md 写明填写规范，供后续扩标复用",
        ],
        "notes": "输入: coordination/eval/tasks_inputs/gold_cite_30.csv（strict_ok 各 15）。"
                 "这是把「引文句」指标从抽样口径变成可信口径的前提。",
    },
    {
        "id": "T-20261207-ABS-MISSING-86",
        "title": "摘要「没抽到」归因（86 篇）",
        "priority": "P1",
        "allowed_files": ["coordination/eval/abs_missing_86.csv",
                          "metapy/abs.py",
                          "test_abs*.py",
                          "coordination/tasks/T-20261207-ABS-MISSING-86/",
                          "coordination/reviews/T-20261207-ABS-MISSING-86.json"],
        "acceptance": [
            "对 tasks_inputs/abs_missing_86.csv 全部 86 篇填 verdict：无摘要/图片里/规则漏抽",
            "规则漏抽的给出页码与行号线索",
            "三类计数 + >=10 条可修样例",
            "若改 metapy/abs.py：附单测，且不改动其它字段",
        ],
        "notes": "摘要 gold 29.8%，其中「没抽到」86 篇。先判定是 OCR 侧还是规则侧，再决定改谁。",
    },
    {
        "id": "T-20261207-GUI-FIELD-SOURCE",
        "title": "GUI 字段来源可视化（卷/期来源标签 + 冲突角标）",
        "priority": "P1",
        "allowed_files": ["webapp.py", "app.js", "static/", "viewer.py",
                          "coordination/eval/tasks_inputs/",
                          "coordination/tasks/T-20261207-GUI-FIELD-SOURCE/",
                          "coordination/reviews/T-20261207-GUI-FIELD-SOURCE.json"],
        "acceptance": [
            "卷/期来源显示中文标签：header_bare=页眉(OCR)、filename=文件名、tongkwan_issue=通巻号、"
            "ledger=同刊账本、regex=正则、none/空=未取到",
            "不同来源用不同颜色，文件名来源要有「非 OCR」提示",
            "qc/audit 有冲突键时显示角标（volume_conflict / issue_dropped_same_as_volume）",
            "6 篇样例逐篇截图，显示正确",
        ],
        "notes": "样例: coordination/eval/tasks_inputs/gui_field_source_samples.csv。"
                 "QC 冲突分支暂不做，等 QC A/B 方案定。",
    },
]


def main():
    for s in SPECS:
        task = {
            "id": s["id"], "title": s["title"], "priority": s["priority"],
            "owner": "workbuddy", "status": "claimed",
            "depends_on": [], "allowed_files": s["allowed_files"],
            "forbidden": COMMON_FORBIDDEN, "allow_frozen": [],
            "branch": "agent/workbuddy/" + s["id"],
            "base_commit": "40d47b6",
            "acceptance": s["acceptance"], "handoff_to": "deepseek",
            "notes": s["notes"] + " " + COMMON_NOTE,
            "created_at": NOW, "updated_at": NOW,
        }
        p = os.path.join(TASKS, s["id"] + ".json")
        with io.open(p, "w", encoding="utf-8", newline="\n") as f:
            json.dump(task, f, ensure_ascii=False, indent=1, sort_keys=True)
            f.write("\n")
        print("written:", s["id"])


if __name__ == "__main__":
    main()
