# -*- coding: utf-8 -*-
"""拆开 golden 差异: 哪些是本任务前就有的漂移, 哪些由本任务引入。"""
import io, json, os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)
import golden as G

d = os.path.join(ROOT, "golden", "main")
for f in sorted(os.listdir(d)):
    if not f.endswith(".json"):
        continue
    doc = f[:-5]
    exp = json.load(io.open(os.path.join(d, f), encoding="utf-8"))["metadata"]
    pre_fp = os.path.join(ROOT, "out", doc, G.PRE_RUN_NAME)
    cur_fp = os.path.join(ROOT, "out", doc, "metadata.json")
    if not os.path.isfile(pre_fp):
        print("%-42s 无跑前备份" % doc); continue
    pre = json.load(io.open(pre_fp, encoding="utf-8"))
    cur = json.load(io.open(cur_fp, encoding="utf-8"))
    d_pre = G.diff_meta(exp, pre)
    d_cur = G.diff_meta(pre, cur)
    print("%-42s 任务前漂移 %d 处 %s | 本任务引入 %d 处 %s" % (
        doc, len(d_pre), [x[0] for x in d_pre], len(d_cur), [x[0] for x in d_cur]))
