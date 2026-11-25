# -*- coding: utf-8 -*-
r"""重跑 25 篇包的"裸管线"四字段抽取, 供 tools/eval_corpus25_accuracy.py 评估。

为什么需要: 交付包里的 metadata.json 在打包前被人工核对值回写过
(俄葡法/pt_affil_apply.py 回写葡语作者+机构, 俄葡法/A.fr10/tools/build_delivery.py
回写法语四字段), 直接对金标算准确率会得到构造出来的 100%。本脚本只读包内
unified/ 与 pages/, 在 out_agent/raw_eval/<doc>/ 里重跑 front + issue,
得到未回写的预测, 再喂给评估脚本:

  py tools/eval_corpus25_raw_regen.py
  py tools/eval_corpus25_accuracy.py --pred-root out_agent/raw_eval \
      --json coordination/eval/corpus25_raw_accuracy.json \
      --md coordination/eval/corpus25_raw_accuracy.md

不修改交付包内任何文件; 只写 out_agent/(已被 .gitignore 忽略)。
"""
import io
import json
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = os.path.join(ROOT, ".venv", "Scripts", "python.exe")
if not os.path.exists(PY):
    PY = sys.executable
CORPUS = os.path.join(ROOT, "25篇四实体论文")
OUT = os.path.join(ROOT, "out_agent", "raw_eval")
FOLDERS = ("日语", "法语", "葡语")


def main():
    docs = []
    for folder in FOLDERS:
        base = os.path.join(CORPUS, folder)
        if not os.path.isdir(base):
            continue
        for name in sorted(os.listdir(base)):
            src = os.path.join(base, name)
            if not os.path.isdir(src):
                continue
            meta = json.load(io.open(os.path.join(src, "metadata.json"), encoding="utf-8"))
            doc = meta.get("doc") or name
            dst = os.path.join(OUT, doc)
            os.makedirs(dst, exist_ok=True)
            for sub in ("unified", "pages"):
                s, t = os.path.join(src, sub), os.path.join(dst, sub)
                if os.path.isdir(s) and not os.path.isdir(t):
                    shutil.copytree(s, t)
            docs.append(doc)

    ok = 0
    for doc in docs:
        failed = False
        for stage in ("front", "issue"):
            p = subprocess.run([PY, "metadata.py", doc, "--out", "out_agent/raw_eval",
                                "--stage", stage], cwd=ROOT, text=True,
                               encoding="utf-8", errors="replace",
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            if p.returncode != 0:
                print("FAIL", doc, stage, p.returncode, (p.stdout or "")[-300:])
                failed = True
                break
        if not failed:
            ok += 1
            print("OK", doc, flush=True)
    print("done %d/%d -> %s" % (ok, len(docs), OUT))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
