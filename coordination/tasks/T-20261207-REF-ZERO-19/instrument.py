# -*- coding: utf-8 -*-
"""T-20261207-REF-ZERO-19: 失败点定位（只读，monkeypatch 不落盘到 out/）。

在 scratch 副本上跑 refs.refs_doc，运行期包一层：
  _split_entries_block  记录每个块切出几段、首段前 60 字
  _entry_like           记录每段通过/被拒
  _complete / _ay_head  仅供人工核对
输出每篇：块数、切成段数、被拒段数、被拒样例（含块 uid 定位）。
"""
import contextlib
import io
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, ROOT)
SCRATCH = os.path.join(HERE, "_scratch2")

from metapy import refs  # noqa: E402

LOG = []

_orig_split = refs._split_entries_block
_orig_entry = refs._entry_like


def _split(t, style):
    pieces = _orig_split(t, style)
    LOG.append({"k": "split", "style": style, "n": len(pieces),
                "head": (t or "")[:70].replace("\n", " "),
                "pieces": [(str(n)[:4], (p or "")[:50].replace("\n", " ")) for n, p in pieces]})
    return pieces


def _entry(e, n):
    ok = _orig_entry(e, n)
    LOG.append({"k": "entry", "ok": bool(ok), "num": n, "t": (e or "")[:80].replace("\n", " ")})
    return ok


refs._split_entries_block = _split
refs._entry_like = _entry


def run(doc, zone):
    base = os.path.join(ROOT, "out") if zone == "A" else os.path.join(ROOT, "zones", "zone_b", "out")
    src = os.path.join(base, doc)
    dst = os.path.join(SCRATCH, doc)
    if os.path.isdir(dst):
        shutil.rmtree(dst)
    os.makedirs(dst)
    if os.path.isdir(os.path.join(src, "unified")):
        shutil.copytree(os.path.join(src, "unified"), os.path.join(dst, "unified"))
    for name in ("metadata.json", "metadata_audit.json"):
        p = os.path.join(src, name)
        if os.path.isfile(p):
            shutil.copy2(p, os.path.join(dst, name))
    LOG.clear()
    buf = io.StringIO()
    os.environ.pop("KCI_REFS_DEBUG", None)
    try:
        with contextlib.redirect_stdout(buf):
            refs.refs_doc(doc, SCRATCH)
    except Exception as e:  # noqa
        import traceback
        LOG.append({"k": "ERR", "t": traceback.format_exc()[-600:]})
    after = 0
    p2 = os.path.join(dst, "metadata.json")
    if os.path.isfile(p2):
        with io.open(p2, encoding="utf-8") as f:
            after = len(json.load(f).get("references") or [])
    shutil.rmtree(dst, ignore_errors=True)
    splits = [x for x in LOG if x["k"] == "split"]
    ents = [x for x in LOG if x["k"] == "entry"]
    return {"doc": doc, "zone": zone, "stderr_msg": buf.getvalue().strip()[:200],
            "after": after, "splits": splits, "rejected": [x for x in ents if not x["ok"]],
            "passed": [x for x in ents if x["ok"]],
            "err": [x["t"] for x in LOG if x["k"] == "ERR"]}


def main():
    import csv
    with io.open(os.path.join(ROOT, "coordination", "eval", "tasks_inputs", "refs_zero_targets.csv"),
                 encoding="utf-8-sig") as f:
        targets = list(csv.DictReader(f))
    if os.path.isdir(SCRATCH):
        shutil.rmtree(SCRATCH)
    os.makedirs(SCRATCH)
    out = []
    for r in targets:
        d = run(r["doc"].strip(), r["zone"].strip())
        out.append(d)
        print("#### %s  after=%s  块=%d 段=%d 拒=%d 过=%d  %s" % (
            d["doc"][:44], d["after"], len(d["splits"]), sum(s["n"] for s in d["splits"]),
            len(d["rejected"]), len(d["passed"]), d["stderr_msg"][:40]))
        for s in d["splits"][:4]:
            print("    split[%s] n=%d %s" % (s["style"], s["n"], s["head"][:60]))
        for x in d["rejected"][:4]:
            print("    REJ num=%s %s" % (x["num"], x["t"][:70]))
    with io.open(os.path.join(HERE, "instrument_result.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
