# -*- coding: utf-8 -*-
"""T-20261202-JP-KW-RECALL 回刷: 把 issue.scan_keywords 的新结果补进 out/ 的 metadata 三件套。

本任务的改动只有两类:
  ① **字段落位**: 原文只有英文关键词时, keywords 不再留空(与 abs.py 的 source_lang_en 同一原则);
  ② **规则补漏**: 连字符头词(Key-words/＜Key-words＞)、行内标记、机构行夹层、英文空格连写、
     词条粘连正文 —— 五类形态的解析放宽。
因此回刷**只补空**, 不覆盖任何已有非空值(`--replace` 保留但本次不用)。

不做整篇重跑的理由沿用上一轮 KW-FIX: issue_doc 会连带重算 journal/year/volume/issue/pages,
normalize_doc 会连带 enrich_authors/resolve_citations/normalize_refs, 都可能打破已验收的项。
这里做**定点外科写入**, 只碰 keywords 相关键, 越界即回滚整篇:
  metadata.json           : keywords / keywords_en / keywords_lines / keywords_normalized
                            / keywords_source / keywords_auto / generated
  metadata_audit.json     : issue.keywords
  metadata_normalized.json: fields.keywords / generated

备份落**主工作区** coordination/backups/<任务ID>/<区>/<doc>/ 三文件字节副本 + MANIFEST(sha256)。

用法:
  python backfill_kw.py                     # 干跑(默认), 只统计
  python backfill_kw.py --apply             # 落盘
  python backfill_kw.py --apply --n 50      # 只落盘 50 篇
  python backfill_kw.py --restore           # 按 MANIFEST 盖回
"""
import argparse
import hashlib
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

TASK = "T-20261202-JP-KW-RECALL"
BK = os.path.join(MAIN, "coordination", "backups", TASK)
FILES = ("metadata.json", "metadata_audit.json", "metadata_normalized.json")
# 本任务不做 keywords_lines 的相关性修补(属上一轮 KW-FIX 的口径), 避免无关篇目被写
FIX_LINES = False
META_KEYS = {"keywords", "keywords_en", "keywords_lines", "keywords_normalized",
             "keywords_source", "keywords_auto", "generated"}


MANIFEST = []


def _sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 16), b""):
            h.update(b)
    return h.hexdigest()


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
        if FIX_LINES and kws and list(kws) == cur_ja and raw and raw[0] not in cur_lines \
                and not _is_golden:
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
    files = []
    for fn in FILES:
        sp = os.path.join(dd, fn)
        if os.path.isfile(sp):
            bp = os.path.join(bd, fn)
            if not os.path.isfile(bp):
                shutil.copy2(sp, bp)
            files.append({"name": fn, "sha256": _sha(bp)})
    MANIFEST.append({"zone": zone, "doc": doc, "path": "%s/%s" % (zone, doc),
                     "files": files})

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
    ap.add_argument("--restore", action="store_true", help="按 MANIFEST 把备份盖回 out/")
    ap.add_argument("--docs", default="",
                    help="逗号分隔的 doc 名单(规则再校正用, 自动允许替换)")
    ap.add_argument("--only-manifest", action="store_true",
                    help="只处理 MANIFEST 里本任务已写过的篇(用于规则再校正, 自动允许替换)")
    a = ap.parse_args()
    zones = (("A", os.path.join(WT, "out")),
             ("B", os.path.join(WT, "zones", "zone_b", "out")))
    if a.restore:
        man = json.load(io.open(os.path.join(BK, "MANIFEST.json"), encoding="utf-8"))
        zr = dict(zones)
        n = 0
        for x in man["files"]:
            for f in x["files"]:
                src = os.path.join(BK, x["zone"], x["doc"], f["name"])
                dst = os.path.join(zr[x["zone"]], x["doc"], f["name"])
                if os.path.isfile(src):
                    shutil.copy2(src, dst)
                    n += 1
        print("已恢复 %d 个文件 -> %s" % (n, WT))
        return 0
    only = None
    if a.docs:
        want = {x.strip() for x in a.docs.split(",") if x.strip()}
        a.replace = True
        only = None
    else:
        want = None
    if a.only_manifest:
        man = json.load(io.open(os.path.join(BK, "MANIFEST.json"), encoding="utf-8"))
        only = {(x["zone"], x["doc"]) for x in man["files"]}
        a.replace = True
    stats, rows = {}, []
    done = 0
    for zone, base in zones:
        if not os.path.isdir(base):
            continue
        for doc in sorted(os.listdir(base)):
            if not os.path.isfile(os.path.join(base, doc, "metadata.json")):
                continue
            if only is not None and (zone, doc) not in only:
                continue
            if want is not None and doc not in want:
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
    if a.apply and MANIFEST:
        mfp = os.path.join(BK, "MANIFEST.json")
        old = []
        if os.path.isfile(mfp):
            old = json.load(io.open(mfp, encoding="utf-8")).get("files") or []
        seen = {(x["zone"], x["doc"]) for x in MANIFEST}
        merged = [x for x in old if (x.get("zone"), x.get("doc")) not in seen] + MANIFEST
        with io.open(mfp, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"task": TASK, "count": len(merged), "files": merged}, f,
                      ensure_ascii=False, indent=1)
        print("MANIFEST: %d 篇 -> %s" % (len(merged), mfp))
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
