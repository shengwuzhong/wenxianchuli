# -*- coding: utf-8 -*-
"""引文句召回诊断：在临时根重跑 cspan，按「限制因素」给 gold 237 篇分档。

不改 out/。输出：
  分档计数 + 每档样例(篇名/refs 数/span 数/gold 与 pred 的编号与年份集合)
"""
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
import direct_accuracy as da  # noqa: E402
from metapy import cspan as C  # noqa: E402


def marks(xs):
    num, year = set(), set()
    for x in (xs or []):
        t = x.get("citation_text") if isinstance(x, dict) else x
        for tok in re.split(u"[,，、;；/]", str(t or "")):
            for n in re.findall(r"\d+", tok):
                v = int(n)
                if 1900 <= v <= 2030:
                    year.add(v)
                elif 1 <= v <= 999:
                    num.add(v)
    return num, year


def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"), encoding="utf-8"))
    tmp = tempfile.mkdtemp(prefix="cite_diag_")
    rows = []
    for d in gold.get("docs") or []:
        if (d.get("presence") or {}).get("引文句") != "present":
            continue
        src = os.path.join(da.ROOTS[d["zone"]], d["doc"])
        if not os.path.isfile(os.path.join(src, "metadata.json")):
            continue
        meta = json.load(io.open(os.path.join(src, "metadata.json"), encoding="utf-8"))
        refs = da.val(meta, "references") or []
        dst = os.path.join(tmp, d["doc"])
        os.makedirs(dst, exist_ok=True)
        shutil.copy2(os.path.join(src, "metadata.json"), os.path.join(dst, "metadata.json"))
        for sub in ("unified", "merged", "pages"):
            s = os.path.join(src, sub)
            if os.path.isdir(s):
                subprocess.run(["cmd", "/c", "mklink", "/J", os.path.join(dst, sub), s],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            C.cspan_doc(d["doc"], tmp)
        except Exception:
            continue
        cur = json.load(io.open(os.path.join(dst, "metadata.json"), encoding="utf-8"))
        pred = da.val(cur, "citation_spans") or []
        gn, gy = marks(d.get("citation_spans") or [])
        pn, py = marks(pred)
        if not gn and not gy:
            continue
        if gn == pn and gy == py:
            cat = "OK"
        elif not refs:
            cat = "A_无文献表"
        elif not pn and not py:
            cat = "B_有表无标记"
        elif pn <= gn and py <= gy:
            cat = "C_漏"
        elif gn <= pn and gy <= py:
            cat = "D_多"
        else:
            cat = "E_又漏又多"
        rows.append((cat, d["doc"], len(refs), len(pred), sorted(gn)[:6], sorted(pn)[:6]))
    from collections import Counter
    cnt = Counter(r[0] for r in rows)
    print("分母 %d" % len(rows))
    for k in ("OK", "A_无文献表", "B_有表无标记", "C_漏", "D_多", "E_又漏又多"):
        print("  %-12s %d" % (k, cnt[k]))
    for k in ("A_无文献表", "B_有表无标记", "C_漏", "D_多", "E_又漏又多"):
        print("\n--- %s 样例" % k)
        for cat, doc, nr, np_, gn, pn in [r for r in rows if r[0] == k][:6]:
            print("  %-42s refs=%-3d spans=%-3d g=%s p=%s" % (doc[:42], nr, np_, gn, pn))
    shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
