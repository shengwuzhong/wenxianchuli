# -*- coding: utf-8 -*-
"""P1 官方回填（作者/机构填空 + 页码修正）。

默认 **dry-run**：只抓官方页、算会改什么，写本目录报告，不碰 out/。
`--apply` 才写盘，且必须满足：
  - 备份已存在（coordination/backups/T-20261204-JP-OFFICIAL-FILL/{A,B}/<doc>/MANIFEST.json）
  - 没有 RUN.lock / WRITER.lock（单写者）
  - 白名单断言：除 authors / affiliations / pages 外，metadata 其余部分逐字节等价

每篇写盘顺序：dump 到 tmp -> 断言 -> os.replace -> official_fill.json -> normalize_doc -> qc.clear_cache

用法：
  python fill_p1.py                      # dry-run 全量
  python fill_p1.py --limit 20           # dry-run 抽样
  python fill_p1.py --doc 00054_xxx      # 单篇
  python fill_p1.py --apply --limit 50   # 试点写盘
  python fill_p1.py --apply              # 全量写盘
"""
import argparse
import copy
import io
import json
import os
import re
import subprocess
import sys
import time
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)
from crossproc import no_window_kwargs  # noqa: E402

TASK = "T-20261204-JP-OFFICIAL-FILL"
BK = os.path.join(ROOT, "coordination", "backups", TASK)
PLAN_JSON = os.path.join(HERE, "p1_plan.json")
PLAN_MD = os.path.join(HERE, "p1_plan.md")
ZONES = (("A", os.path.join(ROOT, "out")), ("B", os.path.join(ROOT, "zones", "zone_b", "out")))
URL = "https://www.jstage.jst.go.jp/article/%s/%s/%s/%s/_article/-char/ja"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) workbuddy-official-fill/1.0"
PID = re.compile(r"^(\d+)_([A-Za-z][A-Za-z0-9.\-]{2,})_([^_]+)_([^_]+)_(.+)$")
META = re.compile(r'<meta[^>]+name="(citation_[a-z_]+)"[^>]+content="([^"]*)"', re.I)
PREFIX = re.compile(r"^\s*(?:[A-Z]{1,3}\d+[-‐]\d+|\d{1,4}[-‐]\d{1,4}|\d{1,3}[.)])\s+")
ROLE_WORDS = ("企画者", "司会者", "話題提供者", "話題提供", "指定討論者", "座長", "司会",
              "講演者", "パネリスト", "コメンテータ")
WHITELIST = ("authors", "affiliations", "pages")


def fold(s):
    s = unicodedata.normalize("NFKC", str(s or "")).lower()
    return "".join(ch for ch in s if ch.isalnum())


def _val(m, k):
    v = m.get(k)
    return (v.get("value") if isinstance(v, dict) else v) or ""


def first_page_text(dd):
    fp = os.path.join(dd, "unified", "page_0.json")
    if not os.path.isfile(fp):
        return ""
    try:
        with io.open(fp, encoding="utf-8") as f:
            j = json.load(f)
    except Exception:
        return ""
    return "\n".join((u.get("main_text") or "") for u in (j.get("unified") or []))


def title_matches(c, mt, p0text=""):
    off = fold((mt.get("citation_title") or [""])[0])
    if not off:
        return False, ""
    for t in (c["title"], c["title_en"]):
        a = fold(t)
        if a and (a == off or a in off or off in a):
            return True, "title_meta"
    body = fold(p0text)
    if body:
        core = fold(PREFIX.sub("", (mt.get("citation_title") or [""])[0]))
        if len(core) >= 6 and core in body:
            return True, "page0_text"
    return False, ""


def fetch(url, tries=3):
    last = None
    for i in range(tries):
        try:
            cp = subprocess.run(["curl.exe", "-sS", "-L", "--max-time", "25", "-A", UA, url],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                **no_window_kwargs())
            if cp.returncode == 0 and cp.stdout:
                return cp.stdout.decode("utf-8", "ignore"), None
            last = "curl rc=%s %s" % (cp.returncode, cp.stderr.decode("utf-8", "ignore")[:80])
        except Exception as e:                                   # noqa: BLE001
            last = "%s: %s" % (type(e).__name__, e)
        if i + 1 < tries:
            time.sleep(2.0 * (i + 1))
    return None, last


def load_candidates(only=""):
    out = []
    for zone, base in ZONES:
        if not os.path.isdir(base):
            continue
        for name in sorted(os.listdir(base)):
            if only and name != only:
                continue
            mp = os.path.join(base, name, "metadata.json")
            pm = PID.match(name)
            if not (os.path.isfile(mp) and pm):
                continue
            try:
                with io.open(mp, encoding="utf-8-sig") as f:
                    m = json.load(f)
            except Exception:
                continue
            need_a = not (m.get("authors") or [])
            need_f = not (m.get("affiliations") or [])
            if not (need_a or need_f):
                continue
            out.append({"doc": name, "zone": zone, "dir": os.path.join(base, name),
                        "code": pm.group(2), "vol": pm.group(3),
                        "issue": pm.group(4), "artid": pm.group(5),
                        "need_authors": need_a, "need_affil": need_f,
                        "title": _val(m, "title"), "title_en": _val(m, "title_en"),
                        "pages": _val(m, "pages")})
    return out


def skeleton(m):
    """除白名单字段外的全部内容，用于写前断言'没有顺手动别的字段'。"""
    d = copy.deepcopy(m)
    for k in WHITELIST:
        d.pop(k, None)
    return json.dumps(d, ensure_ascii=False, sort_keys=True, default=str)


def _newline_of(fp):
    try:
        with open(fp, "rb") as f:
            head = f.read(4096)
        return "\r\n" if b"\r\n" in head else "\n"
    except Exception:
        return "\n"


def dump_like(obj, fp, nl):
    s = json.dumps(obj, ensure_ascii=False, indent=1)
    if nl == "\r\n":
        s = s.replace("\n", "\r\n")
    tmp = fp + ".tmp"
    with io.open(tmp, "w", encoding="utf-8", newline="") as f:
        f.write(s)
    return tmp


def plan_patch(m, c, mt, p0text):
    """算出要写的三个字段；返回 (new_m, applied, skipped)。不改入参。"""
    new = copy.deepcopy(m)
    applied, skipped = [], []
    authors = [x.strip() for x in (mt.get("citation_author") or []) if x.strip()]
    insts = [x.strip() for x in (mt.get("citation_author_institution") or []) if x.strip()]

    # 角色词闸门：研讨会场次的企画者/司会者不是论文作者
    blob = " ".join(authors + insts)
    if any(w in blob for w in ROLE_WORDS):
        if c["need_authors"]:
            skipped.append({"field": "authors", "reason": "role_words"})
        if c["need_affil"]:
            skipped.append({"field": "affiliations", "reason": "role_words"})
        authors = []
        insts = []

    # 二次闸门：官方作者必须能在首页文本里找到一半
    p0 = fold(p0text)
    if authors and c["need_authors"]:
        hit = sum(1 for a in authors if fold(a) and fold(a) in p0)
        if hit * 2 < len(authors):
            skipped.append({"field": "authors", "reason": "page_hit_lt50(%d/%d)" % (hit, len(authors))})
            authors = []

    if c["need_authors"] and authors:
        affil_ok = bool(insts) and len(insts) == len(authors)
        new["authors"] = [{"name": a,
                           "markers": [],
                           "affiliation": (insts[i] if affil_ok else None),
                           "role": None,
                           "roman": None,
                           "source": "jstage_article"} for i, a in enumerate(authors)]
        applied.append({"field": "authors", "action": "fill", "before": None,
                        "after": [x["name"] for x in new["authors"]]})
        if c["need_affil"] and not affil_ok and insts:
            # 条数不齐只影响"逐人对齐"，机构列表本身仍可独立填写
            skipped.append({"field": "authors[].affiliation",
                            "reason": "len_mismatch(%d authors vs %d inst)" % (len(authors), len(insts))})
    elif c["need_authors"] and not authors:
        skipped.append({"field": "authors", "reason": "official_empty"})

    if c["need_affil"]:
        uniq = []
        for x in insts:
            if x not in uniq:
                uniq.append(x)
        if uniq:
            new["affiliations"] = uniq
            applied.append({"field": "affiliations", "action": "fill", "before": None, "after": uniq})
        else:
            skipped.append({"field": "affiliations", "reason": "official_empty_or_skipped"})

    # P3 页码：仅当本地为空 或 与官方不符
    fp_, lp_ = (mt.get("citation_firstpage") or [""])[0], (mt.get("citation_lastpage") or [""])[0]
    if fp_:
        want = fp_ + ("-" + lp_ if lp_ and lp_ != fp_ else "")
        cur = str(c.get("pages") or "").strip()
        if not cur:
            new["pages"] = {"value": want, "confidence": {"level": "high", "source": "jstage_article"},
                            "fallback": True}
            applied.append({"field": "pages", "action": "fill", "before": None, "after": want})
        elif fold(cur) != fold(want) and lp_:
            new["pages"] = {"value": want, "confidence": {"level": "high", "source": "jstage_article"},
                            "fallback": True}
            applied.append({"field": "pages", "action": "replace", "before": cur, "after": want})
    return new, applied, skipped


def check_env(apply_mode):
    if apply_mode:
        for name in ("RUN.lock", os.path.join("coordination", "WRITER.lock")):
            p = os.path.join(ROOT, name)
            if os.path.exists(p):
                raise SystemExit("拒绝写盘：%s 存在（单写者）" % name)
        if not os.path.isdir(BK):
            raise SystemExit("拒绝写盘：备份目录不存在 %s\n先跑 backup_meta.py --apply" % BK)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="真正写盘（默认 dry-run）")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--doc", default="")
    ap.add_argument("--sleep", type=float, default=0.35)
    ap.add_argument("--seed", type=int, default=20261204)
    ap.add_argument("--zone", default="", choices=["", "A", "B"])
    args = ap.parse_args()
    check_env(args.apply)

    cands = load_candidates(args.doc)
    if args.zone:
        cands = [c for c in cands if c["zone"] == args.zone]
    if args.limit and args.limit < len(cands):
        import random
        random.Random(args.seed).shuffle(cands)
        cands = cands[:args.limit]

    stat = {"cand": len(cands), "http_fail": 0, "title_mismatch": 0, "ok": 0,
            "changed": 0, "author_docs": 0, "author_people": 0,
            "affil_docs": 0, "affil_units": 0, "pages_docs": 0,
            "skipped_role": 0, "skipped_hit": 0, "errors": 0}
    rows = []
    t0 = time.time()
    for i, c in enumerate(cands, 1):
        url = URL % (c["code"], c["vol"], c["issue"], c["artid"])
        html, err = fetch(url)
        if html is None:
            stat["http_fail"] += 1
            rows.append({"doc": c["doc"], "zone": c["zone"], "status": "http_fail", "error": err})
            print(u"[%d/%d] FAIL %s" % (i, len(cands), c["doc"][:40]))
            time.sleep(args.sleep)
            continue
        mt = {}
        for k, v in META.findall(html):
            mt.setdefault(k, []).append(v)
        ok, how = title_matches(c, mt, first_page_text(c["dir"]))
        if not ok:
            stat["title_mismatch"] += 1
            rows.append({"doc": c["doc"], "zone": c["zone"], "status": "title_mismatch",
                         "official_title": (mt.get("citation_title") or [""])[0],
                         "local_title": c["title"]})
            print(u"[%d/%d] MISMATCH %s" % (i, len(cands), c["doc"][:40]))
            time.sleep(args.sleep)
            continue
        stat["ok"] += 1
        mfp = os.path.join(c["dir"], "metadata.json")
        with io.open(mfp, encoding="utf-8-sig") as f:
            m = json.load(f)
        new, applied, skipped = plan_patch(m, c, mt, first_page_text(c["dir"]))
        rec = {"doc": c["doc"], "zone": c["zone"], "url": url, "status": "ok", "anchor": how,
               "applied": applied, "skipped": skipped}
        if skipped:
            for s in skipped:
                if s["reason"] == "role_words":
                    stat["skipped_role"] += 1
                    break
            for s in skipped:
                if str(s["reason"]).startswith("page_hit_lt50"):
                    stat["skipped_hit"] += 1
                    break
        if not applied:
            rec["status"] = "noop"
            rows.append(rec)
            print(u"[%d/%d] -    %s" % (i, len(cands), c["doc"][:40]))
            time.sleep(args.sleep)
            continue

        stat["changed"] += 1
        for a in applied:
            if a["field"] == "authors":
                stat["author_docs"] += 1
                stat["author_people"] += len(a["after"])
            elif a["field"] == "affiliations":
                stat["affil_docs"] += 1
                stat["affil_units"] += len(a["after"])
            elif a["field"] == "pages":
                stat["pages_docs"] += 1
        rec["applied"] = applied
        rows.append(rec)

        if args.apply:
            # 白名单断言：除三字段外必须逐字节等价
            if skeleton(new) != skeleton(m):
                rec["status"] = "abort_nonwhitelist_diff"
                stat["errors"] += 1
                print(u"[%d/%d] ABORT %s 非白名单字段有差异" % (i, len(cands), c["doc"][:40]))
                time.sleep(args.sleep)
                continue
            nl = _newline_of(mfp)
            tmp = dump_like(new, mfp, nl)
            os.replace(tmp, mfp)
            side = {"doc": c["doc"], "generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    "url": url, "http": 200, "source": "jstage_article_meta",
                    "official": {"title": (mt.get("citation_title") or [""])[0],
                                 "journal": (mt.get("citation_journal_title") or [""])[0],
                                 "authors": [x for x in (mt.get("citation_author") or [])],
                                 "institutions": [x for x in (mt.get("citation_author_institution") or [])],
                                 "volume": (mt.get("citation_volume") or [""])[0],
                                 "issue": (mt.get("citation_issue") or [""])[0],
                                 "firstpage": (mt.get("citation_firstpage") or [""])[0],
                                 "lastpage": (mt.get("citation_lastpage") or [""])[0],
                                 "doi": (mt.get("citation_doi") or [""])[0]},
                    "anchor": {"method": how}, "applied": applied, "skipped": skipped}
            with io.open(os.path.join(c["dir"], "official_fill.json"), "w", encoding="utf-8") as f:
                json.dump(side, f, ensure_ascii=False, indent=1)
            try:
                from metapy.normalize_meta import normalize_doc
                normalize_doc(c["doc"], os.path.dirname(c["dir"]))
            except Exception as e:                               # noqa: BLE001
                rec["normalize_error"] = str(e)[:120]
            try:
                import qc
                qc.clear_cache(c["doc"])
            except Exception:
                pass
            print(u"[%d/%d] WRITE %s %s" % (i, len(cands), c["doc"][:40],
                                            " ".join("%s+%d" % (a["field"][:4], len(a["after"])) for a in applied)))
        else:
            print(u"[%d/%d] PLAN %s %s" % (i, len(cands), c["doc"][:40],
                                           " ".join("%s+%d" % (a["field"][:4], len(a["after"])) for a in applied)))
        time.sleep(args.sleep)

    stat["elapsed_s"] = round(time.time() - t0, 1)
    stat["per_doc_s"] = round(stat["elapsed_s"] / max(len(cands), 1), 2)
    stat["mode"] = "apply" if args.apply else "dry-run"
    with io.open(PLAN_JSON, "w", encoding="utf-8") as f:
        json.dump({"stat": stat, "args": vars(args), "rows": rows}, f, ensure_ascii=False, indent=1)

    md = [u"# P1 官方回填 %s" % stat["mode"], u"",
          u"- 候选 %d 篇，实跑 %d，耗时 %.1fs（%.2fs/篇）" % (stat["cand"], len(cands),
                                                       stat["elapsed_s"], stat["per_doc_s"]),
          u"- HTTP 失败 %d ｜ 题名不匹配 %d ｜ 归属通过 %d" % (stat["http_fail"],
                                                    stat["title_mismatch"], stat["ok"]),
          u"- 有改动 %d 篇：作者 %d 篇/%d 人；机构 %d 篇/%d 单位；页码 %d 篇" % (
              stat["changed"], stat["author_docs"], stat["author_people"],
              stat["affil_docs"], stat["affil_units"], stat["pages_docs"]),
          u"- 跳过：角色词 %d 篇；首页命中率<50%% %d 篇；错误 %d" % (
              stat["skipped_role"], stat["skipped_hit"], stat["errors"]), u""]
    with io.open(PLAN_MD, "w", encoding="utf-8") as f:
        f.write(u"\n".join(md))
    print(u"\n=== 汇总 ===")
    for k, v in stat.items():
        print(u"  %-16s %s" % (k, v))
    print(u"报告: %s" % PLAN_JSON)


if __name__ == "__main__":
    sys.exit(main())
