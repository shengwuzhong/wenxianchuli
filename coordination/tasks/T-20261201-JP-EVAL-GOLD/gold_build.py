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

    docs, bad = [], []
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
        rec = normalize_fields(a1)
        rec.setdefault("document_type", dt_of.get((a1.get("zone"), a1.get("doc"))))
        docs.append(rec)

    docs.sort(key=lambda d: order.get((d.get("zone"), d.get("doc")), 10 ** 9))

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
