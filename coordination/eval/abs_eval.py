# -*- coding: utf-8 -*-
"""abs 规则改动测量：临时根重跑 gold 的 abstract/abstract_en，只比「摘要」。

不碰 out/。分母口径与 direct_accuracy 一致：presence=present 且 gold 有值。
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
from metapy import abs as A  # noqa: E402


def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"), encoding="utf-8"))
    tmp = tempfile.mkdtemp(prefix="abs_eval_")
    n = b_ok = a_ok = b_zero = a_zero = 0
    gained, lost = [], []
    for d in gold.get("docs") or []:
        if (d.get("presence") or {}).get("摘要") != "present":
            continue
        gv = d.get("abstract")
        if not da.els(gv):
            continue          # 不可核验，不计分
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
            A.abstract_doc(d["doc"], tmp)
        except Exception as ex:
            print("  ! %s 失败: %s" % (d["doc"], str(ex)[:60]))
            continue
        old = da.val(json.load(io.open(os.path.join(src, "metadata.json"), encoding="utf-8")), "abstract") or ""
        new = da.val(json.load(io.open(os.path.join(dst, "metadata.json"), encoding="utf-8")), "abstract") or ""
        n += 1
        bo, ao = da.same("摘要", gv, old), da.same("摘要", gv, new)
        b_ok += bo; a_ok += ao
        b_zero += (not old); a_zero += (not new)
        if not bo and ao:
            gained.append(d["doc"])
        elif bo and not ao:
            lost.append(d["doc"])
    print("分母 %d（presence=present 且 gold 有值）" % n)
    print("摘要正确: %d -> %d" % (b_ok, a_ok))
    print("abstract 为空: %d -> %d" % (b_zero, a_zero))
    print("由错变对 %d: %s" % (len(gained), ", ".join(gained[:10])))
    print("由对变错 %d: %s" % (len(lost), ", ".join(lost[:10])))
    shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
