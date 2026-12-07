# -*- coding: utf-8 -*-
"""P1 官方回填 dry-run: 作者/机构「仅填空」影响预估。

只读 out/ 与 zones/zone_b/out, 只写本任务目录下的报告; **绝不写 out/ 任何文件**。
正式回填(写盘)不在本脚本职责内, 需另行走 §5.1 定点回刷流程。

口径(P1):
  - candidates = 有 metadata.json 且 (authors 为空 或 affiliations 为空) 且目录名可拼 J-STAGE URL
  - 抓文章页 citation_* meta; 先验题名(fold 后相等/互相包含), 不匹配即放弃(记 title_mismatch)
  - 只报告"会填入什么", 不判断既有值对错(P2 才做替换)
  - citation_author 与 citation_author_institution 必须等长, 否则机构整篇放弃(不猜对应)

用法:
  python coordination/tasks/T-20261204-JP-OFFICIAL-FILL/dryrun_p1.py --limit 80
  python coordination/tasks/T-20261204-JP-OFFICIAL-FILL/dryrun_p1.py          # 全量(慢)
"""
import argparse
import io
import json
import os
import re
import subprocess
import sys
import time
import unicodedata

# 本机 python 的 TLS 栈过沙箱代理会 UNEXPECTED_EOF, 而 curl.exe 走同一代理正常
# (2026-12-04 实测: python urllib SSL EOF 10.1s, curl http=200 1.0s)。
# 统一用 curl 抓取; 控制台参数走项目统一 helper, 避免 spawn 黑框。
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))))))
from crossproc import no_window_kwargs  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))
ZONES = [("A", os.path.join(ROOT, "out")), ("B", os.path.join(ROOT, "zones", "zone_b", "out"))]
HERE = os.path.dirname(os.path.abspath(__file__))
OUT_JSON = os.path.join(HERE, "p1_dryrun.json")
OUT_MD = os.path.join(HERE, "p1_dryrun.md")

URL = "https://www.jstage.jst.go.jp/article/%s/%s/%s/%s/_article/-char/ja"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) workbuddy-official-fill/1.0"
PID = re.compile(r"^(\d+)_([A-Za-z][A-Za-z0-9.\-]{2,})_([^_]+)_([^_]+)_(.+)$")
META = re.compile(r'<meta[^>]+name="(citation_[a-z_]+)"[^>]+content="([^"]*)"', re.I)


def fold(s):
    """NFKC + 只保留字母数字(含汉字/假名), 用于题名比对。

    不能用"去空白+列举标点"的白名单: 「（数値解析による…）」与「: 数値解析による…」
    只差括号冒号, 「40cm×40cm」与「40cmx40cm」只差乘号 —— 白名单漏一个就判成两篇
    (05374_jsmeenv / 02815_jaweam 实证)。isalnum() 在 CJK 上为真, 覆盖足够。
    """
    s = unicodedata.normalize("NFKC", str(s or "")).lower()
    return "".join(ch for ch in s if ch.isalnum())


def _val(m, k):
    v = m.get(k)
    return (v.get("value") if isinstance(v, dict) else v) or ""


def load_candidates():
    out = []
    for zone, d in ZONES:
        if not os.path.isdir(d):
            continue
        for name in sorted(os.listdir(d)):
            mp = os.path.join(d, name, "metadata.json")
            if not os.path.isfile(mp):
                continue
            pm = PID.match(name)
            if not pm:
                continue
            try:
                with io.open(mp, encoding="utf-8") as f:
                    m = json.load(f)
            except Exception:
                continue
            need_a = not (m.get("authors") or [])
            need_f = not (m.get("affiliations") or [])
            if not (need_a or need_f):
                continue
            out.append({
                "doc": name, "zone": zone, "dir": os.path.join(d, name),
                "code": pm.group(2), "vol": pm.group(3),
                "issue": pm.group(4), "artid": pm.group(5),
                "need_authors": need_a, "need_affil": need_f,
                "title": _val(m, "title"), "title_en": _val(m, "title_en"),
            })
    return out


def fetch(url, tries=3):
    last = None
    for i in range(tries):
        try:
            cp = subprocess.run(
                ["curl.exe", "-sS", "-L", "--max-time", "25", "-A", UA, url],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                **no_window_kwargs())
            if cp.returncode == 0 and cp.stdout:
                return cp.stdout.decode("utf-8", "ignore"), None
            last = "curl rc=%s %s" % (cp.returncode,
                                      cp.stderr.decode("utf-8", "ignore")[:80])
        except Exception as e:                                    # noqa: BLE001
            last = "%s: %s" % (type(e).__name__, e)
        if i + 1 < tries:
            time.sleep(2.0 * (i + 1))
    return None, last


def metas(html):
    got = {}
    for k, v in META.findall(html):
        got.setdefault(k, []).append(v)
    return got


def first_page_text(dd):
    """unified/page_0.json 的主读文本, 用于「官方题名是否出现在原文首页」这条归属证据。"""
    fp = os.path.join(dd, "unified", "page_0.json")
    if not os.path.isfile(fp):
        return ""
    try:
        with io.open(fp, encoding="utf-8") as f:
            j = json.load(f)
    except Exception:
        return ""
    return "\n".join((u.get("main_text") or "") for u in (j.get("unified") or []))


_PREFIX = re.compile(r"^\s*(?:[A-Z]{1,3}\d+[-‐]\d+|\d{1,4}[-‐]\d{1,4}|\d{1,3}[.)])\s+")


def title_matches(c, mt, p0text=""):
    """页面是否落到本文。两条独立通路, 任一成立即认(OR):
    ① metadata 的 title/title_en 与官方 citation_title fold 后相等或互相包含;
    ② 官方题名(剥掉编号前缀)在原文首页文本里出现 —— 本地题名本身抽错(摘要当题名/
       带 「123,456」垃圾)时 ① 必失效, 而原文页眉一定印着题名, ② 仍可证归属。
    两条都不成立才放弃(宁可少填, 不可填错篇)。
    """
    off = fold((mt.get("citation_title") or [""])[0])
    if not off:
        return False
    for t in (c["title"], c["title_en"]):
        a = fold(t)
        if a and (a == off or a in off or off in a):
            return True
    body = fold(p0text)
    if not body:
        return False
    core = fold(_PREFIX.sub("", (mt.get("citation_title") or [""])[0]))
    if len(core) < 6:
        return False
    return core in body


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0, help="0=全量; 建议先 80")
    ap.add_argument("--sleep", type=float, default=0.5, help="每篇间隔秒")
    ap.add_argument("--seed", type=int, default=20261204)
    ap.add_argument("--zone", default="", choices=["", "A", "B"])
    args = ap.parse_args()

    cands = load_candidates()
    if args.zone:
        cands = [c for c in cands if c["zone"] == args.zone]
    if args.limit and args.limit < len(cands):
        import random
        random.Random(args.seed).shuffle(cands)
        cands = cands[:args.limit]

    t0 = time.time()
    rows = []
    stat = {"cand": len(cands), "http_ok": 0, "http_fail": 0, "title_mismatch": 0,
            "fill_author_docs": 0, "fill_author_people": 0,
            "fill_affil_docs": 0, "fill_affil_units": 0,
            "affil_skip_len_mismatch": 0}
    for i, c in enumerate(cands, 1):
        url = URL % (c["code"], c["vol"], c["issue"], c["artid"])
        html, err = fetch(url)
        rec = {"doc": c["doc"], "zone": c["zone"], "url": url,
               "need_authors": c["need_authors"], "need_affil": c["need_affil"]}
        if html is None:
            stat["http_fail"] += 1
            rec.update({"status": "http_fail", "error": err})
            rows.append(rec)
            print(u"[%d/%d] FAIL %s %s" % (i, len(cands), c["doc"][:36], err))
            time.sleep(args.sleep)
            continue
        stat["http_ok"] += 1
        mt = metas(html)
        rec["official"] = {
            "journal": (mt.get("citation_journal_title") or [""])[0],
            "title": (mt.get("citation_title") or [""])[0],
            "volume": (mt.get("citation_volume") or [""])[0],
            "issue": (mt.get("citation_issue") or [""])[0],
            "firstpage": (mt.get("citation_firstpage") or [""])[0],
            "lastpage": (mt.get("citation_lastpage") or [""])[0],
            "doi": (mt.get("citation_doi") or [""])[0],
            "date": (mt.get("citation_publication_date") or [""])[0],
        }
        if not title_matches(c, mt, first_page_text(c["dir"])):
            stat["title_mismatch"] += 1
            rec["status"] = "title_mismatch"
            rec["official_title"] = rec["official"]["title"]
            rec["local_title"] = c["title"]
            rows.append(rec)
            print(u"[%d/%d] MISMATCH %s" % (i, len(cands), c["doc"][:36]))
            time.sleep(args.sleep)
            continue

        authors = [x.strip() for x in (mt.get("citation_author") or []) if x.strip()]
        insts = [x.strip() for x in (mt.get("citation_author_institution") or []) if x.strip()]
        rec["status"] = "ok"
        actions = []
        if c["need_authors"] and authors:
            stat["fill_author_docs"] += 1
            stat["fill_author_people"] += len(authors)
            rec["fill_authors"] = authors
            actions.append("author+%d" % len(authors))
        if c["need_affil"]:
            if not insts:
                rec["affil_note"] = "official_empty"
            elif authors and len(insts) != len(authors):
                stat["affil_skip_len_mismatch"] += 1
                rec["affil_note"] = "len_mismatch(%d authors vs %d inst)" % (len(authors), len(insts))
            else:
                uniq = []
                for x in insts:
                    if x not in uniq:
                        uniq.append(x)
                stat["fill_affil_docs"] += 1
                stat["fill_affil_units"] += len(uniq)
                rec["fill_affiliations"] = uniq
                actions.append("affil+%d" % len(uniq))
        rec["actions"] = actions
        rows.append(rec)
        print(u"[%d/%d] %s %s %s" % (i, len(cands), c["doc"][:36],
                                     " ".join(actions) or "-", rec.get("affil_note", "")))
        time.sleep(args.sleep)

    dt = time.time() - t0
    stat["elapsed_s"] = round(dt, 1)
    stat["per_doc_s"] = round(dt / max(len(cands), 1), 2)
    with io.open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump({"stat": stat, "args": vars(args), "rows": rows}, f, ensure_ascii=False, indent=1)

    md = [u"# P1 官方回填 dry-run", u"",
          u"- 候选 %d 篇, 实跑 %d 篇, 耗时 %.1fs (%.2fs/篇)" % (stat["cand"], len(cands), dt, stat["per_doc_s"]),
          u"- HTTP 成功 %d / 失败 %d / 题名不匹配 %d" % (stat["http_ok"], stat["http_fail"], stat["title_mismatch"]),
          u"- 可填作者: %d 篇 / %d 人" % (stat["fill_author_docs"], stat["fill_author_people"]),
          u"- 可填机构: %d 篇 / %d 个单位 (长度不匹配跳过 %d 篇)" % (
              stat["fill_affil_docs"], stat["fill_affil_units"], stat["affil_skip_len_mismatch"]),
          u"- 报告: p1_dryrun.json", u""]
    with io.open(OUT_MD, "w", encoding="utf-8") as f:
        f.write(u"\n".join(md))
    print(u"\n=== 汇总 ===")
    for k, v in stat.items():
        print(u"  %-22s %s" % (k, v))
    print(u"报告: %s" % OUT_JSON)


if __name__ == "__main__":
    sys.exit(main())
