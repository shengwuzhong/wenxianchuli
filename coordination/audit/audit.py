#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""JP-FIX 审计台账 (工单 §3)。

台账是 append-only 的 JSONL, 人读报告由台账重建, 两者不互为事实源:
    coordination/audit/YYYYMMDD-workbuddy.jsonl   一行一个事件, 只追加, 不覆盖
    coordination/audit/report-YYYYMMDD.md         由 jsonl 重建, 可随时丢弃

用法:
    # 记一条(必填 task/action/cmd)
    python coordination/audit/audit.py record \\
        --task T-20261130-JP-VOL --action "改规则" \\
        --cmd "python -m unittest test_issue_header_year" \\
        --files "metapy/issue.py" --counts "132 篇" \\
        --rollback "git revert <SHA>" --note "..."

    # 查
    python coordination/audit/audit.py query --task T-20261130-JP-VOL
    python coordination/audit/audit.py query --since 2026-11-30T17:30:00 --until 2026-11-30T20:30:00

    # 由台账重建当天报告
    python coordination/audit/audit.py report --date 2026-11-30

时间戳一律 Asia/Shanghai (+08:00)。record 成功会回显 ts 与台账路径。
"""
from __future__ import print_function

import argparse
import datetime
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
TZ = datetime.timezone(datetime.timedelta(hours=8))
OWNER = "workbuddy"


def now():
    return datetime.datetime.now(TZ).replace(microsecond=0)


def ledger_path(date=None, owner=OWNER):
    d = date or now().strftime("%Y%m%d")
    return os.path.join(HERE, "%s-%s.jsonl" % (d, owner))


def report_path(date=None):
    d = date or now().strftime("%Y%m%d")
    return os.path.join(HERE, "report-%s.md" % d)


def _rel(p):
    try:
        return os.path.relpath(p, ROOT).replace("\\", "/")
    except Exception:
        return p


def record(args):
    ts = now().isoformat()
    ev = {
        "ts": ts,
        "task": args.task or "",
        "action": args.action,
        "cmd": args.cmd or "",
        "files": [f.strip() for f in (args.files or "").split(",") if f.strip()],
        "counts": args.counts or "",
        "rollback": args.rollback or "",
        "note": args.note or "",
    }
    path = ledger_path()
    if not os.path.isdir(HERE):
        os.makedirs(HERE)
    with io.open(path, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(ev, ensure_ascii=False) + "\n")
    print(u"[audit] %s  %s  -> %s" % (ts, args.action, _rel(path)))
    return 0


def read_ledger(date=None):
    path = ledger_path(date)
    if not os.path.isfile(path):
        return []
    out = []
    with io.open(path, encoding="utf-8") as f:
        for i, ln in enumerate(f, 1):
            ln = ln.strip()
            if not ln:
                continue
            try:
                out.append(json.loads(ln))
            except ValueError:
                print(u"[warn] 第 %d 行不是合法 JSON, 已跳过" % i, file=sys.stderr)
    return out


def _parse_ts(x):
    for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S"):
        try:
            dt = datetime.datetime.strptime(x, fmt)
            return dt if dt.tzinfo else dt.replace(tzinfo=TZ)
        except ValueError:
            continue
    raise SystemExit(u"[audit] 时间格式不对, 例: 2026-11-30T17:30:00")


def query(args):
    rows = read_ledger(args.date)
    if args.task:
        rows = [r for r in rows if r.get("task") == args.task]
    if args.action:
        rows = [r for r in rows if args.action in (r.get("action") or "")]
    if args.since:
        t = _parse_ts(args.since)
        rows = [r for r in rows if _parse_ts(r["ts"]) >= t]
    if args.until:
        t = _parse_ts(args.until)
        rows = [r for r in rows if _parse_ts(r["ts"]) <= t]
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=1))
        return 0
    if not rows:
        print(u"[audit] 无匹配事件")
        return 0
    print(u"共 %d 条" % len(rows))
    for r in rows:
        print(u"  %s  %-24s %s" % (r["ts"][11:19], r.get("task") or "-", r.get("action")))
        if r.get("cmd"):
            print(u"      cmd : %s" % r["cmd"])
        if r.get("counts"):
            print(u"      cnt : %s" % r["counts"])
        if r.get("rollback"):
            print(u"      rb  : %s" % r["rollback"])
        if r.get("note"):
            print(u"      note: %s" % r["note"])
    return 0


def report(args):
    date = args.date or now().strftime("%Y%m%d")
    rows = read_ledger(date)
    lines = [u"# JP-FIX 审计报告 %s（workbuddy）" % date, ""]
    lines.append(u"- 台账：`coordination/audit/%s-%s.jsonl`" % (date, OWNER))
    lines.append(u"- 事件数：**%d**" % len(rows))
    lines.append(u"- 本文件由 `python coordination/audit/audit.py report --date %s` 重建，"
                 u"勿手改。" % date)
    lines.append("")
    # 按任务分组, 无任务事件归入 (general)
    groups = {}
    for r in rows:
        groups.setdefault(r.get("task") or u"(未指定任务)", []).append(r)
    for task in sorted(groups):
        lines.append(u"## %s" % task)
        lines.append("")
        lines.append(u"| 时间 | 动作 | 命令 | 影响 | 计数 | 回滚 | 备注 |")
        lines.append(u"|---|---|---|---|---|---|---|")
        for r in groups[task]:
            cells = [r["ts"], r.get("action") or "", r.get("cmd") or "",
                     ", ".join(r.get("files") or []), r.get("counts") or "",
                     r.get("rollback") or "", r.get("note") or ""]
            cells = [c.replace("|", "\\|").replace("\n", " ") for c in cells]
            lines.append(u"| " + " | ".join(cells) + " |")
        lines.append("")
    out = report_path(date)
    with io.open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    print(u"[audit] 报告已重建：%s（%d 事件）" % (_rel(out), len(rows)))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=u"JP-FIX 审计台账（append-only JSONL + 可重建报告）")
    sub = ap.add_subparsers(dest="mode")

    p = sub.add_parser("record", help=u"追加一条事件")
    p.add_argument("--task", default="")
    p.add_argument("--action", required=True, help=u"动作短语, 如 开工/改规则/重跑/写 out/git commit")
    p.add_argument("--cmd", default="", help=u"命令原文, 可直接复制执行")
    p.add_argument("--files", default="", help=u"逗号分隔")
    p.add_argument("--counts", default="", help=u"影响条数, 如 '132 篇 metadata.json'")
    p.add_argument("--rollback", default="", help=u"回滚命令")
    p.add_argument("--note", default="")
    p.set_defaults(func=record)

    q = sub.add_parser("query", help=u"查询台账")
    q.add_argument("--task")
    q.add_argument("--action")
    q.add_argument("--since")
    q.add_argument("--until")
    q.add_argument("--date", help=u"YYYYMMDD, 缺省今天")
    q.add_argument("--json", action="store_true")
    q.set_defaults(func=query)

    r = sub.add_parser("report", help=u"由台账重建 md 报告")
    r.add_argument("--date", help=u"YYYYMMDD, 缺省今天")
    r.set_defaults(func=report)

    args = ap.parse_args(argv)
    if not getattr(args, "func", None):
        ap.print_help()
        return 2
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
