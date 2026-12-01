# -*- coding: utf-8 -*-
"""T-20261201-JP-AUDIT-FIX: 把 volume_source / volume_conflict 回填到全库 audit。

为什么不能直接重跑 issue_doc: 它会重算 journal/year/volume/issue/pages, 而
JP-VOL 的「把期当卷 0.29%」与 JP-AUDIT 的「181 篇 100%」都已过验收, 重算等于重开。

做法(只写 audit 两个键):
  1. 用 issue.collect_source() 收集**与生产完全相同**的来源行;
  2. issue.extract() 重算, 取新的 volume_source / volume_conflict;
  3. **只有重算出的卷号与 metadata 现值相等**才回填(不等 = 现值不能用这份证据解释, 跳过并计数);
  4. 写前备份 metadata_audit.json 到主工作区; 写后逐键比对, 只有
     issue.volume_source / issue.volume_conflict 变化才留, 否则回滚本篇。

用法: python backfill_vsource.py [--apply] [--n N]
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
MAIN = WT.split(os.sep + ".worktrees" + os.sep)[0]
sys.path.insert(0, WT)

from metapy import issue  # noqa: E402

TASK = "T-20261201-JP-AUDIT-FIX"
BK = os.path.join(MAIN, "coordination", "backups", TASK)


def _L(p):
    with io.open(p, encoding="utf-8-sig") as f:
        return json.load(f)


def _W(p, o):
    tmp = p + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as f:
        json.dump(o, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def _commit(ap, audit, zone, doc, fn):
    """备份 → 就地改 issue 段 → 落盘 → 逐键校验; 越界即整篇回滚, 返回 True/False。"""
    bd = os.path.join(BK, zone, doc)
    os.makedirs(bd, exist_ok=True)
    dst = os.path.join(bd, "metadata_audit.json")
    if not os.path.isfile(dst):
        shutil.copy2(ap, dst)
    before = _L(ap)
    fn()
    _W(ap, audit)
    after = _L(ap)

    def _d(a, b):
        return json.dumps(a, sort_keys=True, ensure_ascii=False) != \
            json.dumps(b, sort_keys=True, ensure_ascii=False)

    diff = {k for k in set(before) | set(after) if _d(before.get(k), after.get(k))}
    if diff - {"issue"}:
        _W(ap, before)
        return False
    b_seg, a_seg = before.get("issue") or {}, after.get("issue") or {}
    sub = {k for k in set(b_seg) | set(a_seg) if _d(b_seg.get(k), a_seg.get(k))}
    if sub - {"volume_source", "volume_conflict"}:
        _W(ap, before)
        return False
    return True


def run_doc(doc, base, apply_, zone):
    dd = os.path.join(base, doc)
    mp = os.path.join(dd, "metadata.json")
    ap = os.path.join(dd, "metadata_audit.json")
    if not os.path.isfile(ap):
        return "no_audit", None
    meta = _L(mp)
    stored = (meta.get("volume") or {}).get("value")
    audit = _L(ap)
    seg = audit.get("issue")
    if not isinstance(seg, dict):
        return "no_issue_audit", None
    if not os.path.isdir(os.path.join(dd, "unified")):
        return "no_unified", None
    # 2026-12-01: volume_conflict 改成「有冲突才落键」, 存量里挂着 null 的要清掉
    has_dead_null = ("volume_conflict" in seg and seg.get("volume_conflict") is None)
    # 注意: 这里**不能**因为「存量已有 volume_source」就快速跳过 —— 存量值本身就是
    # 用旧判据算的(2025_1 现挂 issue_fallback), 一律重算才能把误判纠回来。
    try:
        pages, _pd, source, _pv = issue.collect_source(dd, meta)
        res = issue.extract(source, len(pages), issue.excluded_heads(meta))
        a2 = res["_audit"]
    except Exception as e:                     # 单篇失败不拖整批
        return "ERROR:%s" % type(e).__name__, None
    if (res["volume"]["value"] or None) != (stored or None):
        # 现值不能用这份来源行解释(旧代码回填 / 别处给过)。**不改卷号** —— 改值等于
        # 重开 JP-VOL 的验收; 有卷号的记 unverified(证据不可追溯), 无卷号的只清死键。
        info = {"stored": stored, "recomputed": res["volume"]["value"]}
        if not apply_:
            info["would"] = ("unverified" if stored
                             else ("clear_dead_null" if has_dead_null else None))
            return "volume_mismatch", info
        if stored:
            def _mk(s=seg):
                s["volume_source"] = "unverified"
                s.pop("volume_conflict", None)
            return ("unverified" if _commit(ap, audit, zone, doc, _mk) else "ROLLBACK"), info
        if has_dead_null:
            return ("cleared" if _commit(ap, audit, zone, doc,
                                         lambda s=seg: s.pop("volume_conflict", None))
                    else "ROLLBACK"), info
        return "volume_mismatch", info
    src, cfl = a2.get("volume_source"), a2.get("volume_conflict")
    # 重算值与原值一致 = 无需重写(但仍统计出来, 便于核对「already」到底是多少篇)
    if (not has_dead_null and seg.get("volume_source") == src
            and (seg.get("volume_conflict") or None) == (cfl or None)):
        return "already", {"volume_source": src, "volume_conflict": cfl}
    if src == "none":
        # 覆盖口径(工单 §2.3 选项 A): 只对 **volume 非空** 的篇回填 volume_source。
        # volume 为空的篇不新增这个键(否则 1000+ 篇挂 "none" 噪声), 但存量里的死
        # null(`volume_conflict: null`)顺带清掉 —— 键在=有冲突的语义要全库一致。
        if not apply_:
            return "skip_none", {"volume_source": src, "dead_null": has_dead_null}
        if has_dead_null:
            return ("cleared" if _commit(ap, audit, zone, doc,
                                         lambda s=seg: s.pop("volume_conflict", None))
                    else "ROLLBACK"), {"volume_source": src}
        return "skip_none", {"volume_source": src}
    if not apply_:
        return "would_fill", {"volume_source": src, "volume_conflict": cfl}

    def _fill(s=seg):
        s["volume_source"] = src
        if cfl:
            s["volume_conflict"] = cfl
        else:
            s.pop("volume_conflict", None)    # 无冲突 = 不落键(顺带清掉存量的 null)
    if not _commit(ap, audit, zone, doc, _fill):
        return "ROLLBACK", {"volume_source": src, "volume_conflict": cfl}
    return "filled", {"volume_source": src, "volume_conflict": cfl}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--n", type=int, default=0)
    a = ap.parse_args()
    stats, rows, conflicts = {}, [], []
    src_dist, fallback_docs = {}, []
    seen = 0
    stop = False
    for zone, base in (("A", os.path.join(WT, "out")),
                       ("B", os.path.join(WT, "zones", "zone_b", "out"))):
        if stop or not os.path.isdir(base):
            continue
        for doc in sorted(os.listdir(base)):
            if not os.path.isfile(os.path.join(base, doc, "metadata.json")):
                continue
            if a.n and seen >= a.n:
                stop = True
                break
            seen += 1
            st, info = run_doc(doc, base, a.apply, zone)
            stats[st.split(":")[0]] = stats.get(st.split(":")[0], 0) + 1
            if isinstance(info, dict) and info.get("volume_source"):
                # 重算口径下的 volume_source 分布: 验收要看的是这个数(不是存量)
                k = info["volume_source"]
                src_dist[k] = src_dist.get(k, 0) + 1
                if k == "issue_fallback":
                    fallback_docs.append([zone, doc])
            if st in ("filled", "would_fill", "ROLLBACK", "volume_mismatch",
                      "unverified", "cleared") or st.startswith("ERROR"):
                rows.append({"zone": zone, "doc": doc, "st": st, "info": info})
                if info and info.get("volume_conflict"):
                    conflicts.append({"zone": zone, "doc": doc,
                                      "conflict": info["volume_conflict"],
                                      "volume_source": info.get("volume_source")})
                    print("  !冲突 %s %-44s %s" % (zone, doc[:44], info["volume_conflict"]))
    print("\n汇总: %s" % json.dumps(stats, ensure_ascii=False))
    print("重算 volume_source 分布: %s" % json.dumps(src_dist, ensure_ascii=False))
    print("仍判 issue_fallback 的篇数: %d %s" % (len(fallback_docs), fallback_docs[:10]))
    unv = [r for r in rows
           if r["st"] == "unverified" or (r["info"] or {}).get("would") == "unverified"]
    print("有卷号但复算不出同值(unverified)的篇数: %d" % len(unv))
    print("有 volume_conflict 的篇数: %d" % len(conflicts))
    print("备份根(主工作区): %s" % BK)
    with io.open(os.path.join(HERE, "vsource_runs.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "apply": a.apply,
                            "stats": stats, "src_dist": src_dist,
                            "fallback_docs": fallback_docs,
                            "conflicts": conflicts, "rows": rows},
                           ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
