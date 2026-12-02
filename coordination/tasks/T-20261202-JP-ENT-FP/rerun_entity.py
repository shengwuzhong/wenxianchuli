# -*- coding: utf-8 -*-
"""T-20261202-JP-ENT-FP 回刷/试跑：重跑 entity 阶段（只改 funding/software/datasets/body 等实体产物）。

用法:
  python rerun_entity.py --gold-only            # 只跑 eval16 gold 295 篇（试跑，带备份）
  python rerun_entity.py --all --apply          # 全库落盘（§5.1 备份 + MANIFEST）
  python rerun_entity.py --restore
"""
import argparse
import hashlib
import io
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
MAIN = WT.split(os.sep + ".worktrees" + os.sep)[0]
sys.path.insert(0, WT)
from metapy import entity as _ent  # noqa: E402
from metapy.entity import entity_doc  # noqa: E402

# 试跑/回刷都不走 LLM 兜底网络调用（只复用已有 ner_lite 产物），否则 295 篇要跑 20+ 分钟
_ent._llm_funding_fallback = lambda *a, **k: (None, None)

TASK = "T-20261202-JP-ENT-FP"
BK = os.path.join(MAIN, "coordination", "backups", TASK)
FILES = ("metadata.json", "metadata_normalized.json", "metadata_audit.json")
ZONES = {"A": os.path.join(WT, "out"), "B": os.path.join(WT, "zones", "zone_b", "out")}
FIELDS = ("funding", "software", "datasets", "body", "citation_spans")


def _L(p):
    with io.open(p, encoding="utf-8-sig") as f:
        return json.load(f)


def _W(p, o):
    tmp = p + ".tmp"
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(o, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def _sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 16), b""):
            h.update(b)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gold-only", action="store_true")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--restore", action="store_true")
    ap.add_argument("--zone", default="")
    ap.add_argument("--rules-only", action="store_true")
    a = ap.parse_args()

    if a.restore:
        man = _L(os.path.join(BK, "MANIFEST.json"))
        n = 0
        for x in man["files"]:
            for f in x["files"]:
                s = os.path.join(BK, x["zone"], x["doc"], f["name"])
                d = os.path.join(ZONES[x["zone"]], x["doc"], f["name"])
                if os.path.isfile(s):
                    shutil.copy2(s, d)
                    n += 1
        print("已恢复 %d 个文件" % n)
        return 0

    docs = []
    if a.gold_only:
        g = _L(os.path.join(WT, "coordination", "eval", "eval16_gold.json"))
        docs = [(d["zone"], d["doc"]) for d in g["docs"]]
    else:
        for z, base in ZONES.items():
            if a.zone and z != a.zone:
                continue
            for doc in sorted(os.listdir(base)):
                if os.path.isfile(os.path.join(base, doc, "metadata.json")):
                    docs.append((z, doc))

    changed = 0
    man = []
    for z, doc in docs:
        base = ZONES[z]
        mp = os.path.join(base, doc, "metadata.json")
        if not os.path.isfile(mp):
            continue
        before = _L(mp)
        files = []
        if a.apply:
            bd = os.path.join(BK, z, doc)
            for fn in FILES:
                sp = os.path.join(base, doc, fn)
                if not os.path.isfile(sp):
                    continue
                bp = os.path.join(bd, fn)
                os.makedirs(bd, exist_ok=True)
                if not os.path.isfile(bp):
                    shutil.copy2(sp, bp)
                files.append({"name": fn, "sha256": _sha(bp)})
        try:
            entity_doc(doc, base, llm_product={} if a.rules_only else None)
        except Exception as e:
            print("FAIL", doc, e)
            continue
        after = _L(mp)
        diff = [k for k in FIELDS if json.dumps(before.get(k), sort_keys=True, ensure_ascii=False)
                != json.dumps(after.get(k), sort_keys=True, ensure_ascii=False)]
        if diff:
            changed += 1
        if a.apply:
            man.append({"zone": z, "doc": doc, "fields": diff, "files": files})

    if a.apply and man:
        mfp = os.path.join(BK, "MANIFEST.json")
        old = _L(mfp)["files"] if os.path.isfile(mfp) else []
        seen = {(x["zone"], x["doc"]) for x in old}
        merged = old + [x for x in man if (x["zone"], x["doc"]) not in seen]
        with io.open(mfp, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"task": TASK, "count": len(merged), "files": merged}, f,
                      ensure_ascii=False, indent=1)
        print("MANIFEST: %d 篇" % len(merged))
    print("docs=%d changed=%d apply=%s" % (len(docs), changed, a.apply))
    return 0


if __name__ == "__main__":
    sys.exit(main())
