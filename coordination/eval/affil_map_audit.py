# -*- coding: utf-8 -*-
"""作者-机构映射诊断 (T-20261126-AFFIL-MAP) —— 只读数据, 唯一写入是自身报告。

目的: 量化「作者上标 → 机构脚注」映射在全库的失效规模, 判定 00256 那类
"三位作者全挂到同一机构" 是个案还是普遍。

不做抽取重跑, 只读 metadata.json + unified/page_0.json, 用与 front.py 同源的
判据复现"标记是否能配到脚注", 并把命中不了的情况分类:

  A. 同上标 → 多机构, 但元数据里所有作者同一机构 (最像错配的直接证据)
  B. 作者标记数字在首页原始机构行里找不到对应编号 (必然走 affils_zone 兜底)
  C. 机构行以 LaTeX/HTML 上标形式出现在正文 Text 块 (而非 Footnote 块), 现行
     _en_affil_strong 不认 Agency/Directorate/Authority 一类词 → 只入区不入脚注
  D. 脚注行编号无右括号 ("1 独…機構 大洗駐在"), MARKER_LINE 要求 '1)' → 整行漏收

输出: coordination/eval/affil_map_audit.json + .md (逐篇明细 + 汇总)
用法: python coordination/eval/affil_map_audit.py [--limit N] [--no-write]

  --no-write 只打印汇总, 不写报告。报告是 1.7MB × 2 的逐篇明细, 数据一变就产生
             巨量 diff, 日常抽查用 --no-write 可避免把工作树弄脏。
"""
import io
import json
import os
import re
import sys
import unicodedata
import collections

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ZONES = [("A", os.path.join(ROOT, "out")), ("B", os.path.join(ROOT, "zones", "zone_b", "out"))]

# 与 metapy.front 同源的基础词表(此处独立实现, 免得诊断脚本随被测代码一起改)
JP_AFFIL = re.compile(u"(大学|大学院|研究科|研究部|研究所|研究センター|研究会|学部|学科|病院|"
                      u"学会|協会|株式会社|財団|センター|機構|部門|駐在|事業所|工場|本社|支社|"
                      u"University|College|Institute|Laboratory|Dept\\.|School of|Hospital)")
EN_AFFIL = re.compile(r"\b(?:Department|Dept\.?|University|Univ\.?|College|School|Center|Centre|"
                      r"Hospital|Institute|Laboratory|Lab\.?|Corporation|Corp\.?|Inc\.?|Ltd\.?|Co\.?|"
                      r"Agency|Directorate|Authority|Organization|Organisation|Foundation|"
                      r"Research\s+(?:Center|Centre|Institute|Laboratory)|Academy)\b", re.I)
# 编号行: '*1' '1)' '1.' '1 ' '†' — 比 MARKER_LINE 宽松, 用来测"现行严格判据漏掉多少"
MARKER_LOOSE = re.compile(u"^(\\*{1,4}\\s*\\d{0,2}|\\d{1,2}\\s*[).、]?|†{1,2}|‡{1,2}|§)\\s*(.+)$", re.S)
SUP_LATEX = re.compile(r"^\$\s*\^\{?([^}$]+?)\}?\s*\$")
SUP_HTML = re.compile(r"^<sup>([^<]+)</sup>")
NUM = re.compile(r"\d+")
SEG_SPLIT = re.compile(r"(\$\s*\^\{[^}$]*?\}\s*\$|\^\{[^}]*\}|<sup>[^<]*</sup>)")


def _marker_of(tok):
    """上标 token → 编号字符串(去右括号/星号), 非编号返回 None。"""
    m = re.match(r"\$\s*\^\{([^}$]*?)\}", tok) or re.match(r"\^\{([^}]*)\}", tok) \
        or re.match(r"<sup>([^<]*)</sup>", tok)
    if not m:
        return None
    body = m.group(1).strip().rstrip(")").lstrip("*")
    body = re.split(r"[,，、;；\s]+", body)[0] if body else ""
    return body or None


def _norm_text(s):
    """机构串归一: NFKC + 小写 + 去空白标点, 便于中日英混排下比对。"""
    s = unicodedata.normalize("NFKC", s or "").lower()
    s = re.sub(r"[\s\u3000]+", "", s)
    s = re.sub(r"[.,;:()\[\]{}<>/\\\-‐−–—_・·、。，（）「」『』]+", "", s)
    return s


def _bigrams(s):
    return set(s[i:i + 2] for i in range(max(0, len(s) - 1))) or set([s])


def _sim(a, b):
    """字符二元组 Jaccard: 对日英两套同机构文本也稳(共享地名/缩写)。"""
    na, nb = _norm_text(a), _norm_text(b)
    if not na or not nb:
        return 0.0
    if na in nb or nb in na:
        return 1.0
    A, B = _bigrams(na), _bigrams(nb)
    return len(A & B) / float(len(A | B) or 1)



def _txt(v):
    if isinstance(v, dict):
        return v.get("value") or ""
    return v or ""


def _authors(meta):
    return [a for a in (meta.get("authors") or []) if isinstance(a, dict)]


def _affil_of(a):
    return (a.get("affiliation") or "").strip()


def _raw_evidence(page0):
    """从首页 unified 回收机构行证据。返回 dict:
    foot_strict: Footnote 块里能按现行严格判据识别的 编号 → 文本
    foot_loose:  放宽判据(含无右括号编号/行内标记)后的 编号 → 文本
    text_sup:    非 Footnote 块里以上标/编号开头的机构行 [(块类型, marker, 文本)]
    """
    foot_strict, foot_loose = {}, {}
    text_sup = []
    for u in page0.get("unified") or []:
        typ = u.get("type")
        for ln in (u.get("main_text") or "").split("\n"):
            s = ln.strip()
            if not s:
                continue
            segs = SEG_SPLIT.split(s)
            # 段 0 = 首个标记之前的文本; 其后交替 [标记, 文本]
            head_text = segs[0].strip()
            pairs = []
            for i in range(1, len(segs), 2):
                tok = segs[i]
                body = (segs[i + 1] if i + 1 < len(segs) else "").strip(" ,，、;；：:·•")
                mk = _marker_of(tok)
                if mk is not None:
                    pairs.append((mk, body, tok))
            if pairs:
                # 行首就是上标 → 该行是机构行; 否则(正文里的引用上标)只在不含句末标点时收
                lead = bool(s[:1] in ("$", "^", "<"))
                for mk, body, _tok in pairs:
                    if not (JP_AFFIL.search(body) or EN_AFFIL.search(body)):
                        continue
                    if not lead and re.search(u"[。．]$", body):
                        continue
                    if typ == "Footnote":
                        foot_loose[mk] = body
                        if lead:      # 行首即上标(LaTeX/裸上标/HTML) → front.py 现行判据能收到
                            foot_strict[mk] = body
                    else:
                        text_sup.append((typ, mk, body))
                # 严格判据: 行首形如 '1)' / '*1' / '†' 才算
                lm = MARKER_LOOSE.match(s)
                if typ == "Footnote" and lm and re.fullmatch(u"\\d{1,2}\\)", lm.group(1).strip()) \
                        and (JP_AFFIL.search(lm.group(2)) or EN_AFFIL.search(lm.group(2))):
                    foot_strict[lm.group(1).strip().rstrip(")")] = lm.group(2).strip()
                continue
            if typ != "Footnote":
                continue
            m = MARKER_LOOSE.match(s)
            if not m:
                continue
            mk2, body = m.group(1).strip(), m.group(2).strip()
            if not (JP_AFFIL.search(body) or EN_AFFIL.search(body)):
                continue
            key = mk2.rstrip(")").lstrip("*")
            if re.fullmatch(r"\d{1,2}\)", mk2):
                foot_strict[key] = body
            elif mk2.startswith("*") or mk2 in ("†", "‡", "§"):
                foot_strict[key or mk2] = body
            foot_loose[key or mk2] = body
    return {"foot_strict": foot_strict, "foot_loose": foot_loose, "text_sup": text_sup}


def audit_doc(zone, doc, doc_dir):
    mp = os.path.join(doc_dir, "metadata.json")
    if not os.path.isfile(mp):
        return None
    try:
        meta = json.load(io.open(mp, encoding="utf-8"))
    except Exception as e:
        return {"zone": zone, "doc": doc, "error": "metadata.json: %s" % e}
    page0_path = os.path.join(doc_dir, "unified", "page_0.json")
    if not os.path.isfile(page0_path):
        return {"zone": zone, "doc": doc, "error": "no page_0.json"}
    try:
        page0 = json.load(io.open(page0_path, encoding="utf-8"))
    except Exception as e:
        return {"zone": zone, "doc": doc, "error": "page_0.json: %s" % e}

    authors = _authors(meta)
    affs = [_affil_of(a) for a in authors]
    distinct = []
    for a in affs:
        if a and a not in distinct:
            distinct.append(a)
    ev = _raw_evidence(page0)
    strict, loose = ev["foot_strict"], ev["foot_loose"]

    # 作者标记数字集合
    author_nums = set()
    for a in authors:
        for mk in (a.get("markers") or []):
            author_nums.update(int(x) for x in NUM.findall(str(mk)))
    strict_nums = set(int(x) for k in strict for x in NUM.findall(k))
    loose_nums = set(int(x) for k in loose for x in NUM.findall(k))
    raw_sup_nums = set(int(mk) for (_t, mk, _b) in ev["text_sup"] if mk.isdigit())

    flags = []
    # A: 原始证据里有多于一个机构, 元数据却把所有人挂到同一个
    raw_multi = len(set([v.strip() for v in loose.values()])) >= 2 or len(loose_nums) >= 2
    if len(authors) >= 2 and raw_multi and len(distinct) <= 1:
        flags.append("A_same_affil_multi_raw")
    # B: 作者标记在严格脚注集合里一个都配不上
    unmatched = sorted(n for n in author_nums if n not in strict_nums)
    if authors and strict_nums and unmatched and len(unmatched) == len(author_nums):
        flags.append("B_no_strict_match")
    if authors and not strict_nums:
        flags.append("B_no_footnote_at_all")
    # C: 机构行以正文上标形式出现 (非 Footnote)
    if ev["text_sup"]:
        flags.append("C_affil_in_text_block")
    # D: 脚注编号无右括号, 严格判据漏收
    if set(loose) - set(strict):
        flags.append("D_marker_no_paren")

    # E: 逐作者核对 —— 已填机构更像"别的编号"的原文, 而不是自己编号的原文
    raw_by_num = {}
    for k, v in loose.items():
        for n in NUM.findall(k):
            raw_by_num.setdefault(int(n), []).append(v)
    for (_t, mk, body) in ev["text_sup"]:
        if mk.isdigit():
            raw_by_num.setdefault(int(mk), []).append(body)
    wrongs = []
    for a in authors:
        aff = _affil_of(a)
        if not aff:
            continue
        nums = sorted(set(int(x) for mk in (a.get("markers") or []) for x in NUM.findall(str(mk))))
        if not nums or not raw_by_num:
            continue
        own = max([_sim(aff, t) for n in nums for t in raw_by_num.get(n, [])] or [0.0])
        best_n, best_s = None, 0.0
        for n, texts in raw_by_num.items():
            s = max(_sim(aff, t) for t in texts)
            if s > best_s:
                best_n, best_s = n, s
        if best_n is not None and best_n not in nums and best_s >= 0.45 \
                and best_s >= own + 0.15:
            wrongs.append({"name": a.get("name"), "markers": a.get("markers"),
                           "assigned": aff[:120], "looks_like_marker": best_n,
                           "sim_other": round(best_s, 2), "sim_own": round(own, 2)})
    if wrongs:
        flags.append("E_wrong_marker")

    # F: 作者有自己的编号原文, 但机构为空
    missing = []
    for a in authors:
        if _affil_of(a):
            continue
        nums = sorted(set(int(x) for mk in (a.get("markers") or []) for x in NUM.findall(str(mk))))
        if any(n in raw_by_num for n in nums):
            missing.append({"name": a.get("name"), "markers": a.get("markers")})
    if missing:
        flags.append("F_missing_with_raw")


    return {
        "zone": zone,
        "doc": doc,
        "n_authors": len(authors),
        "n_distinct_affil": len(distinct),
        "author_nums": sorted(author_nums),
        "strict_nums": sorted(strict_nums),
        "loose_nums": sorted(loose_nums),
        "text_sup_nums": sorted(raw_sup_nums),
        "n_text_sup": len(ev["text_sup"]),
        "n_foot_loose": len(loose),
        "flags": flags,
        "wrong_authors": wrongs,
        "missing_authors": missing,
        "authors": [{"name": a.get("name"), "markers": a.get("markers"),
                     "affiliation": (a.get("affiliation") or "")[:160]} for a in authors],
        "distinct_affil": [d[:160] for d in distinct],
        "evidence": {
            "strict": {k: v[:120] for k, v in strict.items()},
            "loose_extra": {k: v[:120] for k, v in loose.items() if k not in strict},
            "text_sup": [{"type": t, "marker": m, "text": b[:120]} for t, m, b in ev["text_sup"]],
        },
    }


def main():
    limit = None
    if "--limit" in sys.argv:
        limit = int(sys.argv[sys.argv.index("--limit") + 1])
    no_write = "--no-write" in sys.argv
    rows = []
    for zone, root in ZONES:
        if not os.path.isdir(root):
            continue
        docs = sorted(d for d in os.listdir(root) if os.path.isdir(os.path.join(root, d)))
        if limit:
            docs = docs[:limit]
        for doc in docs:
            r = audit_doc(zone, doc, os.path.join(root, doc))
            if r:
                rows.append(r)

    ok = [r for r in rows if not r.get("error")]
    err = [r for r in rows if r.get("error")]
    flagc = collections.Counter(f for r in ok for f in r["flags"])
    # 只看多作者篇 (单作者挂错也会错, 但不是"映射"问题)
    multi = [r for r in ok if r["n_authors"] >= 2]
    multi_same = [r for r in multi if r["n_distinct_affil"] <= 1]
    multi_same_rawmulti = [r for r in multi_same if len(r["loose_nums"]) >= 2]
    wrong_docs = [r for r in ok if "E_wrong_marker" in r["flags"]]
    missing_docs = [r for r in ok if "F_missing_with_raw" in r["flags"]]

    summary = {
        "docs_total": len(rows),
        "docs_ok": len(ok),
        "docs_error": len(err),
        "multi_author": len(multi),
        "multi_same_affil": len(multi_same),
        "multi_same_affil_with_multi_raw": len(multi_same_rawmulti),
        "wrong_marker_docs": len(wrong_docs),
        "wrong_marker_authors": sum(len(r["wrong_authors"]) for r in wrong_docs),
        "missing_with_raw_docs": len(missing_docs),
        "missing_with_raw_authors": sum(len(r["missing_authors"]) for r in missing_docs),
        "flag_counts": dict(flagc),
        "flag_by_zone": {z: dict(collections.Counter(f for r in ok if r["zone"] == z for f in r["flags"]))
                         for z, _ in ZONES},
        "no_footnote_at_all": sum(1 for r in ok if "B_no_footnote_at_all" in r["flags"]),
    }
    out = {"summary": summary, "rows": rows}
    d = os.path.join(ROOT, "coordination", "eval")
    # newline="\n": .gitattributes 是 `* text=auto eol=lf`, 而 Windows 上 Python 默认
    # 换行转换会把报告写成 CRLF —— 内容与 blob 一致, 但 git 判脏, 随后 merge_check 的
    # "working tree is not clean" 会把闸门挡在门外(2026-11-30 实测踩到)。
    if not no_write:
        with io.open(os.path.join(d, "affil_map_audit.json"), "w", encoding="utf-8",
                     newline="\n") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)

    lines = [u"# 作者-机构映射诊断 (T-20261126-AFFIL-MAP)", u"",
             u"样本 %d 篇 (可读 %d / 出错 %d)" % (len(rows), len(ok), len(err)), u"",
             u"## 汇总", u"", u"| 指标 | 篇数 |", u"|---|---|",
             u"| 多作者篇 | %d |" % len(multi),
             u"| 多作者且所有作者同一机构 | %d |" % len(multi_same),
             u"| 其中首页原始证据显示有 ≥2 个机构编号 | **%d** |" % len(multi_same_rawmulti),
             u"| **挂错机构(E: 更像别的编号)** 篇/人 | **%d / %d** |" % (len(wrong_docs), summary["wrong_marker_authors"]),
             u"| **有编号原文但机构为空(F)** 篇/人 | %d / %d |" % (len(missing_docs), summary["missing_with_raw_authors"]),
             u"| 首页一个可识别机构脚注都没有 | %d |" % summary["no_footnote_at_all"],
             u"", u"## 各类标记命中", u"", u"| flag | 篇数 |", u"|---|---|"]
    for k, v in flagc.most_common():
        lines.append(u"| %s | %d |" % (k, v))
    lines += [u"", u"## 最可疑的前 40 篇 (A + 原始多编号)", u"",
              u"| zone | doc | 作者数 | 机构数 | 作者标记 | 原始编号 | text_sup |",
              u"|---|---|---|---|---|---|---|"]
    for r in multi_same_rawmulti[:40]:
        lines.append(u"| %s | %s | %d | %d | %s | %s | %d |" % (
            r["zone"], r["doc"], r["n_authors"], r["n_distinct_affil"],
            ",".join(map(str, r["author_nums"])), ",".join(map(str, r["loose_nums"])), r["n_text_sup"]))
    if not no_write:
        with io.open(os.path.join(d, "affil_map_audit.md"), "w", encoding="utf-8",
                     newline="\n") as f:
            f.write(u"\n".join(lines) + u"\n")
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
