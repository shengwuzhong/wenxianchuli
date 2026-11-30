# -*- coding: utf-8 -*-
"""日文文献指标快照（T-20261130-JP-METRICS 交付物）。

用途: 每个 JP 任务开工前跑一次, 收工再跑一次, 用**同一分母的前后对比**判验收。
只读 out/ 与 zones/zone_b/out/ 下的 metadata.json 与 unified/page_0.json,
不写任何业务产物; 唯一写入是本目录下的 jp_metrics_<label>.json。

指标(全部确定性, 无随机、无时间戳进 payload):
  docs_total                      分母(有 metadata.json 的文档数)
  nonempty_<field>               16 类各自非空篇数
  volume_is_issue                 volume == doc-id.issue 且 != doc-id.vol(把期当卷)
  volume_is_issue_ratio           上述 / 可解析 doc-id 篇数
  journal_vol_residue             journal 字段残留 "N 巻/卷" 的篇数
  journal_vol_residue_wrong       其中 volume != 该 N 的篇数
  volume_bad_provable             上述错值中, 首页原文含 "N巻"/"Vol. N" 可证的篇数
  pages_year_span                 pages 形如 2015-2016 的篇数
  authors_empty_body_nonempty     作者空但正文非空的篇数
  cite_foot_both_empty            引文句与脚注同时为空的篇数
  keywords_empty_auto_nonempty    keywords 空但 keywords_auto 非空
  doi_on_page0                    首页文本出现 DOI 的篇数

用法:
  python coordination/eval/jp_metrics_snapshot.py --label before-VOL
  python coordination/eval/jp_metrics_snapshot.py --label after-VOL --json out.json
  python coordination/eval/jp_metrics_snapshot.py --diff before-VOL after-VOL
"""
import argparse
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ZONES = [("A", "out"), ("B", os.path.join("zones", "zone_b", "out"))]
OUTDIR = os.path.join(ROOT, "coordination", "eval")

FIELDS = ["title", "authors", "affiliations", "journal", "year", "volume", "issue",
          "pages", "keywords", "abstract", "body", "citation_spans", "references",
          "funding", "software", "datasets", "footnote_refs"]

PID = re.compile(r"^(\d+)_([A-Za-z][A-Za-z0-9\.\-]{2,})_(\d+)_(\d+)_")
VOLINJ = re.compile(u"(\\d{1,3})\\s*[巻卷]\\s*$")
YEARSPAN = re.compile(r"^(19|20)\d{2}\s*[-–]\s*(19|20)\d{2}$")
DOI = re.compile(r"10\.\d{4,}/[A-Za-z0-9._;:()/<>\[\]%\-]+")


def val(m, k):
    v = m.get(k)
    return v.get("value") if isinstance(v, dict) else v


def ne(v):
    if isinstance(v, list):
        return len(v) > 0
    return bool(str(v or "").strip())


def iter_docs():
    for zone, rel in ZONES:
        root = os.path.join(ROOT, rel)
        if not os.path.isdir(root):
            continue
        for doc in sorted(os.listdir(root)):
            d = os.path.join(root, doc)
            fp = os.path.join(d, "metadata.json")
            if not os.path.isfile(fp):
                continue
            try:
                meta = json.load(io.open(fp, encoding="utf-8"))
            except Exception:
                continue
            yield zone, doc, d, meta


def page0_text(d):
    p = os.path.join(d, "unified", "page_0.json")
    if not os.path.isfile(p):
        return ""
    try:
        return io.open(p, encoding="utf-8").read()
    except Exception:
        return ""


def snapshot():
    m = {"docs_total": 0}
    for f in FIELDS:
        m["nonempty_" + f] = 0
    m.update({"volume_parseable": 0, "volume_is_issue": 0,
              "journal_vol_residue": 0, "journal_vol_residue_wrong": 0,
              "volume_bad_provable": 0, "pages_year_span": 0,
              "authors_empty_body_nonempty": 0, "cite_foot_both_empty": 0,
              "keywords_empty_auto_nonempty": 0, "doi_on_page0": 0})
    for zone, doc, d, meta in iter_docs():
        m["docs_total"] += 1
        for f in FIELDS:
            if ne(val(meta, f)):
                m["nonempty_" + f] += 1
        v = str(val(meta, "volume") or "")
        j = str(val(meta, "journal") or "")
        pm = PID.match(doc)
        if pm:
            m["volume_parseable"] += 1
            iv, ii = pm.group(3), pm.group(4)
            if v != iv and v == ii:
                m["volume_is_issue"] += 1
                t = page0_text(d)
                if ("%s巻" % iv) in t or ("%s 巻" % iv) in t or ("Vol. %s" % iv) in t:
                    m["volume_bad_provable"] += 1
        mm = VOLINJ.search(j)
        if mm:
            m["journal_vol_residue"] += 1
            if v != mm.group(1):
                m["journal_vol_residue_wrong"] += 1
        if YEARSPAN.match(str(val(meta, "pages") or "").strip()):
            m["pages_year_span"] += 1
        if not ne(val(meta, "authors")) and ne(val(meta, "body")):
            m["authors_empty_body_nonempty"] += 1
        if not ne(val(meta, "citation_spans")) and not ne(val(meta, "footnote_refs")):
            m["cite_foot_both_empty"] += 1
        if not ne(val(meta, "keywords")) and ne(val(meta, "keywords_auto")):
            m["keywords_empty_auto_nonempty"] += 1
        if DOI.search(page0_text(d)):
            m["doi_on_page0"] += 1
    n = max(1, m["docs_total"])
    m["ratio_volume_is_issue"] = round(100.0 * m["volume_is_issue"] / max(1, m["volume_parseable"]), 2)
    m["ratio_pages_year_span"] = round(100.0 * m["pages_year_span"] / n, 2)
    m["ratio_authors_empty"] = round(100.0 * m["authors_empty_body_nonempty"] / n, 2)
    m["ratio_cite_foot_both_empty"] = round(100.0 * m["cite_foot_both_empty"] / n, 2)
    m["ratio_keywords_empty"] = round(100.0 * m["keywords_empty_auto_nonempty"] / n, 2)
    for f in FIELDS:
        m["ratio_" + f] = round(100.0 * m["nonempty_" + f] / n, 2)
    return m


def print_table(m):
    print("docs_total = %d" % m["docs_total"])
    print("\n%-22s %8s %8s" % ("指标", "数值", "占比"))
    for k in sorted(m):
        if k.startswith("nonempty_"):
            f = k[len("nonempty_"):]
            print("%-22s %8d %7.2f%%" % ("非空·" + f, m[k], m.get("ratio_" + f, 0)))
    for k in ("volume_is_issue", "journal_vol_residue", "journal_vol_residue_wrong",
              "volume_bad_provable", "pages_year_span", "authors_empty_body_nonempty",
              "cite_foot_both_empty", "keywords_empty_auto_nonempty", "doi_on_page0"):
        if k in m:
            print("%-22s %8d %7.2f%%" % (k, m[k], round(100.0 * m[k] / max(1, m["docs_total"]), 2)))
    print("\nvolume_is_issue_ratio = %.2f%% (分母 %d 可解析)" % (m["ratio_volume_is_issue"], m["volume_parseable"]))


def path_of(label):
    return os.path.join(OUTDIR, "jp_metrics_%s.json" % label)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", default=None)
    ap.add_argument("--json", default=None)
    ap.add_argument("--diff", nargs=2, default=None)
    a = ap.parse_args()

    if a.diff:
        x = json.load(io.open(path_of(a.diff[0]), encoding="utf-8"))
        y = json.load(io.open(path_of(a.diff[1]), encoding="utf-8"))
        print("%-28s %10s %10s %10s" % ("指标", a.diff[0], a.diff[1], "变化"))
        bad = 0
        for k in sorted(set(x) & set(y)):
            if isinstance(x[k], (int, float)) and isinstance(y[k], (int, float)) and x[k] != y[k]:
                d = y[k] - x[k]
                flag = ""
                if k.startswith("ratio_"):
                    flag = "  <== 比例变化"
                print("%-28s %10s %10s %+10s%s" % (k, x[k], y[k], d, flag))
                bad += 1
        print("-- %d 项变化" % bad)
        return 0

    m = snapshot()
    print_table(m)
    label = a.label or "latest"
    fp = a.json or path_of(label)
    with io.open(fp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(m, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write(u"\n")
    print("\nwritten -> %s" % fp)
    return 0


if __name__ == "__main__":
    sys.exit(main())
