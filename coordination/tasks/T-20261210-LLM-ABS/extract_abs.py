# -*- coding: utf-8 -*-
"""摘要定位修复（T-20261210-LLM-ABS）。

剩余摘要值错 32 篇里 30 篇是「完全不符」：要么日文摘要没抽到、eval 回退成英文摘要，
要么抽到的是正文/隔壁段。规则层（标签词、结构词、几何闸）已到头，改用 LLM 定点：

LLM 只返回**日文摘要正文的开头 40–60 字**（原文逐字），程序在全文里定位后，
从该处截到 Keywords/下一节头/1200 字为止。

硬闸：片段必须能定位；新摘要必须含该片段；日文比例 >0.25；长度 80–1500；
当前值里不含该片段（否则不动）。

默认 dry-run；--apply 才写。备份 coordination/backups/T-20261210-LLM-ABS/<zone>/<doc>/。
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
from metapy.common import _japanese_ratio  # noqa: E402

TASK = "T-20261210-LLM-ABS"
BACKUP = os.path.join(ROOT, "coordination", "backups", TASK)
AUDIT = os.path.join(ROOT, "coordination", "audit", "20261210-llm-abs.jsonl")
ROOTS = (("A", os.path.join(ROOT, "out")), ("B", os.path.join(ROOT, "zones", "zone_b", "out")))
MAX_LEN = 1500
PROMPT_SYS = "你是日文学术论文的结构助手。只输出 JSON。"
PROMPT_TPL = """下面是一篇日文论文的正文文本（按阅读顺序拼接）。

请找出这篇论文的**日文摘要**（要旨／概要／抄録／あらまし 的正文，不是英文 Abstract），
返回它**正文开头的 40~60 个字**，必须与原文逐字一致（不要改写、不要加省略号）。

如果文中没有日文摘要、或只有英文摘要，就返回空字符串。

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


def doc_text(dd, limit=40000):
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


def cut_abs(txt, i):
    seg = txt[i:i + MAX_LEN]
    for pat in (u"キーワード", u"キー\\s*ワード", u"Key\\s*[Ww]ords", u"\\n\\s*1[\\s\\.．]",
                u"は\\s*じ\\s*め\\s*に", u"緒\\s*言", u"Ⅰ\\.", u"I\\."):
        m = re.search(pat, seg)
        if m and m.start() > 80:
            seg = seg[:m.start()]
    return seg.strip()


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
        if len(txt) < 500:
            continue
        meta = json.load(io.open(os.path.join(dd, "metadata.json"), encoding="utf-8"))
        cur = val(meta, "abstract") or ""
        try:
            raw = model(PROMPT_TPL.format(body=txt[:16000]))
        except Exception as ex:
            print("  LLM 失败 %s: %s" % (doc, str(ex)[:40]))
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
        new = cut_abs(txt, i)
        if not (80 <= len(new) <= MAX_LEN) or _japanese_ratio(new) < 0.25:
            continue
        if da.fold(start) in da.fold(cur):
            continue
        todo.append((zone, doc, dd, cur, new, model.model_name))
    print("可改摘要 %d 篇" % len(todo))
    for z, d, _dd, cur, new, _m in todo[:15]:
        print("  %-46s %5d -> %5d | %s" % (d[:46], len(cur or ""), len(new), new[:38]))
    if not a.apply:
        print("(dry-run，加 --apply 才写)")
        return
    man = {"task": TASK, "created": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
           "model": "zjlab/DeepSeek-V4.1-Flash", "docs": []}
    done = 0
    for zone, doc, dd, cur, new, _m in todo:
        fp = os.path.join(dd, "metadata.json")
        bdir = os.path.join(BACKUP, zone, doc)
        os.makedirs(bdir, exist_ok=True)
        import shutil
        shutil.copy2(fp, os.path.join(bdir, "metadata.json"))
        man["docs"].append({"doc": doc, "zone": zone, "old_len": len(cur or ""),
                            "new_len": len(new),
                            "sha256": sha(os.path.join(bdir, "metadata.json"))})
        meta = json.load(io.open(fp, encoding="utf-8"))
        if isinstance(meta.get("abstract"), dict):
            meta["abstract"]["value"] = new
            meta["abstract"].setdefault("confidence", {})
            if isinstance(meta["abstract"]["confidence"], dict):
                meta["abstract"]["confidence"]["basis"] = "LLM 定点(原文可定位)"
        else:
            meta["abstract"] = new
        tmp = fp + ".tmp"
        with io.open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(meta, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, fp)
        done += 1
    with io.open(os.path.join(BACKUP, "MANIFEST.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(man, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")
    with io.open(os.path.join(BACKUP, "RESTORE.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# 恢复 %s\n\n只改了 abstract（从 LLM 指出的日文摘要起点截取）。\n\n"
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
