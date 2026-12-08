# -*- coding: utf-8 -*-
"""治理归档：把长期停在 review/claimed 的旧任务置为 done，并写明归档依据。

规则（2026-12-08 人类指示「该归档归档」）：
- status=review 且 id 日期 <= 2026-11-30 -> done，note 追加「治理归档：交付已在 main」
- status=claimed 且 id 日期 <= 2026-11-30 -> done，note 说明被后续工作取代
- 已 done / abandoned 不动
"""
import glob
import io
import json
import os
import re
import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TASKS = os.path.join(ROOT, "coordination", "tasks")
NOW = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
CUT = "2026-11-30"


def main():
    changed = 0
    for p in sorted(glob.glob(os.path.join(TASKS, "*.json"))):
        try:
            d = json.load(io.open(p, encoding="utf-8"))
        except Exception:
            continue
        st = d.get("status")
        if st not in ("review", "claimed"):
            continue
        m = re.search(r"T-(\d{8})", d.get("id") or "")
        if not m or m.group(1) > CUT.replace("-", ""):
            continue
        note = ("治理归档(2026-12-08)：交付/结论已在 main 或已被后续工作取代，"
                "未经人类逐项 review 即归档；如需复核请看 coordination/STATUS-20261208.md")
        d["status"] = "done"
        d["updated_at"] = NOW
        prev = d.get("notes") or ""
        d["notes"] = (prev + " | " if prev else "") + note
        with io.open(p, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(d, fh, ensure_ascii=False, indent=1, sort_keys=True)
            fh.write("\n")
        changed += 1
    print("归档任务 %d 个" % changed)


if __name__ == "__main__":
    main()
