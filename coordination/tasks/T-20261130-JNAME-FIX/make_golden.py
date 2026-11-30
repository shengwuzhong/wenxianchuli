# -*- coding: utf-8 -*-
"""P1-6: 把 golden 变更拆成两步写入 ——
  step1: 只把 journal/journal_en/volume/issue(及其连带的 quality.flags)换成新规则的值
  step2: 再同步 schema(body/normalized_body/funding/software/datasets/abstract 出处)
两次都保留 main 上 T-20261126-GOLDEN-REBASE 的 rebased_at/rebased_note 痕迹。
用法: python make_golden.py step1|step2   (cwd = 仓库根)
"""
import copy
import io
import json
import subprocess
import sys

WS = "workbuddy"
BASE = "2388a08"   # 集成分支(未拆 golden 前的完整快照)
DOCS = ["00170_arfe_56_3_56_124",
        "00580_mgkk_10_0_10_KJ00008993757",
        "00619_jjsidre_87_12_87_1103"]
JKEYS = ("journal", "journal_en", "volume", "issue", "quality", "quality_flags")
NEW_NOTE = ("T-20261130-JNAME-FIX: journal/volume/issue 重冻结(issue.py 第N巻/第N号 与 "
            "会期日期清洗); body/funding/software/datasets 的 schema 漂移另计")


def load_git(ref, doc):
    p = "golden/main/%s.json" % doc
    return json.loads(subprocess.check_output(["git", "show", "%s:%s" % (ref, p)]).decode("utf-8"))


def load_file(doc):
    with io.open("golden/main/%s.json" % doc, encoding="utf-8") as f:
        return json.load(f)


def save(doc, payload):
    with io.open("golden/main/%s.json" % doc, "w", encoding="utf-8") as f:
        f.write(json.dumps(payload, ensure_ascii=False, indent=1))


def step1():
    for doc in DOCS:
        m, b = load_git("main", doc), load_file(doc)
        v = copy.deepcopy(m)
        for k in JKEYS:
            if k in b["metadata"]:
                v["metadata"][k] = copy.deepcopy(b["metadata"][k])
        v["frozen_at"] = b["frozen_at"]
        v["frozen_by"] = "golden rebase (journal/vol/issue)"
        v["note"] = b["note"]
        save(doc, v)          # rebased_at/rebased_note 保留 main 的原值
        print("step1", doc, "journal=%s volume=%s issue=%s" % (
            (v["metadata"].get("journal") or {}).get("value"),
            (v["metadata"].get("volume") or {}).get("value"),
            (v["metadata"].get("issue") or {}).get("value")))


def step2():
    for doc in DOCS:
        m, b = load_git("main", doc), load_git(BASE, doc)   # b 取拆分前的原始快照
        v = copy.deepcopy(b)
        v["rebased_at"] = "2026-11-30"
        prev = m.get("rebased_note") or ""
        v["rebased_note"] = (prev + " ｜ " + NEW_NOTE) if prev else NEW_NOTE
        save(doc, v)
        print("step2", doc, "keys+=", sorted(set(b["metadata"]) - set(m["metadata"])))


if __name__ == "__main__":
    {"step1": step1, "step2": step2}[sys.argv[1]]()
