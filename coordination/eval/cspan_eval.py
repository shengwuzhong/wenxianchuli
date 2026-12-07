# -*- coding: utf-8 -*-
"""cspan 规则改动效果测量：在临时根上重跑 gold 283 篇的 cspan，只比 citation_spans。

不碰 out/：每篇把 metadata.json 复制到临时目录，unified/merged/pages 用 junction 指回原目录。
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


def same_v2(gold, pred):
    gn, gy = marks(gold)
    pn, py = marks(pred)
    if not gn and not gy:
        return False
    return gn == pn and gy == py


def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"), encoding="utf-8"))
    tmp = tempfile.mkdtemp(prefix="cspan_eval_")
    before_v1 = after_v1 = before_v2 = after_v2 = 0
    cov_b = cov_a = noise_b = noise_a = 0.0
    cov_n = 0
    n = 0
    gained, lost = [], []
    for d in gold.get("docs") or []:
        if (d.get("presence") or {}).get("引文句") != "present":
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
            C.cspan_doc(d["doc"], tmp)
        except Exception as ex:
            print("  ! %s 失败: %s" % (d["doc"], str(ex)[:60]))
            continue
        cur = json.load(io.open(os.path.join(dst, "metadata.json"), encoding="utf-8"))
        pred = da.val(cur, "citation_spans") or []
        gv = d.get("citation_spans") or []
        o = da.val(json.load(io.open(os.path.join(src, "metadata.json"), encoding="utf-8")), "citation_spans") or []
        n += 1
        b1, a1 = da.same("引文句", gv, o), da.same("引文句", gv, pred)
        b2, a2 = same_v2(gv, o), same_v2(gv, pred)
        before_v1 += b1; after_v1 += a1
        before_v2 += b2; after_v2 += a2
        # 召回/多余（W1 的主指标）：gold 标记覆盖率与多余率
        gn, gy = marks(gv)
        G = gn | gy
        if G:
            on, oy = marks(o)
            pn2, py2 = marks(pred)
            cov_b += len(G & (on | oy)) / float(len(G))
            cov_a += len(G & (pn2 | py2)) / float(len(G))
            noise_b += len((on | oy) - G) / float(len(G))
            noise_a += len((pn2 | py2) - G) / float(len(G))
            cov_n += 1
        if not b1 and a1:
            gained.append(d["doc"])
        elif b1 and not a1:
            lost.append(d["doc"])
    print("分母 %d" % n)
    print("旧口径: %d -> %d" % (before_v1, after_v1))
    print("新口径: %d -> %d" % (before_v2, after_v2))
    if cov_n:
        print("平均召回: %.1f%% -> %.1f%% (%+.1fpp)"
              % (100.0 * cov_b / cov_n, 100.0 * cov_a / cov_n,
                 100.0 * (cov_a - cov_b) / cov_n))
        print("平均多余率: %.1f%% -> %.1f%% (%+.1fpp)"
              % (100.0 * noise_b / cov_n, 100.0 * noise_a / cov_n,
                 100.0 * (noise_a - noise_b) / cov_n))
    print("由错变对 %d 篇: %s" % (len(gained), ", ".join(gained[:12])))
    print("由对变错 %d 篇: %s" % (len(lost), ", ".join(lost[:12])))
    shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
