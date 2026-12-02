# -*- coding: utf-8 -*-
"""按清单重跑单个元数据阶段（配 RESTORE.md 用，T-20261202-JP-HYGIENE）。

只做「恢复备份 → 用当前代码重算」的第二步，不改抽取逻辑：
  abs      → metapy.abs.abstract_doc + normalize（摘要/关键词 → 规范化/闸门）
  entity   → metapy.entity.entity_doc + normalize（正文/规则实体 → 规范化）
  issue    → metapy.issue.issue_doc + normalize（刊名/年卷期 → 兜底/闸门）

用法:
  python coordination/tasks/T-20261202-JP-HYGIENE/rerun_stage.py --stage abs \
      --from-manifest coordination/backups/T-20261202-JP-ABS-PRECISION/MANIFEST.json --apply
  python ... --stage entity --zone B --docs-file docs.txt --apply

注意: 本脚本**不备份**。前提是先跑对应 backfill 的 --restore（原始快照仍在备份目录），
重跑失败就再 --restore 盖回，不会污染原始 MANIFEST。
"""
import argparse
import io
import json
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, ROOT)

ZONES = {"A": os.path.join(ROOT, "out"), "B": os.path.join(ROOT, "zones", "zone_b", "out")}
STAGE_FN = {"abs": "abstract_doc", "entity": "entity_doc", "issue": "issue_doc"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", required=True, choices=sorted(STAGE_FN))
    ap.add_argument("--zone", default="A", choices=sorted(ZONES))
    ap.add_argument("--docs-file")
    ap.add_argument("--from-manifest")
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()

    docs = []
    if a.docs_file:
        with io.open(a.docs_file, encoding="utf-8-sig") as f:
            docs = [x.strip() for x in f if x.strip() and not x.startswith("#")]
    if a.from_manifest:
        with io.open(a.from_manifest, encoding="utf-8-sig") as f:
            man = json.load(f)
        for x in man.get("files") or []:
            if x.get("zone") == a.zone and x.get("doc"):
                docs.append(x["doc"])
    docs = sorted(set(docs))
    if not docs:
        print("没有文档清单（--docs-file 或 --from-manifest --zone）")
        return 2

    out_root = ZONES[a.zone]
    mod = __import__("metapy." + a.stage, fromlist=["*"])
    fn = getattr(mod, STAGE_FN[a.stage])
    from metapy.normalize_meta import normalize_doc

    ok = fail = skip = 0
    for doc in docs:
        dd = os.path.join(out_root, doc)
        if not os.path.isfile(os.path.join(dd, "metadata.json")):
            skip += 1
            print("SKIP", doc, "(no metadata.json)")
            continue
        if not a.apply:
            print("WOULD", doc)
            ok += 1
            continue
        try:
            fn(doc, out_root)
            normalize_doc(doc, out_root)
            ok += 1
            print("OK  ", doc)
        except Exception as e:
            fail += 1
            print("FAIL", doc, e)
            if os.environ.get("KCI_TRACEBACK"):
                print(traceback.format_exc())
    print("stage=%s zone=%s docs=%d ok=%d fail=%d skip=%d apply=%s"
          % (a.stage, a.zone, len(docs), ok, fail, skip, a.apply))
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
