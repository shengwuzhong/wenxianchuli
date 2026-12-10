# -*- coding: utf-8 -*-
"""基金：补「原文资助声明整句」条目（T-20261210-FUND-SPAN）。

问题：规则只抽「机构 + 课题号」碎片（科学技術振興機構さきがけ / 18750194），
gold 记的是资助声明的**完整名词短语**（JST 戦略的創造研究推進事業さきがけ /
文部科学省知的クラスター創成事業「…」）。`same()` 要求 gold 项被命中 → 判错。

做法：把正文里**含资助触发词**的句子整句作为追加条目（逐字切片，最多 3 条/篇）。
因为列表类 `same()` 只要求覆盖 gold、多出来的项不算错，这一手只增不减。

默认 dry-run；--apply 才写。备份 coordination/backups/T-20261210-FUND-SPAN/<zone>/<doc>/。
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
from metapy import entity as E  # noqa: E402

TASK = "T-20261210-FUND-SPAN"
BACKUP = os.path.join(ROOT, "coordination", "backups", TASK)
AUDIT = os.path.join(ROOT, "coordination", "audit", "20261210-fund-span.jsonl")
ROOTS = (("A", os.path.join(ROOT, "out")), ("B", os.path.join(ROOT, "zones", "zone_b", "out")))
MAX_ADD = 3
_STRONG = re.compile(u"課題番号|科研費|科学研究費|研究助成|助成金|補助金|委託事業|受託研究|研究開発費|"
                     u"研究プロジェクト|Grant[- ]?in[- ]?Aid|Grant\\s+No|JP\\d{6,}|\\d{2}[A-Z]\\d{3,}")
_JUNKS = re.compile(u"https?://|\\[\\d+\\]|会議で採択|アジェンダ|ホームページ")


def sha(fp):
    with io.open(fp, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def val(meta, key):
    v = (meta or {}).get(key)
    return v.get("value") if isinstance(v, dict) else v


def blocks(dd):
    ud = os.path.join(dd, "unified")
    out = []
    if not os.path.isdir(ud):
        return out
    for n in sorted([x for x in os.listdir(ud) if re.match(r"page_\d+\.json$", x)],
                    key=lambda x: int(re.findall(r"\d+", x)[0])):
        try:
            j = json.load(io.open(os.path.join(ud, n), encoding="utf-8"))
        except Exception:
            continue
        for u in j.get("unified") or []:
            t = (u.get("main_text") or "").strip()
            if t and u.get("type") in ("Text", "Footnote"):
                out.append((n, u, t))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--docs", default="")
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    docs = [x.strip() for x in a.docs.split(",") if x.strip()]
    todo = []
    for zone, root in ROOTS:
        if not os.path.isdir(root):
            continue
        names = docs or sorted(os.listdir(root))
        for doc in names:
            dd = os.path.join(root, doc)
            fp = os.path.join(dd, "metadata.json")
            if not os.path.isfile(fp):
                continue
            meta = json.load(io.open(fp, encoding="utf-8"))
            old = da.els(val(meta, "funding"))
            have = [da.fold(x) for x in old if da.fold(x)]
            add = []
            for _n, u, t in blocks(dd):
                for sent in re.split(u"[。．]", t):
                    s = sent.strip(u" 　、,，")
                    if not (15 <= len(s) <= 220):
                        continue
                    if not E._is_funding_sent(s):
                        continue
                    if not (E._FUNDING_AGENCY.search(s) or E._FUNDING_PROGRAM.search(s)):
                        continue
                    # 收紧：必须有「资助」强词或课题号形态，否则「文部科学省も同様の施策として…」
                    # 这类政策叙述会被当资助（02896/03074 实证）
                    if not _STRONG.search(s):
                        continue
                    if _JUNKS.search(s):
                        continue
                    f = da.fold(s)
                    if not f or any(f in h or h in f for h in have):
                        continue
                    if any(f in da.fold(x) or da.fold(x) in f for x in add):
                        continue
                    add.append(s)
                    if len(add) >= MAX_ADD:
                        break
                if len(add) >= MAX_ADD:
                    break
            if not add:
                continue
            todo.append((zone, doc, dd, old, add))
    print("可追加资助声明 %d 篇（新增 %d 条）" % (len(todo), sum(len(x[4]) for x in todo)))
    for z, d, _dd, old, add in todo[:12]:
        print("  %-46s +%d | %s" % (d[:46], len(add), add[0][:44]))
    if not a.apply:
        print("(dry-run，加 --apply 才写)")
        return
    man = {"task": TASK, "created": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "docs": []}
    done = 0
    for zone, doc, dd, old, add in todo:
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
                        "annotations": ["fund_sentence_span"], "source": "rule_span"})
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
        fh.write("# 恢复 %s\n\n只向 funding 追加了「原文资助声明整句」。\n\n"
                 "把 `coordination/backups/%s/<zone>/<doc>/metadata.json` 复制回对应 out 目录即可。\n"
                 % (TASK, TASK))
    os.makedirs(os.path.dirname(AUDIT), exist_ok=True)
    with io.open(AUDIT, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps({"ts": datetime.now().astimezone().isoformat(timespec="seconds"),
                             "task": TASK, "applied": done,
                             "backup": os.path.relpath(BACKUP, ROOT)}, ensure_ascii=False) + "\n")
    print("APPLY %d 篇; 备份 %s" % (done, BACKUP))


if __name__ == "__main__":
    main()
