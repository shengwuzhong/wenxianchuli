# -*- coding: utf-8 -*-
"""refs 规则改动测量：在临时根重跑 gold 的 references 段，不碰 out/。

metadata.json 复制到临时目录，unified/merged/pages 用 junction 指回原目录。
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
from metapy import refs as R  # noqa: E402


def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"), encoding="utf-8"))
    tmp = tempfile.mkdtemp(prefix="refs_eval_")
    n = 0
    b_ok = a_ok = 0
    b_zero = a_zero = 0
    gained, lost = [], []
    for d in gold.get("docs") or []:
        if (d.get("presence") or {}).get("参考文献") != "present":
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
            R.refs_doc(d["doc"], tmp)
        except Exception as ex:
            print("  ! %s 失败: %s" % (d["doc"], str(ex)[:70]))
            continue
        old = da.val(json.load(io.open(os.path.join(src, "metadata.json"), encoding="utf-8")), "references") or []
        new = da.val(json.load(io.open(os.path.join(dst, "metadata.json"), encoding="utf-8")), "references") or []
        gv = d.get("references") or []
        n += 1
        bo, ao = da.same("参考文献", gv, old), da.same("参考文献", gv, new)
        b_ok += bo; a_ok += ao
        b_zero += (len(old) == 0); a_zero += (len(new) == 0)
        if not bo and ao:
            gained.append(d["doc"])
        elif bo and not ao:
            lost.append(d["doc"])
    print("分母 %d" % n)
    print("参考文献正确: %d -> %d" % (b_ok, a_ok))
    print("references=0 篇数: %d -> %d" % (b_zero, a_zero))
    print("由错变对 %d: %s" % (len(gained), ", ".join(gained[:10])))
    print("由对变错 %d: %s" % (len(lost), ", ".join(lost[:10])))
    shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
