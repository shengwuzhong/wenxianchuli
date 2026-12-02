# -*- coding: utf-8 -*-
"""按 J-STAGE 刊代码回刷 journal 空值(只动刊名, 其它字段一律不动)。

策略
----
1. 只选 `journal` 为空的篇, 且目录名第二段能查到官方登记名;
2. 跑 `metapy.normalize_meta.normalize_doc`(与 normalize 阶段同一条代码路径,
   会同时重写 metadata.json / metadata_normalized.json / metadata_audit.json 的 quality 段);
3. **外科式校验**: 跑完逐字段比对前后 metadata, 若除 journal/journal_en/quality* 之外
   还有字段变化, 视为副作用, 用备份整篇回滚并记入 `side_effect`。保证这批回刷的
   可解释范围只有刊名。

用法
----
    python tools/jstage_backfill.py --root <语料根>            # 预览
    python tools/jstage_backfill.py --root <语料根> --apply    # 执行
"""
import argparse
import csv
import hashlib
import io
import json
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from metapy.doc_quality import (jstage_journal, jstage_code,  # noqa: E402
                                is_proceedings_name)
from metapy.normalize_meta import normalize_doc               # noqa: E402

ALLOW = {"journal", "journal_en", "quality", "quality_flags"}
BACKUP_FILES = ("metadata.json", "metadata_normalized.json", "metadata_audit.json")


def _val(x):
    return x.get("value") if isinstance(x, dict) else x


def _load(fp):
    with io.open(fp, encoding="utf-8-sig") as fh:
        return json.load(fh)


def _diff(before, after):
    keys = set(before) | set(after)
    return sorted(k for k in keys
                  if json.dumps(before.get(k), sort_keys=True, ensure_ascii=False)
                  != json.dumps(after.get(k), sort_keys=True, ensure_ascii=False))


def _write(fp, obj):
    tmp = fp + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, fp)


def scan(root, zones, only=None):
    jobs = []
    for zid, rel in zones:
        d = os.path.join(root, rel)
        if not os.path.isdir(d):
            continue
        for name in sorted(os.listdir(d)):
            mp = os.path.join(d, name, "metadata.json")
            if not os.path.isfile(mp):
                continue
            try:
                meta = _load(mp)
            except ValueError:
                continue
            if only is not None:
                if name not in only:
                    continue
            elif _val(meta.get("journal")):
                continue
            rec = jstage_journal(name)
            if not rec or not (rec.get("ja") or rec.get("en")):
                continue
            # 2026-12-02[T-20261202-JP-JOURNAL-FP] 路线 A: 会议录/予稿集名不是刊名,
            # 这个工具只填空值, 填进去也是会议录名, 直接跳过(不然补完又被闸门清掉)。
            if is_proceedings_name(rec.get("ja") or rec.get("en")):
                continue
            jobs.append((zid, d, name, rec))
    return jobs


def _merge_journal(before, after, side_before, side_after):
    """只把「刊名」相关字段从 normalize 结果搬回来, 其余一律保留 before 的原值。

    为什么不全盘接受 normalize: 存量 out/ 与当前代码有漂移(实测 40 篇抽样里 13 篇
    title 会被顺手改掉)。那是另一个任务(RERUN-META)的判定范围, 不能混进本次。
    这里用整条流水线算出 journal 字段的规范形态(含 sidecar 的 raw/normalized/map),
    再把除刊名外的差异全部回滚, 保证本批产物只有刊名变了。
    """
    merged = dict(before)
    merged["journal"] = after.get("journal")
    if not _val(before.get("journal_en")) and _val(after.get("journal_en")):
        merged["journal_en"] = after.get("journal_en")
    flags = set(before.get("quality_flags") or [])
    flags.discard("journal_missing")
    flags.discard("journal_suspect")
    flags.add("journal_from_code")
    if is_proceedings_name(_val(merged.get("journal"))) or is_proceedings_name(_val(merged.get("journal_en"))):
        # 双保险: 官方登记名仍是会议录名 → 留空, 交给 doc_quality 闸门口径
        merged["journal"] = {"value": None, "confidence": {"level": "low",
                                                           "source": "proceedings_gate"}}
        flags.discard("journal_from_code")
        flags.add("journal_proceedings")
        flags.add("journal_missing")
    merged["quality_flags"] = sorted(flags)
    q = dict(before.get("quality") or {})
    q["flags"] = sorted(flags)
    merged["quality"] = q
    side = None
    if side_before is not None and side_after is not None:
        side = dict(side_before)
        fields = dict(side_before.get("fields") or {})
        if (side_after.get("fields") or {}).get("journal"):
            fields["journal"] = side_after["fields"]["journal"]
        side["fields"] = fields
        side["quality_flags"] = sorted(flags)
    return merged, side


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True, help="语料根(含 out/ 与 zones/zone_b/out)")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--docs-file", help="只处理清单内的篇(每行一个目录名), 用于回刷\n"
                                       "某个改动影响到的批次(不受 journal 是否为空限制)")
    ap.add_argument("--backup", default=os.path.join(
        ROOT, "coordination", "backups", "T-20261130-JSTAGE-FILL"))
    ap.add_argument("--csv", default=os.path.join(
        ROOT, "coordination", "tasks", "T-20261130-JSTAGE-FILL", "fill_detail.csv"))
    ap.add_argument("--no-guard", action="store_true",
                    help="关闭副作用回滚(不建议)")
    args = ap.parse_args()

    zones = (("A", "out"), ("B", os.path.join("zones", "zone_b", "out")))
    only = None
    if args.docs_file:
        with io.open(args.docs_file, encoding="utf-8") as fh:
            only = set(ln.strip() for ln in fh if ln.strip())
    jobs = scan(args.root, zones, only)
    if args.limit:
        jobs = jobs[:args.limit]
    print("待回刷 %d 篇(journal 为空且代码命中官方名)" % len(jobs))
    if not jobs:
        return 0
    if not args.apply:
        for zid, d, name, rec in jobs[:10]:
            print("  %s %-46s -> %s" % (zid, name[:46], (rec.get("ja") or rec.get("en"))[:28]))
        print("  … 共 %d 篇(加 --apply 执行)" % len(jobs))
        return 0

    rows, n_ok, n_side = [], 0, 0
    for i, (zid, dd, name, rec) in enumerate(jobs, 1):
        mp = os.path.join(dd, name, "metadata.json")
        sp = os.path.join(dd, name, "metadata_normalized.json")
        ap_ = os.path.join(dd, name, "metadata_audit.json")
        bk = os.path.join(args.backup, zid, name)
        os.makedirs(bk, exist_ok=True)
        for fn in BACKUP_FILES:
            src = os.path.join(dd, name, fn)
            if os.path.isfile(src):
                shutil.copy2(src, os.path.join(bk, fn))
        before = _load(mp)
        side_before = _load(sp) if os.path.isfile(sp) else None
        try:
            normalize_doc(name, dd)
            after = _load(mp)
            side_after = _load(sp) if os.path.isfile(sp) else None
        except Exception as e:                      # 单篇失败不拖垮整批
            for fn in BACKUP_FILES:
                s = os.path.join(bk, fn)
                if os.path.isfile(s):
                    shutil.copy2(s, os.path.join(dd, name, fn))
            rows.append({"zone": zid, "doc": name, "code": jstage_code(name),
                         "status": "error", "detail": "%s: %s" % (type(e).__name__, e),
                         "journal": "", "new_journal": ""})
            continue

        merged, side = _merge_journal(before, after, side_before, side_after)
        new_j = _val(merged.get("journal")) or ""
        if not new_j:
            for fn in BACKUP_FILES:
                s = os.path.join(bk, fn)
                if os.path.isfile(s):
                    shutil.copy2(s, os.path.join(dd, name, fn))
            rows.append({"zone": zid, "doc": name, "code": jstage_code(name),
                         "status": "not_filled", "detail": "",
                         "journal": "", "new_journal": ""})
            continue

        _write(mp, merged)
        if side is not None:
            _write(sp, side)
        if os.path.isfile(ap_):
            try:
                audit = _load(ap_)
                audit.setdefault("quality", {})["flags"] = merged["quality_flags"]
                _write(ap_, audit)
            except ValueError:
                pass

        # 校验: 与备份逐字段比对, 变化必须全在允许集合里
        extra = [k for k in _diff(before, _load(mp)) if k not in ALLOW]
        if extra and not args.no_guard:
            for fn in BACKUP_FILES:
                s = os.path.join(bk, fn)
                if os.path.isfile(s):
                    shutil.copy2(s, os.path.join(dd, name, fn))
            n_side += 1
            rows.append({"zone": zid, "doc": name, "code": jstage_code(name),
                         "status": "side_effect", "detail": ",".join(extra),
                         "journal": "", "new_journal": ""})
        else:
            n_ok += 1
            rows.append({"zone": zid, "doc": name, "code": jstage_code(name),
                         "status": "filled", "detail": ",".join(ALLOW & set(_diff(before, merged))),
                         "journal": _val(before.get("journal")) or "",
                         "new_journal": new_j})
        if i % 50 == 0:
            print("  %d/%d  已填 %d  副作用回滚 %d" % (i, len(jobs), n_ok, n_side),
                  flush=True)

    os.makedirs(os.path.dirname(args.csv), exist_ok=True)
    with io.open(args.csv, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["zone", "doc", "code", "status",
                                           "journal", "new_journal", "detail"])
        w.writeheader()
        w.writerows(rows)
    sha = hashlib.sha256(open(args.csv, "rb").read()).hexdigest()
    print("完成: 填充 %d, 副作用回滚 %d, 其余 %d -> %s (sha256 %s)"
          % (n_ok, n_side, len(rows) - n_ok - n_side, args.csv, sha[:16]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
