# -*- coding: utf-8 -*-
"""一键重放今天的定点回刷（T-20261209-PATCH-REAPPLY）。

用途：GUI/云端重跑会把 `out/**/metadata.json` 整篇重写，今天是「规则改进 + 定点回刷」两层，
重跑只带回规则层，回刷层会被冲掉。任何重跑之后执行本脚本，即可把回刷层补回去。

顺序固定（后面依赖前面的结果）：
  1. 参考文献首作者剥编号（原地改字符串，幂等）
  2. 摘要填空/可举证替换（apply_abs.py，自带闸门与备份）
  3. 作者/机构填空（apply_front.py，只填空、且首页须有 ★ 作者行）

每一步都自带 dry-run 语义：本脚本用 --apply 直接写，但每步都有逐篇闸门，重复执行不会反复改。
用法: python coordination/tasks/T-20261209-PATCH-REAPPLY/reapply_all.py [--check]
      --check 只统计不回刷（用于确认重跑冲掉了多少）。
"""
import argparse
import io
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
from metapy.refs import _strip_entry_num  # noqa: E402
import direct_accuracy as da  # noqa: E402

PY = sys.executable
ROOTS = (("A", os.path.join(ROOT, "out")), ("B", os.path.join(ROOT, "zones", "zone_b", "out")))
NUM = re.compile(u"^[\\[［(（]?\\s*\\d{1,3}\\s*[\\]］)）\\.．、]")


def strip_refs(apply):
    docs = ents = 0
    for _z, root in ROOTS:
        if not os.path.isdir(root):
            continue
        for doc in sorted(os.listdir(root)):
            fp = os.path.join(root, doc, "metadata.json")
            if not os.path.isfile(fp):
                continue
            try:
                m = json.load(io.open(fp, encoding="utf-8"))
            except Exception:
                continue
            refs = da.val(m, "references")
            if not isinstance(refs, list):
                continue
            n = 0
            for e in refs:
                if not isinstance(e, dict):
                    continue
                a = e.get("authors")
                if isinstance(a, list) and a and isinstance(a[0], str) and NUM.match(a[0]):
                    c = _strip_entry_num(a[0])
                    if c and c != a[0]:
                        a[0] = c
                        n += 1
            if n:
                docs += 1
                ents += n
                if apply:
                    tmp = fp + ".tmp"
                    with io.open(tmp, "w", encoding="utf-8", newline="\n") as f:
                        f.write(json.dumps(m, ensure_ascii=False, indent=1))
                    os.replace(tmp, fp)
    return docs, ents


def run(script, extra=()):
    cmd = [PY, os.path.join(ROOT, script)] + list(extra)
    print("  $ %s %s" % (os.path.basename(script), " ".join(extra)))
    r = subprocess.run(cmd, cwd=ROOT)
    if r.returncode != 0:
        raise SystemExit("失败: %s (exit %d)" % (script, r.returncode))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="只统计，不回刷")
    a = ap.parse_args()
    apply = not a.check
    print("== 1/3 参考文献剥条目编号 ==")
    d, n = strip_refs(apply)
    print("  %s: %d 篇 / %d 条" % ("已修" if apply else "待修", d, n))
    if a.check:
        return
    print("== 2/3 摘要 ==")
    run("coordination/tasks/T-20261209-ABS-VALUE/apply_abs.py", ("--root", "both", "--apply"))
    print("== 3/3 作者/机构 ==")
    run("coordination/tasks/T-20261209-FRONT-FILL/apply_front.py", ("--apply",))
    print("\n完成。下一步验收:")
    print("  python coordination/eval/direct_accuracy.py --out coordination/eval/direct_accuracy_after_1209.json")
    print("  python coordination/eval/eval_16class.py")
    print("  python golden.py run --ws main        # 必须 15/15")


if __name__ == "__main__":
    main()
