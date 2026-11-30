# -*- coding: utf-8 -*-
"""审计日志: 追加 JSONL + 重建人读版 md + 查询。

用途: 无人值守窗口内每一步"重要/敏感"操作留痕(写 out/、批量重写、改抽取规则、
git 操作、移动/删除、外部抓取)。每条记录 = 一行 JSON, 至少含:
  ts(Asia/Shanghai) / task / action / cmd / files / counts / rollback / note / actor

用法:
  # 追加一条(由脚本或人工调用)
  python coordination/audit/audit.py log --task T-20261130-JP-VOL --action "改抽取规则" \
      --cmd "edit metapy/issue.py" --files "metapy/issue.py" --counts "1 文件" \
      --rollback "git checkout 6fa5fe1 -- metapy/issue.py" --note "首页 N巻 优先"

  # 重建人读版(默认读当天 jsonl)
  python coordination/audit/audit.py report [--date 20261130]

  # 查询: 按任务 ID / 时间范围 / 关键字
  python coordination/audit/audit.py query --task T-20261130-JP-VOL
  python coordination/audit/audit.py query --since 2026-11-30T17:30:00 --until 2026-11-30T20:30:00
  python coordination/audit/audit.py query --grep rollback

设计约束: 只用标准库; 追加写不覆盖(append + flush + fsync); 无时间戳之外的随机性。
"""
import argparse
import datetime
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
TZ = datetime.timezone(datetime.timedelta(hours=8))   # Asia/Shanghai


def _today():
    return datetime.datetime.now(TZ).strftime("%Y%m%d")


def _jsonl(date):
    return os.path.join(HERE, "%s-workbuddy.jsonl" % date)


def _md(date):
    return os.path.join(HERE, "report-%s.md" % date)


def _now():
    return datetime.datetime.now(TZ).isoformat(timespec="seconds")


def append(rec):
    rec = dict(rec)
    rec.setdefault("ts", _now())
    rec.setdefault("actor", "deepseek(integrator)")
    path = _jsonl(_today())
    line = json.dumps(rec, ensure_ascii=False, sort_keys=True)
    with io.open(path, "a", encoding="utf-8", newline="\n") as f:
        f.write(line + u"\n")
        f.flush()
        os.fsync(f.fileno())
    return path


def load(date=None):
    path = _jsonl(date or _today())
    if not os.path.isfile(path):
        return []
    out = []
    with io.open(path, encoding="utf-8") as f:
        for ln in f:
            ln = ln.strip()
            if not ln:
                continue
            try:
                out.append(json.loads(ln))
            except ValueError:
                out.append({"ts": "?", "action": "UNPARSEABLE", "raw": ln})
    return out


def build_report(date=None):
    date = date or _today()
    recs = load(date)
    lines = [u"# 审计报告 %s（Asia/Shanghai）" % date, u"",
             u"- 执行方：deepseek(integrator)，人类授权代 WorkBuddy 执行",
             u"- 记录条数：**%d**" % len(recs),
             u"- 台账：`coordination/audit/%s-workbuddy.jsonl`" % date, u"",
             u"| 时间 | 任务 | 动作 | 命令 | 影响 | 回滚 |",
             u"|---|---|---|---|---|---|"]
    for r in recs:
        cells = [r.get("ts", ""), r.get("task", ""), r.get("action", ""),
                 (r.get("cmd") or "").replace("|", "\\|")[:160],
                 (r.get("counts") or "").replace("|", "\\|")[:80],
                 (r.get("rollback") or "").replace("|", "\\|")[:160]]
        lines.append(u"| " + u" | ".join(cells) + u" |")
    lines += [u"", u"## 查询示例", u"", u"```bash",
              u"python coordination/audit/audit.py query --task T-20261130-JP-VOL",
              u"python coordination/audit/audit.py query --since 2026-11-30T17:30:00",
              u"python coordination/audit/audit.py query --grep rollback",
              u"```"]
    with io.open(_md(date), "w", encoding="utf-8", newline="\n") as f:
        f.write(u"\n".join(lines) + u"\n")
    return _md(date)


def cmd_log(a):
    path = append({
        "task": a.task, "action": a.action, "cmd": a.cmd,
        "files": a.files, "counts": a.counts,
        "rollback": a.rollback, "note": a.note,
    })
    print("logged -> %s" % path)


def cmd_report(a):
    print("report -> %s" % build_report(a.date))


def cmd_query(a):
    recs = load(a.date)
    hit = []
    for r in recs:
        if a.task and r.get("task") != a.task:
            continue
        if a.since and (r.get("ts") or "") < a.since:
            continue
        if a.until and (r.get("ts") or "") > a.until:
            continue
        if a.grep and a.grep not in json.dumps(r, ensure_ascii=False):
            continue
        hit.append(r)
    for r in hit:
        print("[%s] %-22s %-18s %s" % (r.get("ts"), r.get("task", "-"),
                                       r.get("action", "-")[:18], (r.get("cmd") or "")[:90]))
    print("-- %d 条" % len(hit))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    lg = sub.add_parser("log")
    lg.add_argument("--task", required=True)
    lg.add_argument("--action", required=True)
    lg.add_argument("--cmd", default="")
    lg.add_argument("--files", default="")
    lg.add_argument("--counts", default="")
    lg.add_argument("--rollback", default="")
    lg.add_argument("--note", default="")
    lg.set_defaults(func=cmd_log)

    rp = sub.add_parser("report")
    rp.add_argument("--date", default=None)
    rp.set_defaults(func=cmd_report)

    q = sub.add_parser("query")
    q.add_argument("--date", default=None)
    q.add_argument("--task", default=None)
    q.add_argument("--since", default=None)
    q.add_argument("--until", default=None)
    q.add_argument("--grep", default=None)
    q.set_defaults(func=cmd_query)

    a = ap.parse_args()
    return a.func(a) or 0


if __name__ == "__main__":
    sys.exit(main())
