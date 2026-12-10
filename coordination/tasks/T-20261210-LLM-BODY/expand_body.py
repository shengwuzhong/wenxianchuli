# -*- coding: utf-8 -*-
"""正文（body）定位修复（T-20261210-LLM-BODY）。

问题：`body` 有时是**摘要区/英文题名/公式**起头（00046 / 00124 / 00052 实证），
与真正的正文（緒言・はじめに 之后）错位；`same()` 要求 gold 片段出现在 body 里，因此判错。

做法：让 LLM 只做一件事——从全文里指出「本文第一段」的开头原文片段（≤60 字），
程序按该片段在原文中定位，从那里起截 6000 字作为新 body。

硬闸：
  1. 片段必须能在原文（unified 全文）里定位；
  2. 新 body 必须包含该片段，且长度 ≥ 500；
  3. 当前 body 里**不含**该片段（否则说明已经没问题，不动）；
  4. 只写 body 一个字段。

默认 dry-run；--apply 才写。备份 coordination/backups/T-20261210-LLM-BODY/<zone>/<doc>/。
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

TASK = "T-20261210-LLM-BODY"
BACKUP = os.path.join(ROOT, "coordination", "backups", TASK)
AUDIT = os.path.join(ROOT, "coordination", "audit", "20261210-llm-body.jsonl")
ROOTS = (("A", os.path.join(ROOT, "out")), ("B", os.path.join(ROOT, "zones", "zone_b", "out")))
BODY_LEN = 6000
PROMPT_SYS = "你是日文学术论文的结构助手。只输出 JSON。"
PROMPT_TPL = """下面是一篇日文论文的正文文本（已按阅读顺序拼接）。

请找出**本文第一段**（通常是「1 はじめに」「緒言」「I. 緒言」「背景」等小节之后的第一个自然段），
返回它**开头的 40~60 个字符**，必须与原文逐字一致（不要改写、不要加省略号）。

注意：不要返回摘要（要旨/概要/Abstract）、关键词、作者/机构、图注、参考文献条目的开头。

只输出 JSON：{{"start": "..."}}

文本：
{body}
"""


def sha(fp):
    with io.open(fp, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def val(meta, key):
    v = (meta or {}).get(key)
    return v.get("value") if isinstance(v, dict) else v


def doc_text(dd, limit=60000):
    ud = os.path.join(dd, "unified")
    if not os.path.isdir(ud):
        return ""
    parts = []
    for n in sorted([x for x in os.listdir(ud) if re.match(r"page_\d+\.json$", x)],
                    key=lambda x: int(re.findall(r"\d+", x)[0])):
        try:
            j = json.load(io.open(os.path.join(ud, n), encoding="utf-8"))
        except Exception:
            continue
        for u in j.get("unified") or []:
            t = (u.get("main_text") or "").strip()
            if t:
                parts.append(t)
    return "\n\n".join(parts)[:limit]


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
            if os.path.isdir(os.path.join(root, doc, "unified")):
                dd, zone = os.path.join(root, doc), z
                break
        if dd is None:
            continue
        txt = doc_text(dd)
        if len(txt) < 800:
            continue
        meta = json.load(io.open(os.path.join(dd, "metadata.json"), encoding="utf-8"))
        cur = val(meta, "body") or ""
        try:
            raw = model(PROMPT_TPL.format(body=txt[:14000]))
        except Exception as ex:
            print("  LLM 失败 %s: %s" % (doc, str(ex)[:50]))
            continue
        m = re.search(r"\{.*\}", raw or "", re.S)
        if not m:
            continue
        try:
            start = str(json.loads(m.group(0)).get("start") or "").strip()
        except Exception:
            continue
        start = start.strip(u"「」『』\"'… .。\n")
        if len(start) < 20:
            continue
        i = txt.find(start)
        if i < 0:
            continue
        new_body = txt[i:i + BODY_LEN].strip()
        if len(new_body) < 500:
            continue
        if da.fold(start) and da.fold(start) in da.fold(cur):
            continue          # 现 body 已含本文开头 → 不动
        todo.append((zone, doc, dd, cur, new_body, start[:40], model.model_name))
    print("可修正文 %d 篇" % len(todo))
    for z, d, _dd, cur, nb, st, _m in todo[:15]:
        print("  %-46s %6d -> %6d | %s" % (d[:46], len(cur or ""), len(nb), st))
    if not a.apply:
        print("(dry-run，加 --apply 才写)")
        return
    man = {"task": TASK, "created": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
           "model": "zjlab/DeepSeek-V4.1-Flash", "docs": []}
    done = 0
    for zone, doc, dd, cur, nb, st, _m in todo:
        fp = os.path.join(dd, "metadata.json")
        bdir = os.path.join(BACKUP, zone, doc)
        os.makedirs(bdir, exist_ok=True)
        import shutil
        shutil.copy2(fp, os.path.join(bdir, "metadata.json"))
        man["docs"].append({"doc": doc, "zone": zone, "old_len": len(cur or ""),
                            "new_len": len(nb), "start": st,
                            "sha256": sha(os.path.join(bdir, "metadata.json"))})
        meta = json.load(io.open(fp, encoding="utf-8"))
        if isinstance(meta.get("body"), dict):
            meta["body"]["value"] = nb
        else:
            meta["body"] = nb
        tmp = fp + ".tmp"
        with io.open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(meta, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, fp)
        done += 1
    with io.open(os.path.join(BACKUP, "MANIFEST.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(man, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")
    with io.open(os.path.join(BACKUP, "RESTORE.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# 恢复 %s\n\n只把 body 换成「从本文第一段起 6000 字」。\n\n"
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
