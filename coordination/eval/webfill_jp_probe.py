# -*- coding: utf-8 -*-
"""Phase 0 探针: 日文文献 DOI → doi.org CSL 的结构化补值可行性与风险量化。

只读 out/ 与 zones/zone_b/out 下的 metadata.json + unified/page_*.json,
**不写任何 out/ 产物**; 唯一写入是本目录下的 webfill_jp_probe.json / .md。

要回答四个问题(决定是否值得做联网回填的 Phase 1):
  1) 命中率: 有 DOI 的文档里, doi.org CSL 能返回结构化卷/期的比例;
  2) 一致率: CSL 的卷/期与本地已抽出的值是否一致(只对本地已有的字段比);
  3) 污染率: "抓错 DOI"(抓到参考文献里的 DOI)有多少 —— 用 container-title
     与本地 journal/journal_en 折叠比对来判, 再加"卷冲突即冲突"的第二道;
  4) 首页 vs 任意页 两种 DOI 提取口径的差异(污染率与覆盖率)。

用法:
  python coordination/eval/webfill_jp_probe.py [--limit N] [--sleep 1.0]
"""
import io
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ZONES = [("A", os.path.join(ROOT, "out")), ("B", os.path.join(ROOT, "zones", "zone_b", "out"))]
OUT_JSON = os.path.join(ROOT, "coordination", "eval", "webfill_jp_probe.json")
OUT_MD = os.path.join(ROOT, "coordination", "eval", "webfill_jp_probe.md")

# DOI 只允许 ASCII 可见字符(DOI Handbook / RFC3986 子集)。原先用 [^\s] 会把日文、
# 全角空格一起吞进来 → urllib 头部编码抛 UnicodeEncodeError, 也会把正文误粘进 DOI。
DOI_RE = re.compile(u"10\\.\\d{4,}/[A-Za-z0-9._;:()/<>\\[\\]%\\-]+")
UA = "multidoc-local-probe/1.0 (read-only feasibility check)"


def _val(m, k):
    v = m.get(k)
    return v.get("value") if isinstance(v, dict) else v


def _fold(s):
    s = unicodedata.normalize("NFKC", str(s or "")).lower()
    return re.sub(u"[^0-9a-z\u3040-\u30ff\u4e00-\u9fff]", "", s)


def _clean_doi(d):
    return (d or "").rstrip(".,;:)]}>-\uff09\u3001\u3002")


def _scan_doi(doc_dir):
    """返回 (首页 DOI, 任意页 DOI)。"""
    p0 = os.path.join(doc_dir, "unified", "page_0.json")
    any_doi = None
    p0_doi = None
    if os.path.isfile(p0):
        try:
            m = DOI_RE.search(io.open(p0, encoding="utf-8").read())
            if m:
                p0_doi = _clean_doi(m.group(0))
        except Exception:
            pass
    if p0_doi:
        return p0_doi, p0_doi
    try:
        names = sorted(os.listdir(os.path.join(doc_dir, "unified")))
    except Exception:
        return None, None
    for n in names:
        if not (n.startswith("page_") and n.endswith(".json")):
            continue
        try:
            m = DOI_RE.search(io.open(os.path.join(doc_dir, "unified", n), encoding="utf-8").read())
        except Exception:
            continue
        if m:
            any_doi = _clean_doi(m.group(0))
            break
    return p0_doi, any_doi


def _csl(doi, timeout=20, retry=1):
    url = "https://doi.org/" + doi
    last = None
    for attempt in range(retry + 1):
        try:
            req = urllib.request.Request(url, headers={
                "Accept": "application/vnd.citationstyles.csl+json", "User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return {"ok": True, "status": r.status,
                        "json": json.loads(r.read().decode("utf-8", "replace"))}
        except urllib.error.HTTPError as e:
            last = "HTTP %s" % e.code
            if e.code in (429, 500, 502, 503, 504):
                time.sleep(5)
                continue
            return {"ok": False, "status": e.code, "error": last}
        except Exception as e:
            last = "%s: %s" % (type(e).__name__, e)
            time.sleep(2)
    return {"ok": False, "error": last or "unknown"}


def main():
    limit = None
    sleep_s = 1.0
    if "--limit" in sys.argv:
        limit = int(sys.argv[sys.argv.index("--limit") + 1])
    if "--sleep" in sys.argv:
        sleep_s = float(sys.argv[sys.argv.index("--sleep") + 1])

    rows = []
    for zone, root in ZONES:
        if not os.path.isdir(root):
            continue
        for doc in sorted(os.listdir(root)):
            dd = os.path.join(root, doc)
            mfp = os.path.join(dd, "metadata.json")
            if not os.path.isfile(mfp):
                continue
            try:
                meta = json.load(io.open(mfp, encoding="utf-8"))
            except Exception:
                continue
            lv, li = _val(meta, "volume"), _val(meta, "issue")
            if lv and li:
                continue                      # 已齐, 不在回填目标内
            doi_p0, doi_any = _scan_doi(dd)
            if not doi_any:
                continue
            row = {
                "zone": zone, "doc": doc,
                "local": {"journal": _val(meta, "journal"),
                          "journal_en": _val(meta, "journal_en"),
                          "year": _val(meta, "year"), "volume": lv,
                          "issue": li, "pages": _val(meta, "pages")},
                "doi_p0": doi_p0, "doi_any": doi_any,
                "same_doi": bool(doi_p0 and doi_p0 == doi_any),
            }
            c = _csl(doi_p0 or doi_any)
            row["doi_used"] = doi_p0 or doi_any
            row["from_page0"] = bool(doi_p0)
            row["http"] = "ok" if c.get("ok") else (c.get("error") or "err")
            if c.get("ok"):
                j = c["json"] or {}
                ct = j.get("container-title")
                if isinstance(ct, list):
                    ct = ct[0] if ct else None
                row["csl"] = {"container_title": ct,
                              "volume": j.get("volume"), "issue": j.get("issue"),
                              "page": j.get("page"),
                              "year": ((j.get("issued") or {}).get("date-parts") or [[None]])[0][0]}
                # 闸1: 刊名一致(容器标题 vs 本地 journal/journal_en, 双向互含)
                # 注意: 期刊缩写(本地 'Circ J' vs CSL 'Circulation Journal')会让严格闸误杀,
                # 故同时记一个"宽松"信号(去符号后共同子串 >=5 或首字母缩写相等), 供报告区分。
                fc = _fold(ct)
                fj = _fold(row["local"]["journal"])
                fje = _fold(row["local"]["journal_en"])
                title_ok = None
                title_loose = None
                if fc:
                    parts = [x for x in (fj, fje) if x]
                    if parts:
                        title_ok = any(p in fc or fc in p for p in parts)
                        title_loose = title_ok
                        if not title_loose:
                            for p in parts:
                                # 共同子串 >=5
                                for L in range(min(len(p), len(fc)), 4, -1):
                                    if any(p[i:i + L] in fc for i in range(len(p) - L + 1)):
                                        title_loose = True
                                        break
                                if title_loose:
                                    break
                row["gate_title"] = title_ok
                row["gate_title_loose"] = title_loose
                # 闸2: 与本地已有值冲突
                v, i2 = str(j.get("volume") or ""), str(j.get("issue") or "")
                conflict = False
                if lv and v and str(lv) != v:
                    conflict = True
                if li and i2 and str(li) != i2:
                    conflict = True
                row["conflict"] = conflict
                row["vol_match"] = (None if not (lv and v) else str(lv) == v)

                # 独立一致性信号(比刊名更硬): 页码/年份
                def _norm_pages(s):
                    s = unicodedata.normalize("NFKC", str(s or "")).lower()
                    s = re.sub(u"[^0-9\\-_,]", "", s)
                    return s.replace(u"\u2013", "-").replace(u"\u2014", "-")
                lp = _norm_pages(row["local"]["pages"])
                cp = _norm_pages(j.get("page"))
                p_match = None
                if lp and cp:
                    p_match = (lp == cp) or (lp in cp) or (cp in lp)
                ly = re.sub(r"\D", "", str(row["local"]["year"] or ""))
                cy = str(row["csl"]["year"] or "")
                y_match = None
                if ly and cy:
                    y_match = (ly[:4] == cy[:4])
                row["page_match"] = p_match
                row["year_match"] = y_match
                row["verified"] = (p_match is True) or (y_match is True) or (row["vol_match"] is True)
            rows.append(row)
            print("[%d] %-44s %-24s %s" % (len(rows), doc[:44], doi_any[:24], row["http"]), flush=True)
            if limit and len(rows) >= limit:
                break
            time.sleep(sleep_s)
        if limit and len(rows) >= limit:
            break

    ok = [r for r in rows if r["http"] == "ok"]
    filled = [r for r in ok
              if (r["csl"].get("volume") and not r["local"]["volume"])
              or (r["csl"].get("issue") and not r["local"]["issue"])]
    vm = [r for r in ok if r.get("vol_match") is True]
    vmx = [r for r in ok if r.get("vol_match") is False]
    pm = [r for r in ok if r.get("page_match") is True]
    pmx = [r for r in ok if r.get("page_match") is False]
    ym = [r for r in ok if r.get("year_match") is True]
    ymx = [r for r in ok if r.get("year_match") is False]
    t_ok = [r for r in ok if r.get("gate_title") is True]
    t_bad = [r for r in ok if r.get("gate_title") is False]
    tl = [r for r in ok if r.get("gate_title_loose") is True]
    conf = [r for r in ok if r.get("conflict") is True]
    verified = [r for r in ok if r.get("verified") is True]
    unver = [r for r in ok if r.get("verified") is False]
    # 判"疑似抓错 DOI": 有任一已知值明确不一致
    suspect = [r for r in ok
               if r.get("conflict") is True or r.get("vol_match") is False
               or r.get("page_match") is False]
    safe = [r for r in filled
            if r.get("verified") is True and not r.get("conflict")
            and r.get("vol_match") is not False and r.get("page_match") is not False]

    summary = {
        "targets": len(rows),
        "http_ok": len(ok),
        "http_fail": len(rows) - len(ok),
        "can_fill_missing": len(filled),
        "safe_fill_estimate": len(safe),
        "vol_checked": len(vm) + len(vmx),
        "vol_match": len(vm),
        "vol_conflict": len(vmx),
        "page_checked": len(pm) + len(pmx),
        "page_match": len(pm),
        "page_conflict": len(pmx),
        "year_checked": len(ym) + len(ymx),
        "year_match": len(ym),
        "year_conflict": len(ymx),
        "verified_any_known": len(verified),
        "unverifiable": len(unver),
        "suspect_wrong_doi": len(suspect),
        "title_gate_strict_pass": len(t_ok),
        "title_gate_strict_reject": len(t_bad),
        "title_gate_loose_pass": len(tl),
        "title_gate_loose_reject": len(ok) - len(tl),
        "value_conflict": len(conf),
        "doi_p0_vs_any_differ": sum(1 for r in rows if not r["same_doi"]),
        "queried_from_page0": sum(1 for r in rows if r.get("from_page0")),
        "queried_any_only": sum(1 for r in rows if not r.get("from_page0")),
        "suspect_from_page0": sum(1 for r in suspect if r.get("from_page0")),
        "suspect_any_only": sum(1 for r in suspect if not r.get("from_page0")),
    }
    out = {"summary": summary, "rows": rows}
    with io.open(OUT_JSON, "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)

    lines = [u"# 日文文献 DOI→CSL 回填可行性探针 (Phase 0)", u"",
             u"只读探针: 未写任何 `out/` 产物; 数据源 doi.org CSL content negotiation。", u"",
             u"## 汇总", u"", u"| 指标 | 值 |", u"|---|---:|"]
    for k, v in summary.items():
        lines.append(u"| %s | %d |" % (k, v))
    lines += [u"", u"## 明细(前 60)", u"",
              u"| doc | DOI | HTTP | CSL 卷/期/页 | 本地卷/期 | 卷一致 | 刊名闸 | 冲突 |",
              u"|---|---|---|---|---|---|---|---|"]
    for r in rows[:60]:
        c = r.get("csl") or {}
        lines.append(u"| %s | %s | %s | %s/%s/%s | %s/%s | %s | %s | %s |" % (
            r["doc"], r["doi_any"], r["http"],
            c.get("volume") or "-", c.get("issue") or "-", c.get("page") or "-",
            r["local"]["volume"] or "-", r["local"]["issue"] or "-",
            r.get("vol_match"), r.get("gate_title"), r.get("conflict")))
    with io.open(OUT_MD, "w", encoding="utf-8", newline="\n") as f:
        f.write(u"\n".join(lines) + u"\n")
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
