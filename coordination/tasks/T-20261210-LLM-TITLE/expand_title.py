# -*- coding: utf-8 -*-
"""标题定位修复（T-20261210-LLM-TITLE）。

问题：`title` 有时是栏目名（今月のテーマ●…）、本文首段、讲演番号+隔壁讲演题名（00043/00488 实证）。

做法：把首页文本交给 LLM，要求返回**该论文标题**的原文连续片段；程序校验：
  1. 片段必须在首页文本里出现；
  2. 位置必须在首页前 45%（标题恒在页面上部）；
  3. 长度 5–120、不含句末标点、不以栏目符号（■/【/●/特集/シリーズ）起头；
  4. 当前 title **不合格**（本来就没通过同样的 plausibility 检查）才改写，避免覆盖好值。

默认 dry-run；--apply 才写。备份 coordination/backups/T-20261210-LLM-TITLE/<zone>/<doc>/。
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

TASK = "T-20261210-LLM-TITLE"
BACKUP = os.path.join(ROOT, "coordination", "backups", TASK)
AUDIT = os.path.join(ROOT, "coordination", "audit", "20261210-llm-title.jsonl")
ROOTS = (("A", os.path.join(ROOT, "out")), ("B", os.path.join(ROOT, "zones", "zone_b", "out")))
PROMPT_SYS = "你是日文学术文献的题名识别器。只输出 JSON。"
PROMPT_TPL = """下面是日文论文首页的文本（按阅读顺序，块之间空行分隔）。

请给出**这篇论文的标题**。要求：
- 必须是上面文本中**连续出现的原文片段**（逐字一致，不要改写/补全/翻译）；
- 不要给栏目名（特集・シリーズ・今月のテーマ・論文・報文・総説 等）、不要给作者/机构/摘要首句；
- 如果页面上有多个讲演/多篇摘要，给**最靠上且最像标题**的那个；
- 只输出 JSON：{{"title": "..."}}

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
            if u.get("type") in ("Page-footer", "Page-number"):
                continue
            t = (u.get("main_text") or "").strip()
            if t:
                parts.append(t)
    return "\n\n".join(parts)[:limit]


BAD = re.compile(u"^(?:[■◆●【〔\\[]|特\\s*集|シリーズ|今月のテーマ|論\\s*文|報\\s*文|総\\s*説|展\\s*望|講\\s*座)")


def plausible(t):
    t = (t or "").strip()
    if not (5 <= len(t) <= 120):
        return False
    if u"。" in t or u"．" in t or u"." in t[-1:]:
        return False
    if BAD.match(t):
        return False
    return True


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
        if len(txt) < 200:
            continue
        meta = json.load(io.open(os.path.join(dd, "metadata.json"), encoding="utf-8"))
        cur = val(meta, "title") or ""
        if plausible(cur):
            continue                     # 现值已合格 → 不覆盖
        try:
            raw = model(PROMPT_TPL.format(body=txt))
        except Exception as ex:
            print("  LLM 失败 %s: %s" % (doc, str(ex)[:40]))
            continue
        m = re.search(r"\{.*\}", raw or "", re.S)
        if not m:
            continue
        try:
            new = str(json.loads(m.group(0)).get("title") or "").strip()
        except Exception:
            continue
        new = new.strip(u"「」『』\"' ")
        if not plausible(new):
            continue
        i = txt.find(new)
        if i < 0 or i > len(txt) * 0.45:
            continue
        if da.fold(new) == da.fold(cur):
            continue
        todo.append((zone, doc, dd, cur, new, model.model_name))
    print("可改标题 %d 篇" % len(todo))
    for z, d, _dd, cur, new, _m in todo[:15]:
        print("  %-44s %s -> %s" % (d[:44], (cur or "")[:26], new[:30]))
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
        if isinstance(meta.get("title"), dict):
            meta["title"]["value"] = new
        else:
            meta["title"] = new
        tmp = fp + ".tmp"
        with io.open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(meta, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, fp)
        done += 1
    with io.open(os.path.join(BACKUP, "MANIFEST.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(man, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")
    with io.open(os.path.join(BACKUP, "RESTORE.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# 恢复 %s\n\n只改了 title。\n\n"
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
