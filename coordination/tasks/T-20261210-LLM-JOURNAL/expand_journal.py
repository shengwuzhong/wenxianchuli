# -*- coding: utf-8 -*-
"""期刊缩写→全文名（T-20261210-LLM-JOURNAL）。

问题：日文期刊页眉用缩写（日消誌 / IEEJ Trans. PE / J. Jpn. Soc. Clin. Cytol），
gold 记的是全称（日本消化器病学会雑誌 / 電気学会論文誌B …）。规则层无解。

做法：把「现有缩写 + 前两页文本」交给 LLM，要求返回文本中**原样出现**的完整刊名；
只在能定位到原文时才写回 journal 字段。

默认 dry-run；--apply 才写。备份 coordination/backups/T-20261210-LLM-JOURNAL/<zone>/<doc>/。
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

TASK = "T-20261210-LLM-JOURNAL"
BACKUP = os.path.join(ROOT, "coordination", "backups", TASK)
AUDIT = os.path.join(ROOT, "coordination", "audit", "20261210-llm-journal.jsonl")
ROOTS = (("A", os.path.join(ROOT, "out")), ("B", os.path.join(ROOT, "zones", "zone_b", "out")))
PROMPT_SYS = "你是日文学术文献的刊名规范化助手。只输出 JSON，不要解释。"
PROMPT_TPL = """下面的日文论文，我们抽到的刊名是：{cur}

请从文本中找出该刊的**完整正式名称**（日文优先，如「日本消化器病学会雑誌」「電気学会論文誌Ｂ」）。
要求：
- 必须是文本中**连续出现的原文片段**，不要改写、不要补全、不要翻译；
- 如果文本里只有缩写、没有全称，就返回空字符串；
- 只输出 JSON：{{"journal": "..."}}

文本：
{body}
"""


def sha(fp):
    with io.open(fp, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def val(meta, key):
    v = (meta or {}).get(key)
    return v.get("value") if isinstance(v, dict) else v


def page_text(dd, pages=2, limit=7000):
    ud = os.path.join(dd, "unified")
    if not os.path.isdir(ud):
        return ""
    parts = []
    for n in sorted([x for x in os.listdir(ud) if re.match(r"page_\d+\.json$", x)],
                    key=lambda x: int(re.findall(r"\d+", x)[0]))[:pages]:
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
        meta = json.load(io.open(os.path.join(dd, "metadata.json"), encoding="utf-8"))
        cur = da.els(val(meta, "journal"))
        cur = cur[0] if cur else ""
        body = page_text(dd)
        folded = da.fold(body)
        if not folded:
            continue
        try:
            raw = model(PROMPT_TPL.format(cur=cur or "(空)", body=body))
        except Exception as ex:
            print("  LLM 失败 %s: %s" % (doc, str(ex)[:60]))
            continue
        m = re.search(r"\{.*\}", raw or "", re.S)
        if not m:
            continue
        try:
            got = str(json.loads(m.group(0)).get("journal") or "").strip()
        except Exception:
            continue
        if not got or got == cur or len(got) < 3 or len(got) > 80:
            continue
        f = da.fold(got)
        if not f or f not in folded:
            continue
        if not da.same("期刊", got, cur) and da.fold(cur) and da.fold(cur) in f:
            continue
        todo.append((zone, doc, dd, cur, got, model.model_name))
    print("可补全刊名 %d 篇" % len(todo))
    for z, d, _dd, cur, got, _m in todo[:15]:
        print("  %-44s %-28s -> %s" % (d[:44], cur[:28], got[:34]))
    if not a.apply:
        print("(dry-run，加 --apply 才写)")
        return
    man = {"task": TASK, "created": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
           "model": "zjlab/DeepSeek-V4.1-Flash", "docs": []}
    done = 0
    for zone, doc, dd, cur, got, _m in todo:
        fp = os.path.join(dd, "metadata.json")
        bdir = os.path.join(BACKUP, zone, doc)
        os.makedirs(bdir, exist_ok=True)
        import shutil
        shutil.copy2(fp, os.path.join(bdir, "metadata.json"))
        man["docs"].append({"doc": doc, "zone": zone, "old": cur, "new": got,
                            "sha256": sha(os.path.join(bdir, "metadata.json"))})
        meta = json.load(io.open(fp, encoding="utf-8"))
        if isinstance(meta.get("journal"), dict):
            meta["journal"]["value"] = got
            meta["journal"].setdefault("confidence", {})
            if isinstance(meta["journal"]["confidence"], dict):
                meta["journal"]["confidence"]["basis"] = "LLM 刊名补全(原文可定位)"
        else:
            meta["journal"] = got
        tmp = fp + ".tmp"
        with io.open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(meta, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, fp)
        done += 1
    with io.open(os.path.join(BACKUP, "MANIFEST.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(man, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")
    with io.open(os.path.join(BACKUP, "RESTORE.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# 恢复 %s\n\n只把 journal 换成了原文里能定位到的全称。\n\n"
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
