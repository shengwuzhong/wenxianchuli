# -*- coding: utf-8 -*-
"""60 篇双标抽样（种子 20261202）+ 一致率比对 + 仲裁队列。

三种用法:
  python dual_sample.py --pick      # 从 703 篇里抽 60 篇, 出 dual_sheet.csv
  python dual_sample.py --compare   # 比 A/B 两份标注, 算一致率, 写 dual_result.json
                                    #   不一致条目写 adjudication.jsonl
  python dual_sample.py --judge DOC --zone A --field 关键词 --verdict A --reason "…"
                                    # 人工裁决写回 adjudication.jsonl

一致率口径（工单 §4）: 条目 = 16 类 × 60 篇 = 960 条。
  · presence 相同 = 一致
  · presence 都是 present 但值不同 = 不一致（值级分歧，同样要仲裁）
  · 任一侧缺失/未标 = 记 missing, 不算一致也不算不一致（单列 dual_missing）
"""
from __future__ import print_function

import argparse
import collections
import csv
import io
import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CSV = os.path.join(HERE, "sample.csv")
SHEET = os.path.join(HERE, "dual_sheet.csv")
RESULT = os.path.join(HERE, "dual_result.json")
ADJ = os.path.join(HERE, "adjudication.jsonl")
DNA = os.path.join(HERE, "annot")            # A 标 = 主标注（盲评产出复用）
DNB = os.path.join(HERE, "annot_dual", "B")  # B 标 = 独立第二标注

SEED = 20261202
N_DUAL = 60
CLASSES = ("标题", "作者", "机构", "期刊", "出版年", "卷", "期", "页码",
           "关键词", "摘要", "正文", "引文句", "参考文献", "基金", "软件", "数据集")
VALUE_OF = {
    "标题": ("title",), "作者": ("authors",), "机构": ("affiliations",),
    "期刊": ("journal", "journal_en"), "出版年": ("year",),
    "卷": ("volume",), "期": ("issue",), "页码": ("pages_range",),
    "关键词": ("keywords",), "摘要": ("abstract", "abstract_en"),
    "正文": ("body_excerpt",), "引文句": ("citation_spans",),
    "参考文献": ("references",), "基金": ("funding",),
    "软件": ("software",), "数据集": ("datasets",),
}


def nfkc_key(v):
    import re
    import unicodedata
    if isinstance(v, list):
        return tuple(sorted(nfkc_key(x) for x in v))
    if v is None:
        return ""
    s = unicodedata.normalize("NFKC", str(v))
    return re.sub(r"\s+", "", s)


# ---- §4 归一（v2，ANNOTATION.md §4.1~4.3 的代码落地）------------------------
# 长列表：逐条拆、去哨兵、去重、上限 40、比对取短前缀
# 截断文本：取前 600 字、比对取短前缀
# 上标：⁰¹²³… → 0123…，去 ^ { } _，全角括号 → 半角
_LIST_FIELDS = {"参考文献", "引文句", "关键词", "作者", "机构"}
_TEXT_FIELDS = {"摘要", "正文"}
_LIMIT_LIST = 40
_LIMIT_TEXT = 600
_SENTINEL = None


def _sentinel():
    global _SENTINEL
    if _SENTINEL is None:
        import re
        _SENTINEL = re.compile(r"^…\(\+\d+\s*条\)$")
    return _SENTINEL


def norm_sup(s):
    """§4.3 上标归一 + MinerU 行内标签剥离。

    `^{1)}` / `¹）` / `1)` / `<sup>1</sup>` / `<sub>₁</sub>` 一律视为同一形态：
    先去行内标签，再上标数字→普通数字，去 ^ { } _，全角括号→半角，最后 NFKC。
    """
    import re
    import unicodedata
    s = str(s)
    s = re.sub(r"</?(?:sup|sub|b|i|em|strong|span|u|small|big)\b[^>]*>", "", s, flags=re.I)
    s = s.translate({ord(c): ord(d) for c, d in
                     zip(u"⁰¹²³⁴⁵⁶⁷⁸⁹", u"0123456789")})
    for ch in "^_{}":
        s = s.replace(ch, "")
    s = s.replace(u"（", "(").replace(u"）", ")")
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", s))


def _elem(x):
    import json as _j
    if isinstance(x, dict):
        raw = x.get("raw")
        return norm_sup(raw if raw else _j.dumps(x, ensure_ascii=False, sort_keys=True))
    return norm_sup(x)


def norm_list(v):
    if not isinstance(v, list):
        return []
    out, seen = [], set()
    for x in v:
        s = _elem(x)
        if not s or _sentinel().match(s):
            continue
        if s in seen:
            continue
        seen.add(s)
        out.append(s)
    return out[:_LIMIT_LIST]


def norm_text(v):
    import re
    import unicodedata
    if v is None:
        return ""
    s = re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(v)))
    return s[:_LIMIT_TEXT]


def norm_field(c, v):
    if c in _LIST_FIELDS:
        return norm_list(v)
    if c in _TEXT_FIELDS:
        return norm_text(v)
    return nfkc_key(v)


def prefix_eq(a, b):
    """归一后比对：列表按条取短前缀，文本按字符取短前缀；一方空一方非空则不等。"""
    if isinstance(a, list) or isinstance(b, list):
        la = a if isinstance(a, list) else []
        lb = b if isinstance(b, list) else []
        if not la or not lb:
            return len(la) == len(lb)
        n = min(len(la), len(lb))
        return la[:n] == lb[:n]
    sa, sb = ("" if a is None else str(a)), ("" if b is None else str(b))
    if not sa or not sb:
        return sa == sb
    n = min(len(sa), len(sb))
    return sa[:n] == sb[:n]


def pick():
    rows = list(csv.DictReader(io.open(CSV, encoding="utf-8")))
    rng = random.Random(SEED)
    order = list(range(len(rows)))
    rng.shuffle(order)
    pick_idx = sorted(order[:N_DUAL])
    with io.open(SHEET, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["doc", "zone", "document_type", "分层原因", "A已标", "B已标", "仲裁条数"])
        for i in pick_idx:
            r = rows[i]
            w.writerow([r["doc"], r["zone"], r["document_type"], r["分层原因"], "否", "否", 0])
    print("双标抽 %d 篇 (种子 %d) -> %s" % (len(pick_idx), SEED, SHEET))
    return 0


def load(p):
    with io.open(p, encoding="utf-8-sig") as f:
        return json.load(f)


def compare(write=True):
    """v2 双口径（ANNOTATION.md §7.1）：

      · **状态一致率**（主口径，闸门 ≥90%）：presence 归一后相同即一致；
        两边 present 时值不同只记「值有差」，不扣状态分
      · **严格值级一致率**（供人裁）：presence 相同 **且** 值按 §4 归一后前缀相等

      归一规则见 norm_field / prefix_eq；missing 与任何态互不算一致。
      adjudication.jsonl 保留**全部**「状态不同 + 原值不同」条目（v1 口径下的 238 条），
      每条带 norm_equal 标记，供仲裁按 §4.4 逐条判。
    """
    rows = list(csv.DictReader(io.open(SHEET, encoding="utf-8")))
    status_ok = strict_ok = notag = 0
    n_state = n_value = n_resolved = 0
    adj = []
    per_class = collections.Counter()
    for r in rows:
        doc, zone = r["doc"], r["zone"]
        pa = os.path.join(DNA, zone, doc + ".json")
        pb = os.path.join(DNB, zone, doc + ".json")
        if not (os.path.isfile(pa) and os.path.isfile(pb)):
            notag += len(CLASSES)
            continue
        a, b = load(pa), load(pb)
        for c in CLASSES:
            sa = (a.get("presence") or {}).get(c)
            sb = (b.get("presence") or {}).get(c)
            if sa is None or sb is None:
                notag += 1
                continue
            va = {k: a.get(k) for k in VALUE_OF.get(c, ())}
            vb = {k: b.get(k) for k in VALUE_OF.get(c, ())}
            state_same = (sa == sb) and sa != "missing"
            # 原值是否相等（v1 口径）
            raw_same = all(nfkc_key(va[k]) == nfkc_key(vb[k]) for k in va) if sa == sb == "present" else None
            # 归一后是否相等（v2 口径）
            norm_same = None
            if sa == sb == "present":
                norm_same = all(prefix_eq(norm_field(c, va[k]), norm_field(c, vb[k])) for k in va)
            note = None
            if sa == "missing" or sb == "missing":
                note = u"任一侧 missing：标注失败口径不同，不并入一致"
                n_state += 1
            elif not state_same:
                note = u"状态不同: A=%s / B=%s" % (sa, sb)
                n_state += 1
            elif sa == "present" and not norm_same:
                diff = [k for k in va if not prefix_eq(norm_field(c, va[k]), norm_field(c, vb[k]))]
                note = u"present 但值不同（v2 归一后仍不同）: %s" % ", ".join(diff)
                n_value += 1
            elif sa == "present" and not raw_same:
                diff = [k for k in va if nfkc_key(va[k]) != nfkc_key(vb[k])]
                note = u"v1 值不同、v2 归一后一致（已消解）: %s" % ", ".join(diff)
                n_resolved += 1

            if state_same:
                status_ok += 1
            if state_same and (sa != "present" or norm_same):
                strict_ok += 1

            if note is not None:
                per_class[c] += 1
                adj.append({"doc": doc, "field": c,
                            "annotator_a": {"zone": zone, "presence": sa, "value": va},
                            "annotator_b": {"zone": zone, "presence": sb, "value": vb},
                            "norm_equal": (norm_same if norm_same is not None else None),
                            "verdict": None, "arbiter_note": note})
    total = len(rows) * len(CLASSES) - notag
    s_rate = (status_ok / float(total)) if total else None
    v_rate = (strict_ok / float(total)) if total else None
    out = {"seed": SEED, "n_docs": len(rows), "total": total,
           "status_agree": status_ok, "status_agreement": round(s_rate, 4) if s_rate is not None else None,
           "strict_agree": strict_ok, "strict_agreement": round(v_rate, 4) if v_rate is not None else None,
           "untagged": notag,
           "gate": "status >= 0.90 (v2 主口径)",
           "pass": bool(s_rate is not None and s_rate >= 0.90),
           "breakdown": {"state_diff": n_state, "value_diff_after_norm": n_value,
                         "value_diff_resolved_by_norm": n_resolved,
                         "adjudication_rows": len(adj)},
           "rule": "状态一致=presence 同且非 missing；严格=状态同且值按 §4 归一后前缀相等",
           "disagree_by_class": dict(per_class)}
    if write:
        with io.open(RESULT, "w", encoding="utf-8", newline="\n") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
        with io.open(ADJ, "w", encoding="utf-8", newline="\n") as f:
            for x in adj:
                f.write(json.dumps(x, ensure_ascii=False) + "\n")
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0 if out["pass"] else 1


def judge(doc, zone, field, verdict, reason):
    rec = {"doc": doc, "zone": zone, "field": field,
           "verdict": verdict, "arbiter_note": reason}
    with io.open(ADJ, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print("裁决已记: %s/%s %s -> %s" % (zone, doc, field, verdict))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--pick", action="store_true")
    ap.add_argument("--compare", action="store_true")
    ap.add_argument("--judge", metavar="DOC")
    ap.add_argument("--zone", default="A")
    ap.add_argument("--field")
    ap.add_argument("--verdict")
    ap.add_argument("--reason")
    a = ap.parse_args(argv)
    if a.pick:
        return pick()
    if a.compare:
        return compare()
    if a.judge:
        return judge(a.judge, a.zone, a.field, a.verdict, a.reason)
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
