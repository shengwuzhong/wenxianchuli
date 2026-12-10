# -*- coding: utf-8 -*-
"""参考文献出版年修正（T-20261210-LLM-REFYEAR）。

归因（coordination/eval/refs_attrib.py）：58 篇参考文献值错里 46 篇是「年份取错」——
条目里出现多个 4 位数字时 `_year_pick` 选错（卷年/页码/致谢年份混入）。

做法：把该篇的参考文献条目原文按序交给 LLM，要它逐条给出出版年；程序校验
**该年份必须真实出现在这一条的原文里**，才允许改 `year` 字段。

默认 dry-run；--apply 才写。备份 coordination/backups/T-20261210-LLM-REFYEAR/<zone>/<doc>/。
"""
import argparse
import hashlib
import io
import json
import os
import re
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
import direct_accuracy as da  # noqa: E402

TASK = "T-20261210-LLM-REFYEAR"
BACKUP = os.path.join(ROOT, "coordination", "backups", TASK)
AUDIT = os.path.join(ROOT, "coordination", "audit", "20261210-llm-refyear.jsonl")
ROOTS = (("A", os.path.join(ROOT, "out")), ("B", os.path.join(ROOT, "zones", "zone_b", "out")))
MAX_ENTRIES = 80
MAX_CHARS = 14000
PROMPT_SYS = "你是文献著录解析器。只输出 JSON。"
PROMPT_TPL = """下面是同一篇论文的参考文献条目（按顺序编号，原文含 OCR 噪声）。

请为**每一条**给出它的**出版年份**（4 位数字，如 1998）；判断不了就给 null。
注意：不要把卷号、期号、页码、DOI、访问日期、课题号当成出版年。

只输出一个 JSON 数组，长度必须等于条目数：
[1998, null, 2005, ...]

条目：
{items}
"""


def sha(fp):
    with io.open(fp, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def val(meta, key):
    v = (meta or {}).get(key)
    return v.get("value") if isinstance(v, dict) else v


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--docs", default="")
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    import ner_lite  # noqa: E402
    cfg = json.load(io.open(os.path.join(ROOT, "channels.json"), encoding="utf-8")).get("llm") or {}
    if not (os.environ.get("KCI_ZJLAB_KEY") or os.environ.get("KCI_LLM_KEY")):
        fp = os.path.join(ROOT, ".zjlab.key")
        if os.path.isfile(fp):
            os.environ["KCI_ZJLAB_KEY"] = io.open(fp, encoding="utf-8").read().strip()
    model = ner_lite.make_model(cfg)
    docs = [x.strip() for x in a.docs.split(",") if x.strip()]
    if not docs:
        fp = os.path.join(ROOT, "coordination", "tasks", TASK, "docs.txt")
        docs = [x.strip() for x in io.open(fp, encoding="utf-8") if x.strip()]
    todo = []
    for doc in docs:
        dd = zone = None
        for z, root in ROOTS:
            if os.path.isfile(os.path.join(root, doc, "metadata.json")):
                dd, zone = os.path.join(root, doc), z
                break
        if dd is None:
            continue
        meta = json.load(io.open(os.path.join(dd, "metadata.json"), encoding="utf-8"))
        refs = val(meta, "references")
        if not isinstance(refs, list) or not refs:
            continue
        items, keep = [], []
        for i, e in enumerate(refs[:MAX_ENTRIES]):
            raw = str((e or {}).get("raw") or "").strip() if isinstance(e, dict) else str(e)
            if not raw:
                continue
            items.append("[%d] %s" % (i, raw[:300]))
            keep.append(i)
            if sum(len(x) for x in items) > MAX_CHARS:
                break
        if not items:
            continue
        try:
            out = model(PROMPT_TPL.format(items="\n".join(items)))
        except Exception as ex:
            print("  LLM 失败 %s: %s" % (doc, str(ex)[:40]))
            continue
        m = re.search(r"\[.*\]", out or "", re.S)
        if not m:
            continue
        try:
            years = json.loads(m.group(0))
        except Exception:
            continue
        if not isinstance(years, list) or len(years) != len(keep):
            continue
        changes = []
        for pos, idx in enumerate(keep):
            y = years[pos]
            if not isinstance(y, (int, str)):
                continue
            ys = re.sub(r"\D", "", str(y))
            if len(ys) != 4 or not (1850 <= int(ys) <= 2035):
                continue
            e = refs[idx]
            if not isinstance(e, dict):
                continue
            raw = str(e.get("raw") or "")
            if ys not in raw:            # 必须在这一条原文里出现
                continue
            if str(e.get("year") or "") == ys:
                continue
            changes.append((idx, str(e.get("year") or ""), ys))
        if changes:
            todo.append((zone, doc, dd, changes, model.model_name))
    print("可修年份 %d 篇（%d 条）" % (len(todo), sum(len(x[3]) for x in todo)))
    for z, d, _dd, ch, _m in todo[:12]:
        print("  %-46s %d 条 | %s" % (d[:46], len(ch),
                                     ", ".join("%s->%s" % (a1 or "-", b) for _i, a1, b in ch[:4])))
    if not a.apply:
        print("(dry-run，加 --apply 才写)")
        return
    man = {"task": TASK, "created": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
           "model": "zjlab/DeepSeek-V4.1-Flash", "docs": []}
    done = 0
    for zone, doc, dd, changes, _m in todo:
        fp = os.path.join(dd, "metadata.json")
        bdir = os.path.join(BACKUP, zone, doc)
        os.makedirs(bdir, exist_ok=True)
        import shutil
        shutil.copy2(fp, os.path.join(bdir, "metadata.json"))
        man["docs"].append({"doc": doc, "zone": zone, "n": len(changes),
                            "sha256": sha(os.path.join(bdir, "metadata.json"))})
        meta = json.load(io.open(fp, encoding="utf-8"))
        refs = val(meta, "references")
        for idx, _o, ys in changes:
            if isinstance(refs[idx], dict):
                refs[idx]["year"] = ys
        if isinstance(meta.get("references"), dict):
            meta["references"]["value"] = refs
        else:
            meta["references"] = refs
        tmp = fp + ".tmp"
        with io.open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(meta, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, fp)
        done += 1
    with io.open(os.path.join(BACKUP, "MANIFEST.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(man, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")
    with io.open(os.path.join(BACKUP, "RESTORE.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# 恢复 %s\n\n只改了 references[*].year，且新年份必须在该条原文出现。\n\n"
                 "把 `coordination/backups/%s/<zone>/<doc>/metadata.json` 复制回对应 out 目录即可。\n"
                 % (TASK, TASK))
    os.makedirs(os.path.dirname(AUDIT), exist_ok=True)
    with io.open(AUDIT, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps({"ts": datetime.now().astimezone().isoformat(timespec="seconds"),
                             "task": TASK, "applied": done, "model": man["model"],
                             "backup": os.path.relpath(BACKUP, ROOT)}, ensure_ascii=False) + "\n")
    print("APPLY %d 篇; 备份 %s" % (done, BACKUP))


if __name__ == "__main__":
    main()
