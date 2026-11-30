# -*- coding: utf-8 -*-
"""按清单重跑 issue + normalize 两个阶段, 用于把抽取规则的改动落到已有产物。

为什么不能只跑 normalize: 刊名/卷/期/页由 issue 阶段产出, normalize 只做规范化
与空值兜底(repair_metadata), 不会重抽。反过来只跑 issue 也不行 —— 兜底逻辑在
normalize 里。

安全措施:
  * 逐篇备份 metadata*.json 三个文件;
  * 记录 before/after 全部顶层字段差异, 输出 csv 供审阅;
  * **副作用守卫**(对齐 tools/jstage_backfill.py): `_merge_journal_only` 本应把非刊名
    字段全部换回备份值, 这里再逐字段复核一遍 —— 出现 ALLOW 之外的字段变化, 或
    quality_flags / quality.flags / sidecar 三处结论不一致, 整篇从备份回滚并记
    `side_effect`(2026-11-30 P1-10: P0-5 那类问题本该被工具自己抓出来);
  * 单篇异常隔离, 不中断整批。

用法:
  python tools/jname_rerun.py --root <语料根> --docs-file docs.txt --apply
"""
from __future__ import print_function

import argparse
import csv
import io
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import metapy.issue as issue                                  # noqa: E402
from metapy.normalize_meta import normalize_doc                # noqa: E402

BACKUP_FILES = ("metadata.json", "metadata_normalized.json", "metadata_audit.json")
ZONES = (("A", "out"), ("B", os.path.join("zones", "zone_b", "out")))

# 本任务只该改刊名。issue 阶段重跑会连带改 title/volume/issue/pages/year/keywords ——
# 那是存量产物与当前代码的漂移, 属 RERUN-META 的判定范围(实测 70 篇里 7 篇 title、
# 5 篇卷期页会被顺手改)。这些一律从备份回滚, 只留刊名与质检结论。
ALLOW = {"journal", "journal_en", "quality", "quality_flags", "generated"}
# quality_flags 也要拆: 只让 journal 类的标记取新值, 其余(作者/题名/参考文献)
# 保持改动前的判断 —— normalize 重算会把旧代码打的 authors_from_raw 等抹掉(42 篇)。
JFLAGS = {"journal_missing", "journal_from_code", "journal_suspect",
          "journal_from_filename", "journal_from_en"}


def _load(fp):
    with io.open(fp, encoding="utf-8-sig") as fh:
        return json.load(fh)


def _diff(before, after):
    keys = set(before) | set(after)
    return sorted(k for k in keys
                  if json.dumps(before.get(k), sort_keys=True, ensure_ascii=False)
                  != json.dumps(after.get(k), sort_keys=True, ensure_ascii=False))


def _val(f):
    if isinstance(f, dict):
        return f.get("value")
    return f


def _dump(fp, obj):
    tmp = fp + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, fp)


def _merge_journal_only(doc_dir, bk):
    """把非刊名字段全部换回备份值, 只留 journal/journal_en/quality/quality_flags。

    sidecar 只换 journal 两个字段, 其余取回备份形态; audit 整份恢复(它的 issue 段
    与本次改动无关, 保持与改动前一致最安全)。
    """
    mp = os.path.join(doc_dir, "metadata.json")
    after = _load(mp)
    before = _load(os.path.join(bk, "metadata.json"))
    for k in set(before) | set(after):
        if k in ALLOW:
            continue
        if k in before:
            after[k] = before[k]
        else:
            after.pop(k, None)
    # flags: 非 journal 类一律取回备份值
    fb = set(before.get("quality_flags") or [])
    fa = set(after.get("quality_flags") or [])
    flags = sorted((fb - JFLAGS) | (fa & JFLAGS))
    after["quality_flags"] = flags
    # 2026-11-30(c) P0-5: 顶层 quality_flags 与 quality.flags 必须是同一份结论。
    # 旧实现只重算了顶层, 留下「顶层有 authors_from_raw、quality.flags 没有」的自相矛盾
    # (全库 52 篇实测), 下游按哪个键读就会得到不同结论。
    q = dict(after.get("quality") or {})
    q["flags"] = flags
    after["quality"] = q
    _dump(mp, after)

    sn = "metadata_normalized.json"
    sp, sb = os.path.join(doc_dir, sn), os.path.join(bk, sn)
    if os.path.isfile(sp) and os.path.isfile(sb):
        new_side, old_side = _load(sp), _load(sb)
        nf = new_side.get("fields") or {}
        of = old_side.get("fields") or {}
        for k in set(of) | set(nf):
            if k in ("journal", "journal_en"):
                continue
            if k in of:
                nf[k] = of[k]
            else:
                nf.pop(k, None)
        new_side["fields"] = nf
        new_side["quality_flags"] = flags      # 三份文件同一份 flag
        _dump(sp, new_side)

    ab = os.path.join(bk, "metadata_audit.json")
    if os.path.isfile(ab):
        ap = os.path.join(doc_dir, "metadata_audit.json")
        shutil.copy2(ab, ap)                   # 先整份恢复, 只改 quality.flags
        try:
            audit = _load(ap)
            audit.setdefault("quality", {})["flags"] = flags
            _dump(ap, audit)
        except ValueError:
            pass
    return flags


def _flag_mismatch(doc_dir, meta):
    """三处质检结论是否一致(quality_flags / quality.flags / sidecar); 返回不一致的键名。"""
    flags = meta.get("quality_flags")
    bad = []
    if flags != (meta.get("quality") or {}).get("flags"):
        bad.append("quality.flags")
    sp = os.path.join(doc_dir, "metadata_normalized.json")
    if os.path.isfile(sp):
        try:
            side = _load(sp)
        except ValueError:
            side = None
        if side is not None and "quality_flags" in side \
                and side.get("quality_flags") != flags:
            bad.append("sidecar.quality_flags")
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--docs-file", required=True)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--no-guard", action="store_true",
                    help="关闭副作用回滚(不建议)")
    ap.add_argument("--backup", default=os.path.join(
        ROOT, "coordination", "backups", "T-JNAME-RERUN"))
    ap.add_argument("--csv", default=None)
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    with io.open(args.docs_file, encoding="utf-8") as fh:
        names = [ln.strip() for ln in fh if ln.strip()]
    if args.limit:
        names = names[:args.limit]

    # 定位每篇所属区
    jobs = []
    for name in names:
        for zid, rel in ZONES:
            if os.path.isfile(os.path.join(args.root, rel, name, "metadata.json")):
                jobs.append((zid, rel, name))
                break
    print("待回刷 %d 篇(清单 %d)" % (len(jobs), len(names)), flush=True)
    if not args.apply:
        print("(预览模式, 加 --apply 执行)")
        return

    rows = []
    for i, (zid, rel, name) in enumerate(jobs, 1):
        doc_dir = os.path.join(args.root, rel, name)
        out_root = os.path.join(args.root, rel)
        mp = os.path.join(doc_dir, "metadata.json")
        bk = os.path.join(args.backup, zid, name)
        os.makedirs(bk, exist_ok=True)
        for fn in BACKUP_FILES:
            src = os.path.join(doc_dir, fn)
            if os.path.isfile(src):
                shutil.copy2(src, os.path.join(bk, fn))
        before = _load(mp)
        try:
            issue.issue_doc(name, out_root)
            normalize_doc(name, out_root)
        except Exception as e:                       # 单篇失败不拖垮整批
            for fn in BACKUP_FILES:                  # 半途失败则整篇回滚
                s = os.path.join(bk, fn)
                if os.path.isfile(s):
                    shutil.copy2(s, os.path.join(doc_dir, fn))
            rows.append({"zone": zid, "doc": name, "status": "error",
                         "changed": "", "journal_old": _val(before.get("journal")) or "",
                         "journal_new": "",
                         "detail": "%s: %s" % (type(e).__name__, e)})
            continue
        _merge_journal_only(doc_dir, bk)
        after = _load(mp)
        changed = _diff(before, after)
        extra = [k for k in changed if k not in ALLOW]
        bad_flags = _flag_mismatch(doc_dir, after)
        if (extra or bad_flags) and not args.no_guard:
            for fn in BACKUP_FILES:                  # 副作用: 整篇回滚
                s = os.path.join(bk, fn)
                if os.path.isfile(s):
                    shutil.copy2(s, os.path.join(doc_dir, fn))
            rows.append({"zone": zid, "doc": name, "status": "side_effect",
                         "changed": ",".join(changed),
                         "journal_old": _val(before.get("journal")) or "",
                         "journal_new": "",
                         "detail": ",".join(extra + bad_flags)})
            continue
        rows.append({"zone": zid, "doc": name, "status": "ok" if changed else "nochange",
                     "changed": ",".join(changed),
                     "journal_old": _val(before.get("journal")) or "",
                     "journal_new": _val(after.get("journal")) or "",
                     "detail": ""})
        if i % 20 == 0:
            print("  %d/%d" % (i, len(jobs)), flush=True)

    if args.csv:
        with io.open(args.csv, "w", encoding="utf-8-sig", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=["zone", "doc", "status", "changed",
                                               "journal_old", "journal_new", "detail"])
            w.writeheader()
            for r in rows:
                w.writerow(r)

    import collections
    print("完成: %s" % dict(collections.Counter(r["status"] for r in rows)))
    if args.csv:
        print("明细 -> %s" % args.csv)


if __name__ == "__main__":
    main()
