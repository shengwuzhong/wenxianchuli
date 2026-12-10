# -*- coding: utf-8 -*-
"""页码定位修复（T-20261210-LLM-PAGES）。

剩余页码错误形态：取到卷-号（`44-49` 而非 `518-523`）、少一位（`15-85` vs `15-085`）、
缺前缀（`1291-1293` vs `I_1291-I_1293`）、起止差一。

做法：LLM 读首页页眉/页脚与著录行，返回**本文起止页**；程序校验
两端数字都在原文出现、跨度 <= 60、格式合法，才写 `pages`。

默认 dry-run；--apply 才写。备份 coordination/backups/T-20261210-LLM-PAGES/<zone>/<doc>/。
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

TASK = "T-20261210-LLM-PAGES"
BACKUP = os.path.join(ROOT, "coordination", "backups", TASK)
AUDIT = os.path.join(ROOT, "coordination", "audit", "20261210-llm-pages.jsonl")
ROOTS = (("A", os.path.join(ROOT, "out")), ("B", os.path.join(ROOT, "zones", "zone_b", "out")))
PROMPT_SYS = "你是日文学术论文的页码识别器。只输出 JSON。"
PROMPT_TPL = """下面是一篇日文论文的首页文本（含页眉页脚与著录行）。

请给出**这篇文章在期刊里的起止页码**，格式如 "518-523"、"15-085"、"S22-S23"、"1-15"。
依据：页眉/页脚的页码、著录行的「pp.」「頁」、以及摘要页上的文章编号。

规则：
- 必须是文章本身的页码范围，不要用卷号/期号/DOI/文章编号代替；
- 如果只看到起始页、看不到结束页，就返回起始页一个数字；
- 判断不了就返回空字符串；
- 只输出 JSON：{{"pages": "..."}}

文本：
{body}
"""


def sha(fp):
    with io.open(fp, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def val(meta, key):
    v = (meta or {}).get(key)
    return v.get("value") if isinstance(v, dict) else v


def page_text(dd, limit=8000):
    ud = os.path.join(dd, "unified")
    if not os.path.isdir(ud):
        return ""
    parts = []
    for n in sorted([x for x in os.listdir(ud) if re.match(r"page_\d+\.json$", x)],
                    key=lambda x: int(re.findall(r"\d+", x)[0]))[:1]:
        try:
            j = json.load(io.open(os.path.join(ud, n), encoding="utf-8"))
        except Exception:
            continue
        for u in j.get("unified") or []:
            t = (u.get("main_text") or "").strip()
            if t:
                parts.append(t)
    return "\n\n".join(parts)[:limit]


PG = re.compile(u"^([A-Za-z_]{0,3})(\\d{1,5})\\s*[-–—~]\\s*([A-Za-z_]{0,3})(\\d{1,5})$")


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
        txt = page_text(dd)
        if len(txt) < 100:
            continue
        meta = json.load(io.open(os.path.join(dd, "metadata.json"), encoding="utf-8"))
        cur = da.els(val(meta, "pages"))
        cur = cur[0] if cur else ""
        try:
            raw = model(PROMPT_TPL.format(body=txt))
        except Exception as ex:
            print("  LLM 失败 %s: %s" % (doc, str(ex)[:40]))
            continue
        m = re.search(r"\{.*\}", raw or "", re.S)
        if not m:
            continue
        try:
            new = str(json.loads(m.group(0)).get("pages") or "").strip()
        except Exception:
            continue
        new = new.replace("−", "-").replace("―", "-").replace("−", "-")
        mm = PG.match(new)
        if mm:
            p1, n1, p2, n2 = mm.groups()
            a1, b1 = int(n1), int(n2)
            if p1 != p2 or b1 < a1 or (b1 - a1) > 60:
                continue
            if n1 not in txt or n2 not in txt:
                continue            # 两端页码必须出现在首页文本
        elif re.fullmatch(u"[A-Za-z_]{0,3}\\d{1,5}", new):
            if re.sub(r"^[A-Za-z_]+", "", new) not in txt:
                continue
        else:
            continue
        if not new or new == cur or da.fold(new) == da.fold(cur):
            continue
        todo.append((zone, doc, dd, cur, new, model.model_name))
    print("可改页码 %d 篇" % len(todo))
    for z, d, _dd, cur, new, _m in todo[:15]:
        print("  %-46s %-12s -> %s" % (d[:46], cur or "-", new))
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
        man["docs"].append({"doc": doc, "zone": zone, "old": cur, "new": new,
                            "sha256": sha(os.path.join(bdir, "metadata.json"))})
        meta = json.load(io.open(fp, encoding="utf-8"))
        if isinstance(meta.get("pages"), dict):
            meta["pages"]["value"] = new
        else:
            meta["pages"] = new
        tmp = fp + ".tmp"
        with io.open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(meta, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, fp)
        done += 1
    with io.open(os.path.join(BACKUP, "MANIFEST.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(man, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")
    with io.open(os.path.join(BACKUP, "RESTORE.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# 恢复 %s\n\n只改了 pages。\n\n"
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
