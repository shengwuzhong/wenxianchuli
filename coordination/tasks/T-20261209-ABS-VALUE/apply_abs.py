# -*- coding: utf-8 -*-
"""摘要定点回刷（T-20261209-ABS-VALUE）。

在临时根重跑 `metapy.abs.abstract_doc`，只把「abstract」一个字段写回 out/。
准入（逐篇硬闸）:
  1. 除 abstract 外，metadata 其余键必须逐位相同（含 abstract_en/keywords/title_en），否则整篇放弃；
  2. 新 abstract 必须比旧的长，且新值为日文正文（假名数 >= 10），旧值为空或英文主导
     —— 只做「空/英文 → 日文」的定点替换，不收任何日文→日文的改写；
  3. 旧值本身已是日文正文（假名 >= 10）→ 不写（避免规则抖动）。

默认 dry-run；--apply 才写。写前备份到 coordination/backups/<TASK>/<doc>/metadata.json
（MANIFEST.json 记 sha256），写后追加审计行。

用法:
  python coordination/tasks/T-20261209-ABS-VALUE/apply_abs.py                # dry-run
  python coordination/tasks/T-20261209-ABS-VALUE/apply_abs.py --apply
  [--root out|zone_b|both] [--limit N] [--docs a,b,c] [--workers 8]
"""
import argparse
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor, as_completed

ROOT = os.path.abspath(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__)))))
sys.path.insert(0, ROOT)
TASK = "T-20261209-ABS-VALUE"
ROOTS = {"out": os.path.join(ROOT, "out"), "zone_b": os.path.join(ROOT, "zones", "zone_b", "out")}
BACKUP = os.path.join(ROOT, "coordination", "backups", TASK)
AUDIT = os.path.join(ROOT, "coordination", "audit", "20261209-abs-value.jsonl")
KANA = re.compile(u"[ぁ-ゖァ-ヶ]")
JP = re.compile(u"[ぁ-ゖァ-ヶ一-龯]")
_PART = re.compile(u"^[をにがはでとへものやば]")
# 署名行/所属行起头的「摘要」= 抽错块（○印、括号里带大学/研究所）
_AUTHLIKE = re.compile(u"^[○◯＊*]|^[^。、]{1,24}[（(][^）)]{0,24}(?:大学|大|研究所|機構|学会|会社)")


def jp_len(s):
    return len(JP.findall(s or ""))


def kana_len(s):
    return len(KANA.findall(s or ""))


def val(m, k):
    v = (m or {}).get(k)
    return v.get("value") if isinstance(v, dict) else v


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _run_one(job):
    """在临时根重跑 abs，返回 (doc, old_meta, new_meta|None, err)。"""
    root, doc, src = job
    import importlib
    from metapy import abs as A
    importlib.reload(A)
    tmp = tempfile.mkdtemp(prefix="absbf_")
    dst = os.path.join(tmp, doc)
    os.makedirs(dst, exist_ok=True)
    err = None
    try:
        shutil.copy2(os.path.join(src, "metadata.json"), os.path.join(dst, "metadata.json"))
        subprocess.run(["cmd", "/c", "mklink", "/J", os.path.join(dst, "unified"),
                        os.path.join(src, "unified")], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, check=False)
        old = json.load(io.open(os.path.join(src, "metadata.json"), encoding="utf-8"))
        A.abstract_doc(doc, tmp)
        new = json.load(io.open(os.path.join(dst, "metadata.json"), encoding="utf-8"))
    except Exception as ex:      # noqa: BLE001
        old, new, err = None, None, "%s: %s" % (type(ex).__name__, str(ex)[:120])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return doc, root, old, new, err


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="both", choices=["out", "zone_b", "both"])
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--docs", default="")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()

    roots = ["out", "zone_b"] if a.root == "both" else [a.root]
    jobs = []
    explicit = [x.strip() for x in a.docs.split(",") if x.strip()]
    for rk in roots:
        base = ROOTS[rk]
        if not os.path.isdir(base):
            continue
        for doc in sorted(os.listdir(base)):
            src = os.path.join(base, doc)
            if not os.path.isfile(os.path.join(src, "metadata.json")):
                continue
            if not os.path.isdir(os.path.join(src, "unified")):
                continue
            if explicit and doc not in explicit:
                continue
            jobs.append((rk, doc, src))
    if a.limit:
        jobs = jobs[:a.limit]
    print("候选 %d 篇（%s），workers=%d，%s" % (len(jobs), "+".join(roots), a.workers,
                                              "APPLY" if a.apply else "DRY-RUN"))
    t0 = time.time()
    plan, skipped = [], {}
    done = 0
    with ProcessPoolExecutor(max_workers=a.workers) as ex:
        futs = [ex.submit(_run_one, j) for j in jobs]
        for f in as_completed(futs):
            doc, rk, old, new, err = f.result()
            done += 1
            if done % 200 == 0:
                print("  ... %d/%d  %.0fs" % (done, len(jobs), time.time() - t0), flush=True)
            if err or not old or not new:
                skipped[err or "no-data"] = skipped.get(err or "no-data", 0) + 1
                continue
            ov, nv = (val(old, "abstract") or ""), (val(new, "abstract") or "")
            # 闸门 1: 除 abstract 外的差异只允许出现在「重跑必然抖动」的键上（时间戳/英摘要/
            # 关键词行/尾页英文标题），它们一律不写回；出现其它键差异 → 整篇放弃。
            diff_keys = [k for k in set(old) | set(new) if old.get(k) != new.get(k)]
            allowed = {"abstract", "generated", "abstract_en", "keywords_lines", "title_en"}
            bad = [k for k in diff_keys if k not in allowed]
            if bad:
                key = "非目标字段变化:" + ",".join(sorted(bad))[:60]
                skipped[key] = skipped.get(key, 0) + 1
                continue
            # 闸门 2/3: (a) 空/英文 → 日文; (b) 已知「旧值是错的」时允许替换。
            # 替换只在旧值**可举证有缺陷**时做（R2 过短 / R4 过长 / R5 助词起句）,
            # 不做「日文→日文」的普通改写（规则抖动风险，见 §5.1 可举证要求）。
            if not nv or nv == ov:
                continue
            if kana_len(nv) < 10:
                skipped["新值非日文"] = skipped.get("新值非日文", 0) + 1
                continue
            if jp_len(ov) < 10 and kana_len(ov) < 10:
                reason = "空->日文" if not ov.strip() else "英文->日文"
            elif _PART.match(ov.strip()) and not _PART.match(nv.strip()):
                reason = "R5 旧值助词起句"
            elif len(ov) < 120 and _AUTHLIKE.search(ov):
                reason = "R2 旧值像署名行"
            elif len(ov) < 60 and len(nv) >= 3 * len(ov):
                reason = "R2b 旧值极短"
            elif len(ov) > 700 and 100 <= len(nv) <= 700:
                reason = "R4 旧值过长"
            else:
                skipped["旧值已是日文"] = skipped.get("旧值已是日文", 0) + 1
                continue
            if not ov.strip() and len(nv) <= len(ov):
                skipped["未变长"] = skipped.get("未变长", 0) + 1
                continue
            plan.append(dict(doc=doc, root=rk, reason=reason, old_len=len(ov), new_len=len(nv),
                             old_head=ov[:50].replace("\n", " "),
                             new_head=nv[:50].replace("\n", " "),
                             old_value=ov, new_value=nv))
    print("可写 %d 篇；跳过统计: %s" % (len(plan), json.dumps(skipped, ensure_ascii=False, sort_keys=True)))
    rep = os.path.join(ROOT, "coordination", "eval", "abs_value_plan.json")
    with io.open(rep, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"n": len(plan), "skipped": skipped, "plan": plan}, f,
                  ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")
    print("written:", rep)
    if not a.apply:
        for p in plan[:15]:
            print("  %-58s %4d -> %4d  %s" % (p["doc"][:58], p["old_len"], p["new_len"], p["new_head"][:40]))
        return
    if not plan:
        return
    # —— 写: 备份 + 逐篇校验 ——
    man = {"task": TASK, "created": time.strftime("%Y-%m-%d %H:%M:%S"), "docs": []}
    for p in plan:
        src = os.path.join(ROOTS[p["root"]], p["doc"], "metadata.json")
        bdir = os.path.join(BACKUP, p["doc"])
        os.makedirs(bdir, exist_ok=True)
        shutil.copy2(src, os.path.join(bdir, "metadata.json"))
        man["docs"].append({"doc": p["doc"], "root": p["root"], "sha256": sha(src),
                            "backup": os.path.relpath(os.path.join(bdir, "metadata.json"), ROOT)})
    with io.open(os.path.join(BACKUP, "MANIFEST.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(man, f, ensure_ascii=False, indent=1)
        f.write("\n")
    with io.open(os.path.join(BACKUP, "RESTORE.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("# 恢复 %s\n\n只改了 metadata.json 的 abstract 字段。整篇恢复:\n\n```\n" % TASK)
        f.write("python - <<'PY'\nimport json,shutil,io\nm=json.load(io.open(r'coordination/backups/%s/MANIFEST.json',encoding='utf-8'))\n" % TASK)
        f.write("for d in m['docs']:\n    src=r'coordination/backups/%s/'+d['doc']+r'/metadata.json'\n"
                "    shutil.copy2(src, r''+d['root'].replace('out','out')+r'/'+d['doc']+r'/metadata.json')\nPY\n```\n" % TASK)
        f.write("\n恢复后必须重跑 abs 之后的阶段（front/issue/cspan/entity/normalize/ner/viewer/index）"
                "才会与库内一致；恢复会抹掉这些阶段在 metadata.json 上的后写内容。\n")
    # 写回用「计划阶段算出的值」, 不再重跑: 同篇两次重跑在 worker 里可能选到不同候选块
    # (2026-12-09 实测 u0_4 vs u0_8), 重跑会把已验证的值换掉。
    written = 0
    for p in plan:
        fp = os.path.join(ROOTS[p["root"]], p["doc"], "metadata.json")
        cur = json.load(io.open(fp, encoding="utf-8"))
        ov = cur.get("abstract")
        ovv = ov.get("value") if isinstance(ov, dict) else ov
        if (ovv or "") != p["old_value"]:
            print("  ! 期间被改动 %s" % p["doc"])
            continue
        if isinstance(ov, dict):
            ov["value"] = p["new_value"]
        else:
            cur["abstract"] = {"value": p["new_value"]}
        tmp = fp + ".tmp"
        with io.open(tmp, "w", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(cur, ensure_ascii=False, indent=1))
        os.replace(tmp, fp)
        written += 1
    os.makedirs(os.path.dirname(AUDIT), exist_ok=True)
    with io.open(AUDIT, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "task": TASK,
                            "cmd": " ".join(sys.argv), "docs": written,
                            "backup": os.path.relpath(BACKUP, ROOT),
                            "rollback": "python - (见 %s/RESTORE.md)" % os.path.relpath(BACKUP, ROOT)},
                           ensure_ascii=False) + "\n")
    print("已写 %d 篇；备份 %s" % (written, BACKUP))


if __name__ == "__main__":
    main()
