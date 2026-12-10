# -*- coding: utf-8 -*-
"""作者/机构 LLM 提名补漏（T-20261210-LLM-FRONT）。

背景：`same()` 对作者/机构是**覆盖口径**——gold 里每一项都要被 pred 命中，pred 多出来的项不算错。
所以这两个字段的缺口本质是**漏抽**，规则层已无新手段；本脚本用 LLM 从首页正文里补提名。

硬闸：
  1. 提名项必须能在**首页原文**里定位（折叠后子串），否则丢弃；
  2. 只追加、不删改：已存在的项按折叠互相包含判重；
  3. 作者最多追加 15 条、机构最多 10 条（防跑飞）；
  4. 写回只动 authors/affiliations 两个字段。

默认 dry-run；--apply 才写。备份 coordination/backups/T-20261210-LLM-FRONT/<zone>/<doc>/。
"""
import argparse
import hashlib
import io
import json
import os
import re
import subprocess
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
import direct_accuracy as da  # noqa: E402

TASK = "T-20261210-LLM-FRONT"
BACKUP = os.path.join(ROOT, "coordination", "backups", TASK)
AUDIT = os.path.join(ROOT, "coordination", "audit", "20261210-llm-front.jsonl")
ROOTS = (("A", os.path.join(ROOT, "out")), ("B", os.path.join(ROOT, "zones", "zone_b", "out")))
PROMPT_SYS = ("你是日文学术文献的元数据抽取器。只输出一个 JSON 对象，不要解释、不要 Markdown。")
PROMPT_TPL = """下面是一篇日文论文首页的前区文本（块之间用空行分隔）。

请抽出：
1. authors：论文作者姓名（日文汉字/假名或英文罗马字均可，保持原文写法）；
2. affiliations：作者所属机构名称（大学/研究科/学部/研究所/公司等）。

规则：
- 每一项都必须是**上面文本中连续出现的原文片段**（不要改写、不要补全、不要翻译）；
- 不要输出职称/头衔（教授・准教授・研究員・M.D. 等）、邮箱、URL、页码、投稿日期；
- 同一实体只输出一次；
- 只输出 JSON：{{"authors": ["..."], "affiliations": ["..."]}}

文本：
{body}
"""


def sha(fp):
    with io.open(fp, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def val(meta, key):
    v = (meta or {}).get(key)
    return v.get("value") if isinstance(v, dict) else v


def page_text(dd, limit=9000):
    ud = os.path.join(dd, "unified")
    if not os.path.isdir(ud):
        return ""
    parts = []
    for n in sorted([x for x in os.listdir(ud) if re.match(r"page_\d+\.json$", x)],
                    key=lambda x: int(re.findall(r"\d+", x)[0])):
        if int(re.findall(r"\d+", n)[0]) > 1:
            break
        try:
            j = json.load(io.open(os.path.join(ud, n), encoding="utf-8"))
        except Exception:
            continue
        for u in j.get("unified") or []:
            if u.get("type") in ("Page-header", "Page-footer", "Page-number"):
                continue
            t = (u.get("main_text") or "").strip()
            if t:
                parts.append(t)
    return "\n\n".join(parts)[:limit]


def parse_json(txt):
    m = re.search(r"\{.*\}", txt or "", re.S)
    if not m:
        return None
    try:
        j = json.loads(m.group(0))
    except Exception:
        return None
    out = {}
    for k in ("authors", "affiliations"):
        v = j.get(k)
        if isinstance(v, list):
            out[k] = [str(x).strip() for x in v if str(x).strip()]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--docs", default="")
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    import ner_lite  # noqa: E402
    cfg = json.load(io.open(os.path.join(ROOT, "channels.json"), encoding="utf-8")).get("llm") or {}
    key = os.environ.get("KCI_ZJLAB_KEY") or os.environ.get("KCI_LLM_KEY")
    if not key:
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
        dd = None
        zone = None
        for z, root in ROOTS:
            if os.path.isdir(os.path.join(root, doc, "unified")):
                dd, zone = os.path.join(root, doc), z
                break
        if dd is None:
            print("  跳过(无 unified):", doc)
            continue
        body = page_text(dd)
        folded = da.fold(body)
        if not folded:
            continue
        try:
            raw = model(PROMPT_TPL.format(body=body))
        except Exception as ex:
            print("  LLM 失败 %s: %s" % (doc, str(ex)[:60]))
            continue
        got = parse_json(raw) or {}
        meta = json.load(io.open(os.path.join(dd, "metadata.json"), encoding="utf-8"))
        old_au = da.els(val(meta, "authors"))
        old_af = da.els(val(meta, "affiliations"))
        add_au = [x for x in got.get("authors", []) if 1 < len(x) <= 40
                  and da.fold(x) and da.fold(x) in folded
                  and not any(da.fold(x) in da.fold(o) or da.fold(o) in da.fold(x) for o in old_au)][:15]
        add_af = [x for x in got.get("affiliations", []) if 2 < len(x) <= 90
                  and da.fold(x) and da.fold(x) in folded
                  and not any(da.fold(x) in da.fold(o) or da.fold(o) in da.fold(x) for o in old_af)][:10]
        if not add_au and not add_af:
            continue
        todo.append((zone, doc, dd, add_au, add_af, model.model_name))
    print("可追加 %d 篇" % len(todo))
    for z, d, _dd, au, af, _m in todo[:15]:
        print("  %-46s 作者+%d 机构+%d | %s" % (d[:46], len(au), len(af),
                                            str((au or af)[:2])[:56]))
    if not a.apply:
        print("(dry-run，加 --apply 才写)")
        return
    man = {"task": TASK, "created": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
           "model": "zjlab/DeepSeek-V4.1-Flash", "docs": []}
    done = 0
    for zone, doc, dd, add_au, add_af, _m in todo:
        fp = os.path.join(dd, "metadata.json")
        bdir = os.path.join(BACKUP, zone, doc)
        os.makedirs(bdir, exist_ok=True)
        shutil_copy = __import__("shutil").copy2
        shutil_copy(fp, os.path.join(bdir, "metadata.json"))
        man["docs"].append({"doc": doc, "zone": zone, "authors+": len(add_au),
                            "affiliations+": len(add_af),
                            "sha256": sha(os.path.join(bdir, "metadata.json"))})
        meta = json.load(io.open(fp, encoding="utf-8"))
        if add_au:
            cur = meta.get("authors")
            if not isinstance(cur, list):
                cur = []
            for nm in add_au:
                cur.append({"name": nm, "markers": [], "affiliation": None, "role": None,
                            "roman": None, "normalized": nm, "name_key": da.fold(nm)})
            meta["authors"] = cur
        if add_af:
            cur = meta.get("affiliations")
            if not isinstance(cur, list):
                cur = []
            cur.extend(add_af)
            meta["affiliations"] = cur
        tmp = fp + ".tmp"
        with io.open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(meta, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, fp)
        done += 1
    with io.open(os.path.join(BACKUP, "MANIFEST.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(man, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")
    with io.open(os.path.join(BACKUP, "RESTORE.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# 恢复 %s\n\n只向 authors/affiliations 追加了条目。\n\n"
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
