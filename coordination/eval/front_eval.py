# -*- coding: utf-8 -*-
"""作者/机构规则改动测量：临时根重跑 front 阶段，只比「作者」「机构」。

不碰 out/。分母口径与 direct_accuracy 一致（presence=present 且 gold 有值）。
"""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
import direct_accuracy as da  # noqa: E402
from metapy import front as F  # noqa: E402


def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"), encoding="utf-8"))
    tmp = tempfile.mkdtemp(prefix="front_eval_")
    res = {c: [0, 0, 0, 0, 0] for c in ("作者", "机构")}   # before_ok, after_ok, n, b_zero, a_zero
    gained = {c: [] for c in res}
    lost = {c: [] for c in res}
    for d in gold.get("docs") or []:
        pres = d.get("presence") or {}
        if pres.get("作者") != "present" and pres.get("机构") != "present":
            continue
        src = os.path.join(da.ROOTS[d["zone"]], d["doc"])
        if not os.path.isfile(os.path.join(src, "metadata.json")):
            continue
        dst = os.path.join(tmp, d["doc"])
        os.makedirs(dst, exist_ok=True)
        shutil.copy2(os.path.join(src, "metadata.json"), os.path.join(dst, "metadata.json"))
        for sub in ("unified", "merged", "pages"):
            s = os.path.join(src, sub)
            if os.path.isdir(s):
                subprocess.run(["cmd", "/c", "mklink", "/J", os.path.join(dst, sub), s],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            F.front_doc(d["doc"], tmp)
        except Exception as ex:
            print("  ! %s 失败: %s" % (d["doc"], str(ex)[:60]))
            continue
        old = json.load(io.open(os.path.join(src, "metadata.json"), encoding="utf-8"))
        new = json.load(io.open(os.path.join(dst, "metadata.json"), encoding="utf-8"))
        for cls, gfield, pfield in (("作者", "authors", "authors"),
                                    ("机构", "affiliations", "affiliations")):
            if pres.get(cls) != "present":
                continue
            gv = d.get(gfield)
            if not da.els(gv):
                continue
            o, n = da.val(old, pfield), da.val(new, pfield)
            st = res[cls]
            st[2] += 1
            bo, ao = da.same(cls, gv, o), da.same(cls, gv, n)
            st[0] += bo
            st[1] += ao
            st[3] += (not da.els(o))
            st[4] += (not da.els(n))
            if not bo and ao:
                gained[cls].append(d["doc"])
            elif bo and not ao:
                lost[cls].append(d["doc"])
    for cls in ("作者", "机构"):
        b, a2, n, bz, az = res[cls]
        print("%s: 分母 %d | 正确 %d -> %d | 空值 %d -> %d" % (cls, n, b, a2, bz, az))
        if gained[cls]:
            print("  由错变对 %d: %s" % (len(gained[cls]), ", ".join(gained[cls][:8])))
        if lost[cls]:
            print("  由对变错 %d: %s" % (len(lost[cls]), ", ".join(lost[cls][:8])))
    shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
