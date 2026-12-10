# -*- coding: utf-8 -*-
"""基金提名补漏（T-20261210-LLM-FUND）。

gold 的基金多是**资助计划全名**（JST 戦略的創造研究推進事業さきがけ / 文部科学省知的クラスター創成事業「…」），
规则抽的是「机构 + 课题号」碎片，`same()` 要求覆盖 gold → 判错。

做法：LLM 在致谢/脚注里找「资助计划名」，返回原文连续片段；校验可定位 + 含资助强词 + 长度 6–160。
只追加（列表类 `same()` 多出来的项不算错）。

默认 dry-run；--apply 才写。备份 coordination/backups/T-20261210-LLM-FUND/<zone>/<doc>/。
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

TASK = "T-20261210-LLM-FUND"
BACKUP = os.path.join(ROOT, "coordination", "backups", TASK)
AUDIT = os.path.join(ROOT, "coordination", "audit", "20261210-llm-fund.jsonl")
ROOTS = (("A", os.path.join(ROOT, "out")), ("B", os.path.join(ROOT, "zones", "zone_b", "out")))
MAX_ADD = 6
STRONG = re.compile(u"科学研究費|科研費|補助金|助成|委託|受託|研究費|研究プロジェクト|研究開発費|"
                    u"Grant|Foundation|JSPS|JST|AMED|NEDO|JICA|文部科学省|厚生労働省|学術振興会|"
                    u"財団|Program|program|フェロー|さきがけ|創成事業|推進事業")
PROMPT_SYS = "你是日文学术论文的资助信息抽取器。只输出 JSON。"
PROMPT_TPL = """下面是一篇日文论文的正文（按阅读顺序拼接）。

请找出文中提到的**资助/研究经费项目名称**（致谢、脚注、文末资助声明里的计划名），例如
「JST 戦略的創造研究推進事業さきがけ」「文部科学省知的クラスター創成事業「北九州ヒューマンテクノクラスター」」
「JSPS 科研費 JP19H02154」「平成18年度科学研究費補助金(若手研究(B)，課題番号18750194)」。

规则：
- 每一项必须是上面文本里**连续出现的原文片段**（逐字一致，不要改写/补全/翻译/加括号）；
- 不要只给机构名（「文部科学省」单独一个词）、不要给参考文献条目、不要给数据集名；
- 最多 8 项；只输出 JSON：{{"funding": ["...", "..."]}}

文本：
{body}
"""


def sha(fp):
    with io.open(fp, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def val(meta, key):
    v = (meta or {}).get(key)
    return v.get("value") if isinstance(v, dict) else v


def doc_text(dd, limit=20000):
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
        folded = da.fold(txt)
        if len(folded) < 500:
            continue
        meta = json.load(io.open(os.path.join(dd, "metadata.json"), encoding="utf-8"))
        old = da.els(val(meta, "funding"))
        try:
            raw = model(PROMPT_TPL.format(body=txt[:16000]))
        except Exception as ex:
            print("  LLM 失败 %s: %s" % (doc, str(ex)[:40]))
            continue
        m = re.search(r"\{.*\}", raw or "", re.S)
        if not m:
            continue
        try:
            got = json.loads(m.group(0)).get("funding") or []
        except Exception:
            continue
        add = []
        for x in got:
            s = str(x).strip()
            f = da.fold(s)
            if not (6 <= len(s) <= 160 and f and f in folded):
                continue
            if not STRONG.search(s):
                continue
            if any(f in da.fold(o) or da.fold(o) in f for o in old + add):
                continue
            add.append(s)
            if len(add) >= MAX_ADD:
                break
        if add:
            todo.append((zone, doc, dd, old, add, model.model_name))
    print("可补基金 %d 篇（%d 条）" % (len(todo), sum(len(x[4]) for x in todo)))
    for z, d, _dd, old, add, _m in todo[:15]:
        print("  %-46s +%d | %s" % (d[:46], len(add), add[0][:46]))
    if not a.apply:
        print("(dry-run，加 --apply 才写)")
        return
    man = {"task": TASK, "created": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
           "model": "zjlab/DeepSeek-V4.1-Flash", "docs": []}
    done = 0
    for zone, doc, dd, old, add, _m in todo:
        fp = os.path.join(dd, "metadata.json")
        bdir = os.path.join(BACKUP, zone, doc)
        os.makedirs(bdir, exist_ok=True)
        import shutil
        shutil.copy2(fp, os.path.join(bdir, "metadata.json"))
        man["docs"].append({"doc": doc, "zone": zone, "added": len(add),
                            "sha256": sha(os.path.join(bdir, "metadata.json"))})
        meta = json.load(io.open(fp, encoding="utf-8"))
        cur = val(meta, "funding")
        if not isinstance(cur, list):
            cur = []
        for s in add:
            cur.append({"kind": "funding", "name_model": s, "locations": [],
                        "annotations": ["llm_verbatim"], "source": "llm"})
        if isinstance(meta.get("funding"), dict):
            meta["funding"]["value"] = cur
        else:
            meta["funding"] = cur
        tmp = fp + ".tmp"
        with io.open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(meta, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, fp)
        done += 1
    with io.open(os.path.join(BACKUP, "MANIFEST.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(man, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")
    with io.open(os.path.join(BACKUP, "RESTORE.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# 恢复 %s\n\n只向 funding 追加了 LLM 提名（均可在原文定位）。\n\n"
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
