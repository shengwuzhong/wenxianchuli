# -*- coding: utf-8 -*-
"""T-20261207-REF-ZERO-19: 隔离探针。

对每篇：
  ① 读磁盘上真实 metadata.json 的 references 条数（现产物口径，可能就是 0）；
  ② 把 unified/ + metadata.json + metadata_audit.json 复制到临时目录，
     用**当前代码**跑 refs.refs_doc（不会碰 out/），拿到新鲜条数与 debug 行；
  ③ 比对：现码能抽到 → 产物陈旧（回刷即可）；现码仍 0 → 真·规则漏抽，记失败点。

只读 out/，不写 out/。
"""
import contextlib
import csv
import io
import json
import os
import re
import shutil
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
sys.path.insert(0, ROOT)
TARGETS = os.path.join(ROOT, "coordination", "eval", "tasks_inputs", "refs_zero_targets.csv")
SCRATCH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_scratch")
OUT_JSON = os.path.join(os.path.dirname(os.path.abspath(__file__)), "probe_result.json")


def doc_dir(doc, zone):
    base = os.path.join(ROOT, "out") if zone == "A" else os.path.join(ROOT, "zones", "zone_b", "out")
    return os.path.join(base, doc)


def probe(doc, zone):
    src = doc_dir(doc, zone)
    meta_p = os.path.join(src, "metadata.json")
    before = None
    if os.path.isfile(meta_p):
        with io.open(meta_p, encoding="utf-8") as f:
            before = len(json.load(f).get("references") or [])
    dst = os.path.join(SCRATCH, doc)
    if os.path.isdir(dst):
        shutil.rmtree(dst)
    os.makedirs(dst)
    shutil.copytree(os.path.join(src, "unified"), os.path.join(dst, "unified"))
    for name in ("metadata.json", "metadata_audit.json"):
        p = os.path.join(src, name)
        if os.path.isfile(p):
            shutil.copy2(p, os.path.join(dst, name))
    from metapy import refs
    buf = io.StringIO()
    os.environ["KCI_REFS_DEBUG"] = "1"
    try:
        with contextlib.redirect_stdout(buf):
            refs.refs_doc(doc, SCRATCH)
    except Exception as e:  # noqa
        with io.open(os.path.join(os.path.dirname(OUT_JSON), "probe_errors.log"), "a", encoding="utf-8") as f:
            f.write("%s\t%r\n" % (doc, e))
    log = buf.getvalue()
    after = None
    p2 = os.path.join(dst, "metadata.json")
    if os.path.isfile(p2):
        with io.open(p2, encoding="utf-8") as f:
            after = len(json.load(f).get("references") or [])
    dbg = [ln for ln in log.splitlines() if "refs-debug" in ln or ln.startswith("==") or "无文献" in ln]
    shutil.rmtree(dst, ignore_errors=True)
    return {"doc": doc, "zone": zone, "before": before, "after": after, "log": dbg}


def main():
    with io.open(TARGETS, encoding="utf-8-sig") as f:
        targets = list(csv.DictReader(f))
    if os.path.isdir(SCRATCH):
        shutil.rmtree(SCRATCH)
    os.makedirs(SCRATCH)
    res = []
    for r in targets:
        d = probe(r["doc"].strip(), r["zone"].strip())
        res.append(d)
        print("%-46s before=%-3s after=%-3s" % (d["doc"][:46], d["before"], d["after"]))
    with io.open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    print("wrote", OUT_JSON)


if __name__ == "__main__":
    main()
