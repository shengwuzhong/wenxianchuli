# -*- coding: utf-8 -*-
"""T-20261202-JP-DATASET-RECALL 定点回刷: 只补空的 datasets(AGENTS §5.1)。

- 只对 `datasets` 为空的篇重算(不覆盖已有值, 不动 funding/software/body)
- 备份 metadata.json 到主工作区; --restore 按 MANIFEST 盖回
"""
import argparse
import hashlib
import io
import json
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
MAIN = WT.split(os.sep + ".worktrees" + os.sep)[0]
sys.path.insert(0, WT)
from metapy import entity  # noqa: E402

TASK = "T-20261202-JP-DATASET-RECALL"  # 二轮: 强弱后缀 + 表格块 + 名字清洗
BK = os.path.join(MAIN, "coordination", "backups", TASK)
ZONES = (("A", os.path.join(WT, "out")), ("B", os.path.join(WT, "zones", "zone_b", "out")))
MAN = []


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
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--restore", action="store_true")
    a = ap.parse_args()
    if a.restore:
        man = _L(os.path.join(BK, "MANIFEST.json"))
        zr = dict(ZONES)
        n = 0
        for x in man["files"]:
            s = os.path.join(BK, x["zone"], x["doc"], "metadata.json")
            d = os.path.join(zr[x["zone"]], x["doc"], "metadata.json")
            if os.path.isfile(s):
                shutil.copy2(s, d)
                n += 1
        print("已恢复 %d 篇" % n)
        return 0
    st = {}
    for zone, base in ZONES:
        if not os.path.isdir(base):
            continue
        for doc in sorted(os.listdir(base)):
            mp = os.path.join(base, doc, "metadata.json")
            if not os.path.isfile(mp):
                continue
            m = _L(mp)
            if m.get("datasets"):
                st["has"] = st.get("has", 0) + 1
                continue
            try:
                blocks = entity.load_body_blocks(doc, base, types=entity.CONTENT_TYPES | {"Caption", "Table"})
                got = entity._dedup(entity._extract_datasets(blocks))
            except Exception as e:
                st["ERROR"] = st.get("ERROR", 0) + 1
                print("  ERROR", zone, doc, e)
                continue
            if not got:
                st["empty"] = st.get("empty", 0) + 1
                continue
            st["fill"] = st.get("fill", 0) + 1
            print("  %-6s %s %-44s %s" % ("fill" if a.apply else "would", zone, doc[:44],
                                          json.dumps([g["name"] for g in got], ensure_ascii=False)[:80]))
            if not a.apply:
                continue
            bd = os.path.join(BK, zone, doc)
            os.makedirs(bd, exist_ok=True)
            bp = os.path.join(bd, "metadata.json")
            if not os.path.isfile(bp):
                shutil.copy2(mp, bp)
            MAN.append({"zone": zone, "doc": doc, "sha256": _sha(bp)})
            m["datasets"] = got
            m["generated"] = time.strftime("%Y-%m-%d %H:%M")
            _W(mp, m)
    if a.apply and MAN:
        mfp = os.path.join(BK, "MANIFEST.json")
        old = []
        if os.path.isfile(mfp):
            old = _L(mfp).get("files") or []
        seen = {(x["zone"], x["doc"]) for x in MAN}
        merged = [x for x in old if (x.get("zone"), x.get("doc")) not in seen] + MAN
        with io.open(mfp, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"task": TASK, "count": len(merged), "files": merged}, f,
                      ensure_ascii=False, indent=1)
        print("MANIFEST: %d 篇" % len(merged))
    print("汇总:", json.dumps(st, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
