# -*- coding: utf-8 -*-
"""把备份 metadata 里的 llm 记录补回 ner_lite 产物。

背景: entity_doc 每次重跑会用「本轮规则结果 + 产物里的 llm 记录」重写产物；如果某条 llm
记录在上一轮被误剪（或产物被重建时漏掉），它就永久消失（01510 的两条数据集实证）。
本脚本以 §5.1 备份的 metadata 为准把 llm 记录补回去，再重跑 entity 让守卫重新判定。
"""
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, WT)
from metapy.entity import entity_product_paths, _write_json  # noqa: E402

BK = os.path.join(WT, "coordination", "backups", "T-20261202-JP-ENT-FP", "r2")
ZONES = {"A": os.path.join(WT, "out"), "B": os.path.join(WT, "zones", "zone_b", "out")}
KIND = (("funding", "funding"), ("software", "software"), ("datasets", "dataset"))


def L(p):
    with io.open(p, encoding="utf-8-sig") as f:
        return json.load(f)


def main():
    man = L(os.path.join(BK, "MANIFEST.json"))
    n_doc = n_rec = 0
    for x in man["files"]:
        z, doc = x["zone"], x["doc"]
        bm = os.path.join(BK, z, doc, "metadata.json")
        if not os.path.isfile(bm):
            continue
        old = L(bm)
        base = ZONES[z]
        fp, afp = entity_product_paths(doc, base, None)
        if not os.path.isfile(fp):
            continue
        prod = L(fp)
        recs = prod.get("records") or []
        have = {(r.get("kind"), (r.get("name_model") or "").strip()) for r in recs}
        added = 0
        for field, kind in KIND:
            for r in old.get(field) or []:
                if "llm" not in (r.get("sources") or []):
                    continue
                nm = (r.get("name_model") or "").strip()
                if (kind, nm) in have:
                    continue
                rec = dict(r)
                rec["kind"] = kind
                rec.setdefault("source", "llm")
                recs.append(rec)
                have.add((kind, nm))
                added += 1
        if added:
            prod["records"] = recs
            _write_json(fp, prod)
            if os.path.isfile(afp):
                au = L(afp)
                au["extraction_mode"] = "rules+llm"
                _write_json(afp, au)
            n_doc += 1
            n_rec += added
            print("补回 %-45s +%d" % (doc, added))
    print("docs=%d records=%d" % (n_doc, n_rec))


if __name__ == "__main__":
    main()
