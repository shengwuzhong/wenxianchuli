# -*- coding: utf-8 -*-
"""T-20261201-JP-KW-FIX 回刷: 把 issue.scan_keywords 的新结果写进 out/ 的 metadata 三件套。

为什么不能直接跑 `issue_doc` / `normalize_doc`:
  - `issue_doc` 会重算 journal/year/volume/issue/pages —— JP-VOL / JP-AUDIT 两项已 approve,
    任何重算都可能把已过的验收打破;
  - `normalize_doc` 会走 `apply_normalized`, 连带 `enrich_authors` / `resolve_citations` /
    `normalize_refs`, 属「批量重跑闸门」(见 .workbuddy/memory 2026-11-30)。
所以这里做**定点外科写入**, 只碰 keywords 相关键, 越界即回滚:
  metadata.json          : keywords / keywords_en / keywords_lines / keywords_normalized
                           / keywords_source / keywords_auto / generated
  metadata_audit.json    : issue.keywords
  metadata_normalized.json: fields.keywords / generated

备份落在**主工作区** coordination/backups/<任务ID>/<区>/<doc>/ 三文件字节副本
(评审 §5.2: 备份只存在于 worktree 时, 可回滚性依赖单台 worktree)。

用法:
  python backfill_kw.py                 # 干跑(默认), 只统计
  python backfill_kw.py --apply         # 落盘
  python backfill_kw.py --apply --n 50  # 只做 50 篇
"""
import argparse
import io
import json
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
# 主工作区 = worktree 路径里 .worktrees 之前的部分
MAIN = WT.split(os.sep + ".worktrees" + os.sep)[0]
sys.path.insert(0, WT)

from metapy import issue  # noqa: E402
from metapy.normalize_meta import _norm  # noqa: E402

TASK = "T-20261201-JP-KW-FIX"
BK = os.path.join(MAIN, "coordination", "backups", TASK)
FILES = ("metadata.json", "metadata_audit.json", "metadata_normalized.json")
META_KEYS = {"keywords", "keywords_en", "keywords_lines", "keywords_normalized",
             "keywords_source", "keywords_auto", "generated"}


def _L(p):
    with io.open(p, encoding="utf-8-sig") as f:
        return json.load(f)


def _W(p, o):
    tmp = p + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as f:
        json.dump(o, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def _load_pages(dd):
    udir = os.path.join(dd, "unified")
    if not os.path.isdir(udir):
        return None, None
    pages = sorted(int(f[5:-5]) for f in os.listdir(udir)
                   if f.startswith("page_") and f.endswith(".json"))
    if not pages:
        return None, None
    pdata = {}
    for p in pages:
        pdata[p] = _L(os.path.join(udir, "page_%d.json" % p))
    return pages, pdata


def _kw_items(kws):
    return [_norm(str(x), ()) for x in kws if x]


def backfill(doc, base, apply_, zone="A", replace=False):
    dd = os.path.join(base, doc)
    mp = os.path.join(dd, "metadata.json")
    meta = _L(mp)
    cur_ja = list(meta.get("keywords") or [])
    cur_en = list(meta.get("keywords_en") or [])
    if meta.get("keywords_source") == "auto":
        cur_ja = []                       # 存量产物: auto 词不算原文关键词

    pages, pdata = _load_pages(dd)
    if pages is None:
        return "no_unified", None
    kws, kws_en, raw, raw_en, loc, loc_en = issue.scan_keywords(pdata, pages)
    # 只做「补空」, 不覆盖已有非空值: 存量非空 keywords 来自更早版本或人工核对,
    # 覆盖它等于把未参与本次评审的内容替换掉, 收益不可控。--replace 才允许替换。
    if replace:
        add_ja = bool(kws) and list(kws) != cur_ja
        add_en = bool(kws_en) and list(kws_en) != cur_en
    else:
        add_ja = bool(kws) and not cur_ja
        add_en = bool(kws_en) and not cur_en
    if not add_ja and not add_en:
        # 2026-12-01: 第三种改动 —— 只补 keywords_lines。
        # viewer 的 _kw_raw(False) 从 keywords_lines 里挑「非 Key words 开头」的那一行
        # 去回找块; abs.py 只把 KW_LINE 命中的行写进 keywords_lines, 扩头词
        # (和文キーワード/索引用語/…) 命中的行不在里面, 于是 probe 与 issue 的 uid
        # 指向不同语种/不同块(00174/46_2_46_2_185 实证, 点击落到相邻块)。
        # 只在「本次扫描结果与已存关键词完全一致」时补, 保证补进去的行真产出这批词。
        cur_lines = meta.get("keywords_lines") or []
        _is_golden = os.path.isfile(os.path.join(WT, "golden", "main", doc + ".json"))
        if kws and list(kws) == cur_ja and raw and raw[0] not in cur_lines and not _is_golden:
            if not apply_:
                return "would_fix_lines", {"line": raw[0][:40]}
            bd = os.path.join(BK, zone, doc)
            os.makedirs(bd, exist_ok=True)
            for fn in FILES:
                sp = os.path.join(dd, fn)
                if os.path.isfile(sp) and not os.path.isfile(os.path.join(bd, fn)):
                    shutil.copy2(sp, os.path.join(bd, fn))
            meta["keywords_lines"] = (list(cur_lines) + [raw[0]])[:4]
            meta["generated"] = time.strftime("%Y-%m-%d %H:%M")
            _W(mp, meta)
            return "lines_fixed", {"line": raw[0][:40]}
        return "scan_empty" if not (kws or kws_en) else "unchanged", None
    new_ja = list(kws) if add_ja else cur_ja
    new_en = list(kws_en) if add_en else cur_en

    if not apply_:
        return "would_write", {"ja": len(new_ja) if add_ja else 0,
                               "en": len(new_en) if add_en else 0,
                               "page": (loc if add_ja else loc_en or {}).get("page")}

    # —— 备份(主工作区, 三文件字节副本) ——
    bd = os.path.join(BK, zone, doc)
    os.makedirs(bd, exist_ok=True)
    for fn in FILES:
        sp = os.path.join(dd, fn)
        if os.path.isfile(sp) and not os.path.isfile(os.path.join(bd, fn)):
            shutil.copy2(sp, os.path.join(bd, fn))

    before = {fn: (_L(os.path.join(dd, fn)) if os.path.isfile(os.path.join(dd, fn)) else None)
              for fn in FILES}

    # —— 1) metadata.json: 只写真的补了的那一侧, 不留空键噪声 ——
    if add_ja:
        meta["keywords"] = new_ja
        meta["keywords_normalized"] = [r["normalized"] for r in _kw_items(new_ja)]
    if add_en:
        meta["keywords_en"] = new_en
    if add_ja and not meta.get("keywords_lines"):
        lines = list(raw) + list(raw_en)
        if lines:
            meta["keywords_lines"] = lines[:4]
    # 原文关键词一旦有值, 推定词必须退场: ensure_keywords 见到 keywords_source=="auto"
    # 会把 keywords 整个 pop 掉(ja_keywords.ensure_keywords 第一条), 留着等于白写
    if new_ja:
        meta.pop("keywords_source", None)
        meta.pop("keywords_auto", None)
    meta["generated"] = time.strftime("%Y-%m-%d %H:%M")
    _W(mp, meta)

    # —— 2) metadata_audit.json: 只改本次真的补了的那一(几)侧 ——
    ap = os.path.join(dd, "metadata_audit.json")
    if os.path.isfile(ap):
        au = _L(ap)
        seg = au.get("issue")
        if isinstance(seg, dict):
            prev_kw = ((before[FILES[1]] or {}).get("issue") or {}).get("keywords") or {}
            kw = dict(prev_kw)
            if add_ja:
                kw.update({"items": new_ja, "raw_lines": raw, "source": loc})
            if add_en:
                kw.update({"items_en": new_en, "raw_lines_en": raw_en, "source_en": loc_en})
            seg["keywords"] = kw
            _W(ap, au)

    # —— 3) metadata_normalized.json: 只在日文侧变了时重建 ——
    np_ = os.path.join(dd, "metadata_normalized.json")
    if add_ja and os.path.isfile(np_):
        nm = _L(np_)
        (nm.setdefault("fields", {}))["keywords"] = _kw_items(new_ja)
        nm["generated"] = time.strftime("%Y-%m-%d %H:%M")
        _W(np_, nm)

    # —— 4) 越界自查: 只允许上面的键变化, 否则回滚本篇 ——
    bad = []
    for fn in FILES:
        sp = os.path.join(dd, fn)
        if not os.path.isfile(sp):
            continue
        after = _L(sp)
        if fn == "metadata.json":
            changed = {k for k in set(after) | set(before[fn] or {})
                       if json.dumps(after.get(k), sort_keys=True, ensure_ascii=False)
                       != json.dumps((before[fn] or {}).get(k), sort_keys=True,
                                     ensure_ascii=False)}
            bad += ["%s:%s" % (fn, k) for k in changed - META_KEYS]
        elif fn == "metadata_audit.json" and before[fn] is not None:
            changed = {k for k in set(after) | set(before[fn])
                       if json.dumps(after.get(k), sort_keys=True, ensure_ascii=False)
                       != json.dumps(before[fn].get(k), sort_keys=True, ensure_ascii=False)}
            bad += ["%s:%s" % (fn, k) for k in changed - {"issue"}]
        elif fn == "metadata_normalized.json" and before[fn] is not None:
            changed = {k for k in set(after) | set(before[fn])
                       if json.dumps(after.get(k), sort_keys=True, ensure_ascii=False)
                       != json.dumps(before[fn].get(k), sort_keys=True, ensure_ascii=False)}
            bad += ["%s:%s" % (fn, k) for k in changed - {"fields", "generated"}]
    if bad:
        for fn in FILES:
            if before[fn] is not None:
                _W(os.path.join(dd, fn), before[fn])
        return "ROLLBACK", bad
    return "written", {"ja": len(new_ja), "en": len(new_en),
                       "page": (loc or loc_en or {}).get("page")}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--replace", action="store_true",
                    help="允许覆盖已有非空值(默认只补空)")
    ap.add_argument("--n", type=int, default=0, help="最多落盘多少篇")
    a = ap.parse_args()
    zones = (("A", os.path.join(WT, "out")),
             ("B", os.path.join(WT, "zones", "zone_b", "out")))
    stats, rows = {}, []
    done = 0
    for zone, base in zones:
        if not os.path.isdir(base):
            continue
        for doc in sorted(os.listdir(base)):
            if not os.path.isfile(os.path.join(base, doc, "metadata.json")):
                continue
            if a.n and done >= a.n:
                break
            try:
                st, info = backfill(doc, base, a.apply, zone, a.replace)
            except Exception as e:                      # 单篇失败不拖整批
                st, info = "ERROR", "%s: %s" % (type(e).__name__, e)
            stats[st] = stats.get(st, 0) + 1
            if st in ("written", "would_write", "ROLLBACK", "ERROR"):
                rows.append({"zone": zone, "doc": doc, "st": st, "info": info})
                if st == "written":
                    done += 1
                print("  %-8s %s %-46s %s" % (st, zone, doc[:46], info))
    print("\n汇总: %s" % json.dumps(stats, ensure_ascii=False))
    print("备份根(主工作区): %s" % BK)
    out = os.path.join(HERE, "backfill_runs.jsonl")
    with io.open(out, "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                            "apply": a.apply, "stats": stats,
                            "rows": rows}, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
