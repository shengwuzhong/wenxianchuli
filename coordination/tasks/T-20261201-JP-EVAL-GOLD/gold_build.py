# -*- coding: utf-8 -*-
"""把 annot/<区>/<doc>.json 合成为 eval16_gold.json + eval16_gold_counts.json。

硬闸门（不过就不收这一篇，报错列出原因）:
  ① presence 16 键齐全, 值必须在四态内
  ② present / missing 必须有 evidence, 每条 {page, uid, quote}
  ③ absent_in_source 必须有 kind=counter 的反证, 且带 how
  ④ unknown 必须在 notes 或 evidence 里写原因
  ⑤ **quote 必须能在 (page, uid) 块里逐字找到**(NFKC + 去空白后 contains)
     —— 这条挡住"编造引文", 是 gold 可信度的唯一机械保证

用法:
  python gold_build.py                 # 全量重建
  python gold_build.py --check         # 只校验, 不写
  python gold_build.py --doc X --zone A
"""
from __future__ import print_function

import argparse
import collections
import glob
import io
import json
import os
import re
import sys
import time
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
ANNOT = os.path.join(HERE, "annot")
EVAL = os.path.join(WT, "coordination", "eval")
GOLD = os.path.join(EVAL, "eval16_gold.json")
COUNTS = os.path.join(EVAL, "eval16_gold_counts.json")
CSV = os.path.join(HERE, "sample.csv")
ZPATH = {"A": "out", "B": os.path.join("zones", "zone_b", "out")}

CLASSES = ("标题", "作者", "机构", "期刊", "出版年", "卷", "期", "页码",
           "关键词", "摘要", "正文", "引文句", "参考文献", "基金", "软件", "数据集")
STATES = ("present", "absent_in_source", "missing", "unknown")
# 值字段 -> presence 键（一个 present 至少要有一个值非空, 否则应判 missing）
VALUE_OF = {
    "标题": ("title",), "作者": ("authors",), "机构": ("affiliations",),
    "期刊": ("journal", "journal_en"), "出版年": ("year",),
    "卷": ("volume",), "期": ("issue",), "页码": ("pages_range",),
    "关键词": ("keywords",), "摘要": ("abstract", "abstract_en"),
    "正文": ("body_excerpt",), "引文句": ("citation_spans",),
    "参考文献": ("references",), "基金": ("funding",),
    "软件": ("software",), "数据集": ("datasets",),
}


# ---------------------------------------------------------------------------
# 字段扁平化 + 类型断言（2026-12-01 整改 stage1）
#
# 背景：标注与仲裁回写两条路径都可能把字段写成「单层包裹 dict」，例如
#   {"citation_spans": [...]}          —— 自包裹
#   {"journal": null, "journal_en": …} —— 跨字段包裹
# 实测 109 处 / 12 类。gold 里带 dict 会让下游按 str/list 取值全部失效。
#
# 规约：**仲裁回写与正常标注走同一个 flatten_doc**，落盘前再跑 assert_types，
#       任何一处类型不符就整体拒绝落盘（0 例外才写文件）。
# ---------------------------------------------------------------------------
KNOWN_FIELDS = ("title", "title_en", "journal", "journal_en", "year",
                "volume", "issue", "pages_range", "keywords", "abstract",
                "abstract_en", "body_excerpt", "citation_spans", "references",
                "funding", "software", "datasets", "authors", "affiliations")

# 每类期望类型（None 一律允许，表示该字段为空）
EXPECT_TYPES = {
    "title": str, "title_en": str,
    "journal": str, "journal_en": str,          # journal 拆 ja/en 两个 str
    "abstract": str, "abstract_en": str,        # 取字符串
    "body_excerpt": str,
    "pages_range": str, "volume": str, "issue": str,
    "year": int,                                 # 取 int
    "authors": list, "affiliations": list, "keywords": list,
    "citation_spans": list, "references": list,
    "funding": list, "software": list, "datasets": list,
}


def flatten_doc(a):
    """把一篇文章的字段拍平成 EXPECT_TYPES 声明的类型。

    返回 (out, fixes)：fixes 是 [(字段, 原类型, 说明)]，用于统计与写 handoff。
    """
    o = dict(a)
    fixes = []
    # ① 解包裹（可能嵌套两层，循环到稳定）
    for _ in range(3):
        changed = False
        for k in list(o.keys()):
            if k.endswith("_normalized"):
                continue
            v = o.get(k)
            if not isinstance(v, dict):
                continue
            inner = {kk: vv for kk, vv in v.items() if kk in KNOWN_FIELDS}
            if not inner:
                continue
            changed = True
            if k in inner:                      # 自包裹：{"citation_spans": [...]}
                o[k] = inner[k]
            else:                               # 包裹里没有自身键 -> 自身为空
                o[k] = None
            for kk, vv in inner.items():        # 内层其余字段展开到顶层
                if kk == k:
                    continue
                if o.get(kk) is None or o.get(kk) == [] or o.get(kk) == "":
                    o[kk] = vv
            fixes.append((k, "dict", "解包裹 -> %s" % ",".join(sorted(inner))))
        if not changed:
            break
    # ② 按期望类型强转
    for k, t in EXPECT_TYPES.items():
        if k not in o:
            continue
        v = o.get(k)
        if v is None:
            if t is list:
                o[k] = []
            continue
        if t is str:
            if not isinstance(v, str):
                o[k] = str(v)
                fixes.append((k, type(v).__name__, "强转 str"))
        elif t is list:
            if isinstance(v, str):
                o[k] = [v]
                fixes.append((k, "str", "单值包成 list"))
            elif isinstance(v, dict):
                cand = next((x for x in v.values() if isinstance(x, (list, tuple))), None)
                o[k] = list(cand) if cand is not None else []
                fixes.append((k, "dict", "取内层 list"))
            elif not isinstance(v, list):
                o[k] = list(v) if isinstance(v, (tuple, set)) else []
                fixes.append((k, type(v).__name__, "强转 list"))
        elif t is int:
            if isinstance(v, str):
                s = v.strip()
                if re.fullmatch(r"\d{4}", s):
                    o[k] = int(s)
                    fixes.append((k, "str", "强转 int"))
                else:
                    o[k] = None
                    fixes.append((k, "str:%s" % s[:12], "非4位数字 -> None"))
            elif isinstance(v, float):
                o[k] = int(v)
                fixes.append((k, "float", "强转 int"))
    return o, fixes


def assert_types(doc):
    """逐字段检查类型，返回违例列表（空 = 通过）。"""
    bad = []
    for k, t in EXPECT_TYPES.items():
        if k not in doc:
            continue
        v = doc[k]
        if v is None:
            continue
        ok = isinstance(v, t) and not (t is int and isinstance(v, bool))
        if not ok:
            bad.append("%s/%s: %s 期望 %s" % (doc.get("doc"), k,
                                              type(v).__name__, t.__name__))
    return bad


def nfkc(s):
    s = unicodedata.normalize("NFKC", s or "")
    return re.sub(r"\s+", "", s)


def norm_value(v):
    if v is None:
        return None
    if isinstance(v, list):
        return [norm_value(x) for x in v if x not in (None, "")]
    if isinstance(v, (int, float)):
        return str(v)
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(v))).strip()


def load(p):
    with io.open(p, encoding="utf-8-sig") as f:
        return json.load(f)


_BLK = {}


def blocks_of(zone, doc):
    """(page, uid) -> 文本; 用于 anchor 校验。"""
    k = (zone, doc)
    if k in _BLK:
        return _BLK[k]
    idx = {}
    ud = os.path.join(WT, ZPATH[zone], doc, "unified")
    if os.path.isdir(ud):
        for fn in os.listdir(ud):
            m = re.match(r"^page_(\d+)\.json$", fn)
            if not m:
                continue
            pno = int(m.group(1))
            try:
                d = load(os.path.join(ud, fn))
            except Exception:
                continue
            for b in (d.get("unified") or []):
                t = b.get("main_text")
                if not t:
                    rs = b.get("readings") or []
                    t = (rs[0].get("text") if rs else "") or ""
                idx[(pno, b.get("uid"))] = t or ""
    _BLK[k] = idx
    return idx


def check_doc(a):
    """返回 (errors, warnings)。"""
    err, warn = [], []
    doc, zone = a.get("doc"), a.get("zone")
    if not doc or zone not in ZPATH:
        return ["缺 doc/zone 或 zone 非法"], warn

    pres = a.get("presence") or {}
    for c in CLASSES:
        if c not in pres:
            err.append("presence 缺键: %s" % c)
        elif pres[c] not in STATES:
            err.append("presence[%s]=%r 不在四态内" % (c, pres[c]))

    ev = a.get("evidence") or {}
    idx = blocks_of(zone, doc)
    n_ev = 0
    for c in CLASSES:
        st = pres.get(c)
        items = ev.get(c) or []
        if st in ("present", "missing"):
            if not items:
                err.append("%s=%s 但无 evidence" % (c, st))
                continue
            # present 至少一条 quote 类, 且值字段不能全空
            if st == "present":
                vals = []
                for k in VALUE_OF.get(c, ()):
                    vals.extend(a.get(k) if isinstance(a.get(k), list) else [a.get(k)])
                if all(v in (None, "", [], {}) for v in vals):
                    if c != "正文":
                        err.append("%s=present 但值全空(应判 missing?)" % c)
        elif st == "absent_in_source":
            kinds = [i.get("kind") for i in items]
            if "counter" not in kinds:
                err.append("%s=absent_in_source 但无 kind=counter 的反证" % c)
            for i in items:
                if i.get("kind") == "counter" and not (i.get("how") or "").strip():
                    warn.append("%s 的反证缺 how 说明" % c)
        elif st == "unknown":
            why = (a.get("notes") or []) + [i.get("why") or "" for i in items]
            if not any((x or "").strip() for x in why):
                err.append("%s=unknown 但未写原因" % c)

        for i in items:
            n_ev += 1
            if "page" not in i or i.get("page") is None:
                err.append("%s evidence 缺 page" % c)
                continue
            if not i.get("uid"):
                err.append("%s evidence 缺 uid" % c)
                continue
            q = (i.get("quote") or "").strip()
            if not q:
                err.append("%s evidence 缺 quote" % c)
                continue
            src = idx.get((int(i["page"]), i["uid"]))
            if src is None:
                err.append("%s evidence 指向不存在的块 p%s:%s" % (c, i["page"], i["uid"]))
            elif nfkc(q) not in nfkc(src):
                err.append("%s evidence quote 在 p%s:%s 里找不到: %r"
                           % (c, i["page"], i["uid"], q[:40]))
    return err, warn


def normalize_fields(a):
    out = dict(a)
    for k in ("title", "title_en", "journal", "journal_en", "pages_range",
              "abstract", "abstract_en", "body_excerpt"):
        if k in out:
            out[k + "_normalized"] = norm_value(out.get(k))
    for k in ("authors", "affiliations", "keywords", "citation_spans",
              "funding", "software", "datasets"):
        if k in out:
            out[k + "_normalized"] = norm_value(out.get(k))
    for k in ("year", "volume", "issue"):
        if k in out:
            out[k + "_normalized"] = norm_value(out.get(k))
    return out


def files():
    r = []
    for z in ("A", "B"):
        d = os.path.join(ANNOT, z)
        if os.path.isdir(d):
            r.extend(sorted(glob.glob(os.path.join(d, "*.json"))))
    return r


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--doc")
    ap.add_argument("--zone", default="A")
    a = ap.parse_args(argv)

    if a.doc:
        p = os.path.join(ANNOT, a.zone, a.doc + ".json")
        if not os.path.isfile(p):
            raise SystemExit("无此标注: %s" % p)
        err, warn = check_doc(load(p))
        for e in err:
            print("ERR  " + e)
        for w in warn:
            print("WARN " + w)
        print("%s: %d 错误 / %d 提醒" % (a.doc, len(err), len(warn)))
        return 1 if err else 0

    rows = list(__import__("csv").DictReader(io.open(CSV, encoding="utf-8")))
    order = {(r["zone"], r["doc"]): i for i, r in enumerate(rows)}
    dt_of = {(r["zone"], r["doc"]): r["document_type"] for r in rows}

    docs, bad, flat_fixes = [], [], collections.Counter()
    for p in files():
        try:
            a1 = load(p)
        except Exception as e:
            bad.append("%s: JSON 坏 (%s)" % (os.path.basename(p), e))
            continue
        err, warn = check_doc(a1)
        if err:
            bad.append("%s: %s" % (a1.get("doc") or os.path.basename(p), "; ".join(err[:3])))
            continue
        flat, fx = flatten_doc(a1)          # ← 正常标注与仲裁回写走同一个 flatten
        for (k, t, why) in fx:
            flat_fixes[k] += 1
        rec = normalize_fields(flat)
        rec.setdefault("document_type", dt_of.get((a1.get("zone"), a1.get("doc"))))
        docs.append(rec)

    docs.sort(key=lambda d: order.get((d.get("zone"), d.get("doc")), 10 ** 9))

    # 类型断言：0 例外才允许落盘
    viol = []
    for d in docs:
        viol.extend(assert_types(d))
    if flat_fixes:
        print("字段扁平化修复 %d 处: %s" % (sum(flat_fixes.values()),
              ", ".join("%s %d" % (k, v) for k, v in flat_fixes.most_common())))
    if viol:
        print("类型断言失败 %d 处, 拒绝落盘:" % len(viol))
        for x in viol[:20]:
            print("  TYPE " + x)
        return 2
    print("类型断言: 0 例外（%d 篇 × %d 字段）" % (len(docs), len(EXPECT_TYPES)))

    cnt = collections.OrderedDict()
    for c in CLASSES:
        st = collections.Counter(d["presence"][c] for d in docs)
        cnt[c] = {"present": st.get("present", 0),
                  "absent_in_source": st.get("absent_in_source", 0),
                  "missing": st.get("missing", 0),
                  "unknown": st.get("unknown", 0),
                  "positive": st.get("present", 0),
                  "short_of_60": max(0, 60 - st.get("present", 0))}

    print("可收 %d 篇 / 拒收 %d 篇" % (len(docs), len(bad)))
    for b in bad[:20]:
        print("  REJECT " + b)
    print("%-8s %8s %8s %8s %8s %6s" % ("类", "present", "absent", "missing", "unknown", "达60"))
    for c in CLASSES:
        v = cnt[c]
        print("%-8s %8d %8d %8d %8d %6s"
              % (c, v["present"], v["absent_in_source"], v["missing"], v["unknown"],
                 "✓" if v["positive"] >= 60 else "-%d" % v["short_of_60"]))

    if a.check:
        return 0 if not bad else 1

    corpus = {"A": sum(1 for r in rows if r["zone"] == "A"),
              "B": sum(1 for r in rows if r["zone"] == "B")}
    gold = {"corpus": "out/ + zones/zone_b/out/ (有 metadata.json 的目录), "
                      "A %d 篇 + B %d 篇" % (corpus["A"], corpus["B"]),
            "note": "16 类实体评估标注集。盲评产出(标注时只读 blind/ 视图与页图, 未看 metadata)。"
                    "presence 四态沿用 qc.py; 每条证据带 page+uid+quote, quote 已过逐字 anchor 校验。"
                    "分层与配额见 tasks/T-20261201-JP-EVAL-GOLD/sample_manifest.json。",
            "pool_size": len(rows) and 1990,
            "sampled": len(rows),
            "annotated": len(docs),
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "docs": docs}
    with io.open(GOLD, "w", encoding="utf-8", newline="\n") as f:
        json.dump(gold, f, ensure_ascii=False, indent=1)
    with io.open(COUNTS, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"task": "T-20261201-JP-EVAL-GOLD",
                   "sampled": len(rows), "annotated": len(docs),
                   "generated_at": gold["generated_at"],
                   "classes": cnt}, f, ensure_ascii=False, indent=1)
    print("\n-> %s" % GOLD)
    print("-> %s" % COUNTS)
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
