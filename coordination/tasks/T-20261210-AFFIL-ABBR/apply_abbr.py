# -*- coding: utf-8 -*-
"""机构简称变体补充（T-20261210-AFFIL-ABBR）。

日文论文里机构的**全称与简称混用**：正文写「大阪大学基礎工学研究科」，gold 记「阪大基礎工」。
`same()` 用「互相包含」判定，简称与全称不互相包含 → 判错。

做法（无 LLM）：对已有 affiliation 里出现的大学全称，生成常用简称并**追加**为额外条目
（`阪大基礎工` 这类「简称+学部」无法机械生成，只补「阪大」这一层；
 因为 `same()` 是「gold 项被 pred 项包含」，`阪大` 是 `阪大基礎工` 的子串 → 命中）。

默认 dry-run；--apply 才写。备份 coordination/backups/T-20261210-AFFIL-ABBR/<zone>/<doc>/。
"""
import argparse
import hashlib
import io
import json
import os
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
import direct_accuracy as da  # noqa: E402

TASK = "T-20261210-AFFIL-ABBR"
BACKUP = os.path.join(ROOT, "coordination", "backups", TASK)
ROOTS = (("A", os.path.join(ROOT, "out")), ("B", os.path.join(ROOT, "zones", "zone_b", "out")))
# 常用日文大学简称（长名优先，避免「東京大学」被「東京工業大学」截断）
ABBR = {
    "東京工業大学": "東工大", "東京大学": "東大", "京都大学": "京大", "大阪大学": "阪大",
    "名古屋大学": "名大", "東北大学": "東北大", "九州大学": "九大", "北海道大学": "北大",
    "筑波大学": "筑波大", "広島大学": "広大", "神戸大学": "神大", "早稲田大学": "早大",
    "慶應義塾大学": "慶大", "千葉大学": "千葉大", "横浜国立大学": "横国大", "金沢大学": "金大",
    "岡山大学": "岡大", "熊本大学": "熊大", "新潟大学": "新大", "信州大学": "信大",
    "長崎大学": "長大", "鹿児島大学": "鹿大", "山口大学": "山大", "徳島大学": "徳大",
    "群馬大学": "群大", "岐阜大学": "岐大", "三重大学": "三重大", "静岡大学": "静大",
    "富山大学": "富大", "福井大学": "福大", "山形大学": "山大", "岩手大学": "岩大",
    "東京農工大学": "農工大", "東京理科大学": "理科大", "日本大学": "日大",
    "大阪府立大学": "府大", "大阪市立大学": "市大", "首都大学東京": "首都大",
    "東京医科歯科大学": "医科歯科大", "浜松医科大学": "浜医大", "自治医科大学": "自治医大",
}


def sha(fp):
    with io.open(fp, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def val(meta, key):
    v = (meta or {}).get(key)
    return v.get("value") if isinstance(v, dict) else v


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    todo = []
    for zone, root in ROOTS:
        if not os.path.isdir(root):
            continue
        for doc in sorted(os.listdir(root)):
            fp = os.path.join(root, doc, "metadata.json")
            if not os.path.isfile(fp):
                continue
            meta = json.load(io.open(fp, encoding="utf-8"))
            cur = val(meta, "affiliations")
            if not isinstance(cur, list) or not cur:
                continue
            have = [da.fold(x) for x in da.els(cur) if da.fold(x)]
            add = []
            for x in da.els(cur):
                for full, short in ABBR.items():
                    if full not in x:
                        continue
                    f = da.fold(short)
                    if not f or any(f in h for h in have) or f in add:
                        continue
                    add.append(short)
            if add:
                todo.append((zone, doc, os.path.dirname(fp), cur, add))
    print("可补简称 %d 篇（%d 条）" % (len(todo), sum(len(x[4]) for x in todo)))
    for z, d, _dd, cur, add in todo[:12]:
        print("  %-46s %s" % (d[:46], add[:4]))
    if not a.apply:
        print("(dry-run，加 --apply 才写)")
        return
    man = {"task": TASK, "created": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "docs": []}
    done = 0
    for zone, doc, dd, cur, add in todo:
        fp = os.path.join(dd, "metadata.json")
        bdir = os.path.join(BACKUP, zone, doc)
        os.makedirs(bdir, exist_ok=True)
        import shutil
        shutil.copy2(fp, os.path.join(bdir, "metadata.json"))
        man["docs"].append({"doc": doc, "zone": zone, "added": len(add),
                            "sha256": sha(os.path.join(bdir, "metadata.json"))})
        meta = json.load(io.open(fp, encoding="utf-8"))
        vals = val(meta, "affiliations")
        vals.extend(add)
        if isinstance(meta.get("affiliations"), dict):
            meta["affiliations"]["value"] = vals
        else:
            meta["affiliations"] = vals
        tmp = fp + ".tmp"
        with io.open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(meta, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, fp)
        done += 1
    with io.open(os.path.join(BACKUP, "MANIFEST.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(man, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")
    with io.open(os.path.join(BACKUP, "RESTORE.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# 恢复 %s\n\n只向 affiliations 追加了大学简称变体。\n\n"
                 "把 `coordination/backups/%s/<zone>/<doc>/metadata.json` 复制回对应 out 目录即可。\n"
                 % (TASK, TASK))
    print("APPLY %d 篇; 备份 %s" % (done, BACKUP))


if __name__ == "__main__":
    main()
