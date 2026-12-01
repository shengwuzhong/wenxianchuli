# -*- coding: utf-8 -*-
"""T-20261202-JP-BODYSTART：body/摘要边界定点回刷（AGENTS §5.1）。

只处理 `coordination/tasks/T-20261130-JP-CITE/body0_cause.csv` 里的 24 篇（A 5 / B 6 / C 13）。

安全模型（三重）：
  1. **默认 dry-run**：在临时副本里跑，只报告会改哪些字段，不碰 out/。
  2. **字段级合并**：只把 ALLOWED 里的键写回原 metadata，其余字段一律保留原值 ——
     写前不存在"越界"的可能（不是断言，是构造上做不到）。
  3. **钉住非目标字段**：normalize 刷新派生字段后，把 ALLOWED∪DERIVED 之外的键全部
     钉回原值，防止顺手刷新 journal/title 这类陈旧字段。

用法：
  python backfill_body.py            # dry-run
  python backfill_body.py --apply    # 真写（写前备份 metadata.json + 两个 sidecar）
  python backfill_body.py --restore  # 按 MANIFEST 还原
"""
from __future__ import print_function

import argparse
import csv
import hashlib
import io
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, WT)

TASK = "T-20261202-JP-BODYSTART"
BK = os.path.join(WT, "coordination", "backups", TASK)
CSV = os.path.join(WT, "coordination", "tasks", "T-20261130-JP-CITE", "body0_cause.csv")
ZR = {"A": os.path.join(WT, "out"), "B": os.path.join(WT, "zones", "zone_b", "out")}

# 本任务要写的字段（字段级合并只取这些键）
ALLOWED = {"body", "abstract", "abstract_en", "document_type", "keywords", "lang", "generated"}
# 由 body 派生的影子字段（normalize 写，允许随 body 刷新）
DERIVED = {"normalized_body", "quality", "quality_flags"}

# A 类里唯一有证据改类型的：一页并列 P-29 / P-30 两篇講演要旨
DT_FIX = {("A", "2005_0_2005_222_2"): (
    "multi_abstract",
    "一页并列 P-29(近畿地方西部地域の後期白亜紀火山岩類) 与 P-30(間人小学校付近の新第三系"
    "水中火砕物質堆積物の液状化現象) 两篇講演要旨，各有独立題名/著者/文献，不是单篇论文")}

BK_FILES = ("metadata.json", "metadata_normalized.json", "metadata_audit.json")
_ZMAP = {}


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 16), b""):
            h.update(b)
    return h.hexdigest()


def targets():
    rows = []
    with io.open(CSV, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            rows.append((r["zone"], r["doc"], r["class"]))
    return rows


def _run_stages(doc, root, stages=("abs", "entity")):
    """在 root 下重跑指定阶段。"""
    import contextlib
    from metapy import abs as absmod
    from metapy import entity as entmod
    from metapy.normalize_meta import normalize_doc
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        for st in stages:
            if st == "abs":
                absmod.abstract_doc(doc, root)
            elif st == "entity":
                entmod.entity_doc(doc, root)
            elif st == "normalize":
                normalize_doc(doc, root)
    return buf.getvalue()


def _prepare(doc):
    """复制 metadata + unified 到临时目录（dry-run 与 apply 都在副本上先跑一遍）。"""
    tmp = tempfile.mkdtemp(prefix="bs_")
    dst = os.path.join(tmp, doc)
    os.makedirs(dst)
    src = os.path.join(ZR[_ZMAP[doc]], doc)
    shutil.copy(os.path.join(src, "metadata.json"), dst)
    shutil.copytree(os.path.join(src, "unified"), os.path.join(dst, "unified"))
    return tmp


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--restore", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--only", default="", help="只处理这一篇（续跑用）")
    ap.add_argument("--no-rebackup", action="store_true",
                    help="已有备份的篇不再覆盖（防止把回刷后状态当 pre-state 备份）")
    a = ap.parse_args(argv)

    if a.restore:
        man = json.load(io.open(os.path.join(BK, "MANIFEST.json"), encoding="utf-8"))
        n = 0
        for x in man["files"]:
            for fn in BK_FILES:
                src = os.path.join(BK, x["zone"], x["doc"], fn)
                dst = os.path.join(ZR[x["zone"]], x["doc"], fn)
                if os.path.isfile(src):
                    shutil.copy(src, dst)
                    n += 1
                elif os.path.isfile(dst) and fn != "metadata.json":
                    os.remove(dst)
        print("已还原 %d 个文件 -> %s" % (n, WT))
        return 0

    tg = targets()
    for z, d, _ in tg:
        _ZMAP[d] = z
    if a.only:
        tg = [t for t in tg if t[1] == a.only]
    if a.limit:
        tg = tg[:a.limit]

    ok, skipped, pinned = [], [], []
    for z, doc, cls in tg:
        root = ZR[z]
        orig = json.load(io.open(os.path.join(root, doc, "metadata.json"), encoding="utf-8"))
        b0 = len(orig.get("body") or "")

        tmp = _prepare(doc)
        try:
            if (z, doc) in DT_FIX:
                mp = os.path.join(tmp, doc, "metadata.json")
                m = json.load(io.open(mp, encoding="utf-8"))
                m["document_type"] = DT_FIX[(z, doc)][0]
                with io.open(mp, "w", encoding="utf-8", newline="\n") as f:
                    json.dump(m, f, ensure_ascii=False, indent=1)
            _run_stages(doc, tmp, ("abs", "entity"))
            newm = json.load(io.open(os.path.join(tmp, doc, "metadata.json"), encoding="utf-8"))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

        # 字段级合并：只取白名单键
        merged = dict(orig)
        changed = []
        for k in ALLOWED:
            if k in newm and newm.get(k) != orig.get(k):
                merged[k] = newm.get(k)
                changed.append(k)
        if not changed:
            skipped.append((z, doc, cls))
            continue

        if a.apply:
            bp = os.path.join(BK, z, doc)
            have_bk = os.path.isfile(os.path.join(bp, "metadata.json"))
            if not (a.no_rebackup and have_bk):
                if os.path.isdir(bp):
                    shutil.rmtree(bp)
                os.makedirs(bp, exist_ok=True)
                for fn in BK_FILES:
                    src = os.path.join(root, doc, fn)
                    if os.path.isfile(src):
                        shutil.copy(src, os.path.join(bp, fn))
            with io.open(os.path.join(root, doc, "metadata.json"), "w",
                         encoding="utf-8", newline="\n") as f:
                json.dump(merged, f, ensure_ascii=False, indent=1)
            # 派生字段随 body 刷新，然后把非目标键钉回原值
            _run_stages(doc, root, ("normalize",))
            after = json.load(io.open(os.path.join(root, doc, "metadata.json"), encoding="utf-8"))
            # normalize 会重算 document_type（2005 实测被改回 article）——目标字段以 merged 为准
            for k in ALLOWED:
                if k in merged:
                    after[k] = merged[k]
            pin = []
            for k in list(after):
                if k in ALLOWED or k in DERIVED:
                    continue
                if after.get(k) != orig.get(k):
                    after[k] = orig.get(k)
                    pin.append(k)
            with io.open(os.path.join(root, doc, "metadata.json"), "w",
                         encoding="utf-8", newline="\n") as f:
                json.dump(after, f, ensure_ascii=False, indent=1)
            if pin:
                pinned.append((z, doc, sorted(pin)))
            b1 = len(after.get("body") or "")
        else:
            b1 = len(merged.get("body") or "")

        ok.append({"zone": z, "doc": doc, "class": cls,
                   "body_before": b0, "body_after": b1, "changed": sorted(changed),
                   "document_type": merged.get("document_type")})

    print("\n=== 结果（%s）===" % ("APPLY" if a.apply else "DRY-RUN"))
    for r in ok:
        print("  %-46s %-24s body %4d -> %4d  %s"
              % (r["doc"][:46], r["class"][:24], r["body_before"], r["body_after"],
                 ",".join(r["changed"])))
    if skipped:
        print("  无变化 %d 篇：%s" % (len(skipped), ", ".join(d for _, d, _ in skipped)))
    if pinned:
        print("  已钉回非目标字段 %d 篇：%s"
              % (len(pinned), "; ".join("%s(%s)" % (d, ",".join(k)) for _, d, k in pinned)))
    print("  合计 改动 %d / 无变化 %d" % (len(ok), len(skipped)))

    if not a.apply:
        print("\n[dry-run] 未写入。加 --apply 真写。")
        return 0

    man = []
    old_man = {}
    _mp = os.path.join(BK, "MANIFEST.json")
    if os.path.isfile(_mp):
        try:
            old_man = {(x["zone"], x["doc"]): x
                       for x in (json.load(io.open(_mp, encoding="utf-8")).get("files") or [])}
        except Exception:
            old_man = {}
    for r in ok:
        mp = os.path.join(ZR[r["zone"]], r["doc"], "metadata.json")
        man.append({"zone": r["zone"], "doc": r["doc"],
                    "path": "%s/%s/metadata.json" % (r["zone"], r["doc"]),
                    "sha_after": sha256(mp),
                    "body_before": r["body_before"], "body_after": r["body_after"],
                    "changed": r["changed"]})
    for r in ok:
        old_man[(r["zone"], r["doc"])] = [x for x in man
                                          if x["zone"] == r["zone"] and x["doc"] == r["doc"]][0]
    man = list(old_man.values())
    os.makedirs(BK, exist_ok=True)
    with io.open(os.path.join(BK, "MANIFEST.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump({"task": TASK, "count": len(man), "files": man,
                   "allowed_keys": sorted(ALLOWED), "derived_keys": sorted(DERIVED),
                   "dt_fix": {"%s/%s" % k: v[0] for k, v in DT_FIX.items()},
                   "dt_fix_reason": {"%s/%s" % k: v[1] for k, v in DT_FIX.items()}},
                  f, ensure_ascii=False, indent=1)
    print("[apply] 已写 %d 篇，备份 -> %s" % (len(man), BK))
    print("恢复：python coordination/tasks/%s/backfill_body.py --restore" % TASK)
    return 0


if __name__ == "__main__":
    sys.exit(main())
