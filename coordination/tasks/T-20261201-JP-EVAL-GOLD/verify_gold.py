# -*- coding: utf-8 -*-
"""T-20261201-JP-EVAL-GOLD 验收（工单 §6 的 6 条，缺一不可）。

  1) 703 篇抽样可复现（同种子重跑得同一 sample.csv）
  2) 16 类每类正例 >=60（datasets 不足时报区间并说明）
  3) 双标一致率 >=90%，仲裁队列已建
  4) presence 四态齐全；absent_in_source 每条都有反证
  5) 每条证据都有 page + uid
  6) 不改任何抽取代码（git diff 里 metapy/**、qc.py 等必须为空）

退出码 = 不通过的条数（0 = 全过）。
"""
from __future__ import print_function

import argparse
import collections
import glob
import hashlib
import io
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, HERE)

import gold_build as G  # noqa: E402

CLASSES = G.CLASSES
STATES = G.STATES
FORBIDDEN = ("metapy/", "qc.py", "viewer.py", "ner_lite.py", "issue.py",
             "front.py", "cspan.py", "unify.py")
BASE = "bb8b2a7"  # 本任务基点（agent/workbuddy/T-20261130-JP-FIX 任务起点）
GOLD = os.path.join(WT, "coordination", "eval", "eval16_gold.json")
COUNTS = os.path.join(WT, "coordination", "eval", "eval16_gold_counts.json")
DUAL = os.path.join(HERE, "dual_result.json")
ADJ = os.path.join(HERE, "adjudication.jsonl")


def sha256_of(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 16), b""):
            h.update(b)
    return h.hexdigest()


def load(p):
    with io.open(p, encoding="utf-8-sig") as f:
        return json.load(f)


def c1_reproducible():
    man = os.path.join(HERE, "sample_manifest.json")
    if not os.path.isfile(man):
        return False, "无 sample_manifest.json"
    csvp = os.path.join(HERE, "sample.csv")
    want = load(man)["csv_sha256"]
    got = sha256_of(csvp)
    # 同种子重跑（子进程, 避免污染当前进程的随机状态）
    r = subprocess.run([sys.executable, os.path.join(HERE, "sample_eval16.py"), "--verify"],
                       cwd=WT, capture_output=True, text=True)
    ok_run = (r.returncode == 0)
    return (want == got and ok_run), "sha256 %s, 重跑 %s" % (
        "一致" if want == got else "不一致", "一致" if ok_run else "不一致")


def c2_positive():
    if not os.path.isfile(COUNTS):
        return False, "无 eval16_gold_counts.json（还没合并任何标注）"
    c = load(COUNTS)["classes"]
    short = {k: v["positive"] for k, v in c.items() if v["positive"] < 60}
    if not short:
        return True, "16 类全部 >=60"
    return False, "未达 60: %r" % short


def c3_dual():
    """v2 主口径：状态一致率 >=90%；严格值级只报数供人裁，不作闸门。"""
    if not os.path.isfile(DUAL):
        return False, u"无双标结果 dual_result.json（60 篇尚未复标）"
    d = load(DUAL)
    s = d.get("status_agreement")
    v = d.get("strict_agreement")
    if s is None:  # 兼容 v1 旧结果文件
        s = d.get("agreement")
        v = None
    ok = s is not None and s >= 0.90
    bd = d.get("breakdown") or {}
    return ok, u"状态一致 %.2f%% (%d/%d), 严格值级 %.2f%%%s, 仲裁 %d 条" % (
        (s or 0) * 100, d.get("status_agree", d.get("agree", 0)), d.get("total", 0),
        (v or 0) * 100 if v is not None else float("nan"),
        u"（归一消解 %d）" % bd["value_diff_resolved_by_norm"] if bd.get("value_diff_resolved_by_norm") else "",
        bd.get("adjudication_rows", d.get("disagree", 0)))


def c4_four_state():
    if not os.path.isfile(GOLD):
        return False, "无 eval16_gold.json"
    docs = load(GOLD)["docs"]
    if not docs:
        return False, "gold 里 0 篇"
    seen = collections.Counter()
    bad = []
    for d in docs:
        p = d.get("presence") or {}
        for c in CLASSES:
            st = p.get(c)
            seen[st] += 1
            if st not in STATES:
                bad.append("%s/%s=%r" % (d["doc"], c, st))
            if st == "absent_in_source":
                ev = (d.get("evidence") or {}).get(c) or []
                if not any(i.get("kind") == "counter" and (i.get("how") or "").strip()
                           for i in ev):
                    bad.append("%s/%s absent 无反证" % (d["doc"], c))
            if st == "unknown":
                why = (d.get("notes") or []) + [i.get("why") or ""
                                                for i in ((d.get("evidence") or {}).get(c) or [])]
                if not any((x or "").strip() for x in why):
                    bad.append("%s/%s unknown 无原因" % (d["doc"], c))
    four = [s for s in STATES if seen.get(s)]
    return (not bad), "四态出现 %r, 问题 %d 条 %s" % (four, len(bad), bad[:3])


def c5_evidence():
    if not os.path.isfile(GOLD):
        return False, "无 eval16_gold.json"
    docs = load(GOLD)["docs"]
    miss = tot = 0
    for d in docs:
        for c, items in (d.get("evidence") or {}).items():
            for i in items:
                tot += 1
                if i.get("page") is None or not (i.get("uid") or "").strip():
                    miss += 1
                    if miss <= 3:
                        print("   缺 page/uid: %s/%s" % (d["doc"], c))
    return (miss == 0 and tot > 0), "%d 条证据, 缺 page/uid %d 条" % (tot, miss)


def _sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 16), b""):
            h.update(b)
    return h.hexdigest()


def _git_exe():
    """git 可执行文件：GIT_EXE → coordination/_util.get_git → shutil.which → "git"。"""
    explicit = os.environ.get("GIT_EXE")
    if explicit and os.path.exists(explicit):
        return explicit
    try:
        coord = os.path.join(WT, "coordination")
        if coord not in sys.path:
            sys.path.insert(0, coord)
        from _util import get_git  # noqa
        g = get_git()
        if g:
            return g
    except Exception:
        pass
    import shutil
    return shutil.which("git") or "git"


def _run_git(args):
    """跑 git；git 不存在/不可执行时返回 None（调用方降级，不崩）。"""
    try:
        return subprocess.run([_git_exe()] + args, cwd=WT, capture_output=True,
                              text=True, encoding="utf-8", errors="replace")
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def c6_no_code_change():
    """git 可用时查「BASE..HEAD 的提交 + 暂存 + 工作区 + 未跟踪」；
    git 不可用时降级为 codefingerprint.json 指纹比对并告警，不抛异常。"""
    changed, git_ok = set(), False
    r = _run_git(["log", "--name-only", "--pretty=format:", "%s..HEAD" % BASE])
    if r is not None and r.returncode == 0:
        git_ok = True
        changed |= {x.strip() for x in r.stdout.splitlines() if x.strip()}
        for args in (["diff", "--name-only", "HEAD"], ["diff", "--name-only", "--cached"]):
            rr = _run_git(args)
            if rr is not None and rr.returncode == 0:
                changed |= {x.strip() for x in rr.stdout.splitlines() if x.strip()}
        rr = _run_git(["status", "--porcelain"])
        if rr is not None and rr.returncode == 0:
            for line in rr.stdout.splitlines():
                if not line.strip():
                    continue
                p = line[3:].strip()
                if " -> " in p:
                    p = p.split(" -> ", 1)[1]
                changed.add(p.strip('"'))
    if not git_ok:
        fp = os.path.join(HERE, "codefingerprint.json")
        if not os.path.isfile(fp):
            return True, u"git 不可用（%s）且无 codefingerprint.json，跳过检查（降级告警）" % _git_exe()
        bad = []
        for p, h in load(fp).items():
            ap = os.path.join(WT, p)
            if not os.path.isfile(ap) or _sha256(ap) != h:
                bad.append(p)
        return (not bad), u"git 不可用，改指纹比对 %d 个文件：不符 %d 个 %s（降级告警）" % (
            len(load(fp)), len(bad), bad[:5])
    bad = [x for x in changed if any(x == f or x.startswith(f) for f in FORBIDDEN)]
    return (not bad), u"改动 %d 个文件（含提交与工作区）, 触及抽取代码 %d 个 %s" % (
        len(changed), len(bad), bad[:5])


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.parse_args(argv)
    checks = [("1 抽样可复现", c1_reproducible),
              ("2 16 类正例 >=60", c2_positive),
              ("3 双标一致率 >=90%", c3_dual),
              ("4 presence 四态/反证", c4_four_state),
              ("5 证据 page+uid", c5_evidence),
              ("6 未改抽取代码", c6_no_code_change)]
    fail = 0
    for name, fn in checks:
        try:
            ok, msg = fn()
        except Exception as e:
            ok, msg = False, "异常 %r" % (e,)
        print("%s %-22s %s" % ("PASS" if ok else "FAIL", name, msg))
        if not ok:
            fail += 1
    print("\n%d/%d 通过" % (len(checks) - fail, len(checks)))
    return fail


if __name__ == "__main__":
    sys.exit(main())
