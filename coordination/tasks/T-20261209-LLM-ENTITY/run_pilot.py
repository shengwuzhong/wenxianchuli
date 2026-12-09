# -*- coding: utf-8 -*-
"""LLM 实体提名小批试投（T-20261209-LLM-ENTITY）。

用途：对「数据集/软件/基金」漏抽的篇跑 `ner_lite.py`（zjlab DeepSeek-V4.1-Flash），
产物落 `out_llm_trial/fds_extract/ner_lite/<doc>/ner_lite.json`，再由
`coordination/eval/entity_apply.py --apply` 做**只增不减**的字段合并。

密钥：环境变量 `KCI_ZJLAB_KEY`，或本地文件 `.zjlab.key`（已在 .gitignore）。

用法:
  python coordination/tasks/T-20261209-LLM-ENTITY/run_pilot.py --select 20        # 打印将投放的篇
  python coordination/tasks/T-20261209-LLM-ENTITY/run_pilot.py --select 20 --run  # 真跑 ner_lite
"""
import argparse
import io
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
import direct_accuracy as da  # noqa: E402

GOLD = os.path.join(ROOT, "coordination", "eval", "eval16_gold.json")
FIELDS = ("数据集", "软件", "基金")


def ensure_key():
    if os.environ.get("KCI_ZJLAB_KEY"):
        return "env"
    fp = os.path.join(ROOT, ".zjlab.key")
    if os.path.isfile(fp):
        k = io.open(fp, encoding="utf-8").read().strip()
        if k:
            os.environ["KCI_ZJLAB_KEY"] = k
            return ".zjlab.key"
    raise SystemExit("缺少 KCI_ZJLAB_KEY（环境变量或 .zjlab.key 文件）")


def select(limit):
    """挑「gold 判定该字段存在、但当前为空或条目更少」的篇；同篇只投一次。"""
    gold = json.load(io.open(GOLD, encoding="utf-8"))
    picked, seen = [], set()
    for d in gold.get("docs") or []:
        pres = d.get("presence") or {}
        if not any(pres.get(f) == "present" for f in FIELDS):
            continue
        if d["doc"] in seen:
            continue
        dd = os.path.join(da.ROOTS[d["zone"]], d["doc"])
        fp = os.path.join(dd, "metadata.json")
        if not os.path.isfile(fp) or not os.path.isdir(os.path.join(dd, "unified")):
            continue
        m = json.load(io.open(fp, encoding="utf-8"))
        short = 0
        for f, key in (("数据集", "datasets"), ("软件", "software"), ("基金", "funding")):
            if pres.get(f) == "present" and not da.els(da.val(m, key)):
                short += 1
        if short:
            picked.append((d["zone"], d["doc"], short))
            seen.add(d["doc"])
        if len(picked) >= limit:
            break
    return picked


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--select", type=int, default=20)
    ap.add_argument("--run", action="store_true")
    a = ap.parse_args()
    picked = select(a.select)
    print("候选 %d 篇（空实体）" % len(picked))
    for z, doc, n in picked:
        print("  %-52s zone=%s 缺 %d 类" % (doc[:52], z, n))
    if not a.run:
        print("(dry-run，加 --run 才真的调 LLM)")
        return
    src = ensure_key()
    print("密钥来源:", src)
    docs = [d for _z, d, _n in picked]
    cmd = [sys.executable, os.path.join(ROOT, "ner_lite.py")] + docs
    print("$ ner_lite.py <%d docs>" % len(docs))
    r = subprocess.run(cmd, cwd=ROOT)
    if r.returncode != 0:
        raise SystemExit("ner_lite 失败 exit=%d" % r.returncode)
    # zone B 的产物要先挪到 zones/zone_b/out_llm_trial，entity 阶段才读得到
    import shutil
    moved = 0
    src_root = os.path.join(ROOT, "out_llm_trial", "fds_extract", "ner_lite")
    for _z, doc, _n in picked:
        sp = os.path.join(src_root, doc, "ner_lite.json")
        if not os.path.isfile(sp):
            continue
        if os.path.isdir(os.path.join(ROOT, "out", doc, "unified")):
            dst = os.path.join(src_root, doc)
        elif os.path.isdir(os.path.join(ROOT, "zones", "zone_b", "out", doc, "unified")):
            dst = os.path.join(ROOT, "zones", "zone_b", "out_llm_trial", "fds_extract",
                               "ner_lite", doc)
        else:
            continue
        if os.path.abspath(dst) != os.path.abspath(os.path.dirname(sp)):
            os.makedirs(dst, exist_ok=True)
            shutil.copy2(sp, os.path.join(dst, "ner_lite.json"))
            moved += 1
    print("zone B 产物已归位 %d 篇" % moved)
    print("\n下一步（只增不减合并）:")
    print("  python coordination/tasks/T-20261209-LLM-ENTITY/apply_ent_llm.py --apply")


if __name__ == "__main__":
    main()
