# -*- coding: utf-8 -*-
"""单篇复跑并打印**完整 traceback**（refresh 子进程只留了异常类型，SystemExit 的来路看不到）。"""
import os, sys, io, traceback
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)
doc = sys.argv[1]
zone = sys.argv[2] if len(sys.argv) > 2 else 'B'
base = os.path.join(ROOT, 'out') if zone == 'A' else os.path.join(ROOT, 'zones', 'zone_b', 'out')
import stages
IDS = ["m3", "refs", "frefs", "front", "abs", "issue", "cspan", "entity", "vertical", "normalize"]
try:
    r = stages.run(doc, IDS, out_root=base, log=lambda s: sys.stdout.write(str(s) + "\n"))
    print("OK", r.get("ok"))
except BaseException:
    traceback.print_exc()
    sys.stdout.flush()
    raise SystemExit(3)
