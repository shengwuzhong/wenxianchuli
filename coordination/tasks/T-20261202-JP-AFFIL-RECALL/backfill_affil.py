# -*- coding: utf-8 -*-
"""T-20261202-JP-AFFIL-RECALL 定点回刷: 只写 affiliations 相关键(AGENTS §5.1)。

做法与 measure 相同: 在临时目录复制 metadata + unified/page_0.json, 跑一遍 front.front_doc,
只取 affiliations / authors[].affiliation / affiliations_normalized; 其余字段一律不动, 违例整篇放弃。

默认 dry-run; --apply 才写; --restore 按 MANIFEST 盖回。
备份: coordination/backups/T-20261202-JP-AFFIL-RECALL/<区>/<doc>/ (逐文件 sha256 进 MANIFEST)。

用法:
  python backfill_affil.py                # 干跑
  python backfill_affil.py --apply        # 落盘
  python backfill_affil.py --restore      # 盖回
"""
import argparse
import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
MAIN = WT.split(os.sep + ".worktrees" + os.sep)[0]
sys.path.insert(0, WT)
from metapy import front  # noqa: E402

TASK = "T-20261202-JP-AFFIL-RECALL"
BK = os.path.join(MAIN, "coordination", "backups", TASK)
FILES = ("metadata.json", "metadata_audit.json", "metadata_normalized.json")
ZONES = (("A", os.path.join(WT, "out")), ("B", os.path.join(WT, "zones", "zone_b", "out")))
MANIFEST = []


def _L(p):
    with io.open(p, encoding="utf-8-sig") as f:
        return json.load(f)


def _W(p, o):
    tmp = p + ".tmp"
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(o, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def _sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 16), b""):
            h.update(b)
    return h.hexdigest()


def run_front(doc, src):
    """隔离目录跑 front_doc → (affiliations, authors)。"""
    tmp = tempfile.mkdtemp(prefix="bf_aff_")
    try:
        dst = os.path.join(tmp, doc)
        os.makedirs(os.path.join(dst, "unified"))
        shutil.copy(os.path.join(src, "metadata.json"), dst)
        shutil.copy(os.path.join(src, "unified", "page_0.json"), os.path.join(dst, "unified"))
        buf = io.StringIO()
        old = sys.stdout
        sys.stdout = buf
        try:
            front.front_doc(doc, tmp)
        finally:
            sys.stdout = old
        m = _L(os.path.join(dst, "metadata.json"))
        return m.get("affiliations") or [], m.get("authors") or [], m
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def plan(zone, doc, apply_, owned=False):
    src = os.path.join(dict(ZONES)[zone], doc)
    mp = os.path.join(src, "metadata.json")
    old = _L(mp)
    old_aff = list(old.get("affiliations") or [])
    new_aff, new_auth, fresh = run_front(doc, src)
    # 作者名必须一致(否则说明本次 front 复算的作者区与存量不同, 不写作者侧)
    on = [a.get("name") for a in (old.get("authors") or [])]
    nn = [a.get("name") for a in (new_auth or [])]
    same_authors = (on == nn)
    # 题名不比对: front 只算首页候选, 存量 title 可能已被 normalize/title_fallback 精修过,
    # 拿复算值比对会把 2000+ 篇全判成越界(实测 2220 篇), 那不是本任务的口径。
    if new_aff == old_aff and (not same_authors or all(
            (a.get("affiliation") == b.get("affiliation"))
            for a, b in zip(new_auth, old.get("authors") or []))):
        return "unchanged", None
    if old_aff and not new_aff:
        return "would_empty", None       # 只加不减: 不许把已有机构清空
    # 只加不减: 存量里已有的机构必须全部保留在复算结果里, 否则说明复算丢了内容
    # (存量可能来自更早/更全的版本), 整篇跳过, 不进 MANIFEST。
    _miss = [x for x in old_aff if x not in new_aff]
    # 例外: 被删掉的存量值若是「作者行形态」(姓名 + 括号单位), 那是本任务要清掉的假机构
    # (00235 实证: 8 条 '吉野 博（東北大学） 村上 周三（建築研究所' 整行进了 affiliations),
    # 这种情况允许替换, 不算丢内容。
    import re as _re
    _authorish = _re.compile(u"^(?:○|〇)?\\s*[^\\s（(]{1,12}\\s+[^\\s（(]{1,12}\\s*[（(]")
    if _miss and not owned and not all(_authorish.match(x) for x in _miss):
        return "divergent", _miss[:2]
    info = {"n0": len(old_aff), "n1": len(new_aff),
            "added": [x for x in new_aff if x not in old_aff][:2],
            "authors": "same" if same_authors else "skip"}
    if not apply_:
        return "would_write", info
    # 备份三件套(只备份一次)
    bd = os.path.join(BK, zone, doc)
    os.makedirs(bd, exist_ok=True)
    files = []
    for fn in FILES:
        sp = os.path.join(src, fn)
        if os.path.isfile(sp):
            bp = os.path.join(bd, fn)
            if not os.path.isfile(bp):
                shutil.copy2(sp, bp)
            files.append({"name": fn, "sha256": _sha(bp)})
    MANIFEST.append({"zone": zone, "doc": doc, "files": files})
    # 写 metadata.json: 只动 affiliations / authors[].affiliation / generated
    meta = _L(mp)
    meta["affiliations"] = new_aff
    if same_authors:
        amap = {a.get("name"): a.get("affiliation") for a in (new_auth or [])}
        for a in (meta.get("authors") or []):
            if a.get("name") in amap:
                a["affiliation"] = amap[a["name"]]
    meta["generated"] = time.strftime("%Y-%m-%d %H:%M")
    _W(mp, meta)
    # metadata_normalized.json: affiliations 归一列
    np_ = os.path.join(src, "metadata_normalized.json")
    if os.path.isfile(np_):
        nm = _L(np_)
        (nm.setdefault("fields", {}))["affiliations"] = new_aff
        nm["generated"] = time.strftime("%Y-%m-%d %H:%M")
        _W(np_, nm)
    return "written", info


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--n", type=int, default=0)
    ap.add_argument("--restore", action="store_true")
    ap.add_argument("--docs", default="", help="逗号分隔 doc 名单(强制替换, 用于点名清理)")
    ap.add_argument("--prune-authorish", action="store_true",
                    help="只做一件事: 从存量 affiliations 里剔掉「姓名+括号单位」的作者行形态")
    a = ap.parse_args()
    if a.restore:
        man = _L(os.path.join(BK, "MANIFEST.json"))
        zr = dict(ZONES)
        n = 0
        for x in man["files"]:
            for f in x["files"]:
                s = os.path.join(BK, x["zone"], x["doc"], f["name"])
                d = os.path.join(zr[x["zone"]], x["doc"], f["name"])
                if os.path.isfile(s):
                    shutil.copy2(s, d)
                    n += 1
        print("已恢复 %d 个文件" % n)
        return 0
    owned = set()
    _mfp = os.path.join(BK, "MANIFEST.json")
    if os.path.isfile(_mfp):
        owned = {(x["zone"], x["doc"]) for x in _L(_mfp).get("files") or []}
    want = {x.strip() for x in a.docs.split(",") if x.strip()} or None
    if a.prune_authorish:
        import re as _re
        pat = _re.compile(u"^(?:○|〇)?\\s*[^\\s（(]{1,12}\\s+[^\\s（(]{1,12}\\s*[（(]")
        n_doc = n_drop = 0
        for zone, base in ZONES:
            if not os.path.isdir(base):
                continue
            for doc in sorted(os.listdir(base)):
                mp = os.path.join(base, doc, "metadata.json")
                if not os.path.isfile(mp):
                    continue
                meta = _L(mp)
                old = list(meta.get("affiliations") or [])
                keep = [x for x in old if not pat.match(x)]
                if keep == old:
                    continue
                n_doc += 1
                n_drop += len(old) - len(keep)
                if not a.apply:
                    print("  %-11s %s %-46s %d -> %d" % ("would_prune", zone, doc[:46], len(old), len(keep)))
                    continue
                bd = os.path.join(BK, zone, doc)
                os.makedirs(bd, exist_ok=True)
                files = []
                for fn in FILES:
                    sp = os.path.join(base, doc, fn)
                    if os.path.isfile(sp):
                        bp = os.path.join(bd, fn)
                        if not os.path.isfile(bp):
                            shutil.copy2(sp, bp)
                        files.append({"name": fn, "sha256": _sha(bp)})
                MANIFEST.append({"zone": zone, "doc": doc, "files": files})
                meta["affiliations"] = keep
                meta["generated"] = time.strftime("%Y-%m-%d %H:%M")
                _W(mp, meta)
                np_ = os.path.join(base, doc, "metadata_normalized.json")
                if os.path.isfile(np_):
                    nm = _L(np_)
                    (nm.setdefault("fields", {}))["affiliations"] = keep
                    nm["generated"] = time.strftime("%Y-%m-%d %H:%M")
                    _W(np_, nm)
                print("  %-11s %s %-46s %d -> %d" % ("pruned", zone, doc[:46], len(old), len(keep)))
        print("作者行形态清理: %d 篇, 共剔 %d 条" % (n_doc, n_drop))
        if a.apply and MANIFEST:
            mfp = os.path.join(BK, "MANIFEST.json")
            oldm = _L(mfp) if os.path.isfile(mfp) else {"files": []}
            seen = {(x["zone"], x["doc"]) for x in MANIFEST}
            merged = [x for x in (oldm.get("files") or []) if (x.get("zone"), x.get("doc")) not in seen] + MANIFEST
            with io.open(mfp, "w", encoding="utf-8", newline="\n") as f:
                json.dump({"task": TASK, "count": len(merged), "files": merged}, f,
                          ensure_ascii=False, indent=1)
            print("MANIFEST: %d 篇" % len(merged))
        return 0
    stats, done = {}, 0
    for zone, base in ZONES:
        if not os.path.isdir(base):
            continue
        for doc in sorted(os.listdir(base)):
            if not os.path.isfile(os.path.join(base, doc, "metadata.json")):
                continue
            if want is not None and doc not in want:
                continue
            if a.n and done >= a.n:
                break
            try:
                st, info = plan(zone, doc, a.apply, owned=((zone, doc) in owned) or want is not None)
            except Exception as e:
                st, info = "ERROR", "%s: %s" % (type(e).__name__, e)
            stats[st] = stats.get(st, 0) + 1
            if st in ("written", "would_write", "ROLLBACK", "ERROR", "would_empty", "divergent"):
                done += 1 if st in ("written", "would_write") else 0
                print("  %-11s %s %-46s %s" % (st, zone, doc[:46], info))
    if a.apply and MANIFEST:
        mfp = os.path.join(BK, "MANIFEST.json")
        old = []
        if os.path.isfile(mfp):
            old = _L(mfp).get("files") or []
        seen = {(x["zone"], x["doc"]) for x in MANIFEST}
        merged = [x for x in old if (x.get("zone"), x.get("doc")) not in seen] + MANIFEST
        with io.open(mfp, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"task": TASK, "count": len(merged), "files": merged}, f,
                      ensure_ascii=False, indent=1)
        print("MANIFEST: %d 篇 -> %s" % (len(merged), mfp))
    print("汇总: %s" % json.dumps(stats, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
