# -*- coding: utf-8 -*-
"""T-20261202-JP-VOL-RECALL 第一步：卷/期 FN 逐篇归因。

对 gold presence=present 且 pred 为空的篇，判三类：
  doc-id   文件名里直接带卷/期（如 `00006_jasvet_33_1_33_17` → 33 卷 1 期）
  header   页眉/刊头行里确有该数字，但规则没选中（附命中行）
  absent   来源行里找不到该数字（写反证：列出所有含 Vol/巻/号 的行）
"""
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)

from metapy import issue as I  # noqa: E402


def val(m, k):
    v = m.get(k)
    if isinstance(v, dict):
        return v.get("value")
    return v


def docid_nums(doc):
    """`前缀_33_1_33_17` / `jsvet_33_1_33_17` → [(33,1), ...] 相邻数字对。"""
    nums = re.findall(r"(?<![\d.])(\d{1,4})(?![\d.])", doc)
    return [nums[i:i + 2] for i in range(len(nums) - 1)]


def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"),
                             encoding="utf-8"))
    rows = []
    for d in gold.get("docs") or []:
        cls_hits = []
        zone, doc = d.get("zone"), d.get("doc")
        base = os.path.join(ROOT, "out" if zone == "A" else os.path.join("zones", "zone_b", "out"))
        mp = os.path.join(base, doc, "metadata.json")
        if not os.path.isfile(mp):
            continue
        m = json.load(io.open(mp, encoding="utf-8"))
        pres = d.get("presence") or {}
        for cls, k in (("卷", "volume"), ("期", "issue")):
            if pres.get(cls) != "present" or val(m, k):
                continue
            gv = d.get(k + "_normalized") or d.get(k)
            g = str(gv or "").strip()
            if not g:
                continue
            doc_dir = os.path.join(base, doc)
            pages, pdata, source, _pv = I.collect_source(doc_dir, m)
            vol_lines = [s for s in source
                         if re.search(u"vol|巻|卷|号|no\\.|issue|通巻", s[2], re.I)]
            num_re = re.compile(r"(?<![\d.])" + re.escape(g) + r"(?![\d.])")
            hit_lines = [s for s in vol_lines if num_re.search(s[2])]
            pairs = docid_nums(doc)
            in_docid = any(g == a for a, b in pairs) if cls == "卷" else \
                any(g == b for a, b in pairs)
            why = "doc-id" if (in_docid and not hit_lines) else (
                "header" if hit_lines else ("doc-id+header" if in_docid else "absent"))
            rows.append({"doc": doc, "cls": cls, "gold": g, "why": why,
                         "docid": in_docid, "header_hits": [s[2][:120] for s in hit_lines][:4],
                         "vol_lines": [s[2][:120] for s in vol_lines][:6],
                         "pred_vol": val(m, "volume"), "pred_issue": val(m, "issue")})
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fn_attrib.json")
    with io.open(out, "w", encoding="utf-8") as fh:
        json.dump(rows, fh, ensure_ascii=False, indent=1)
    from collections import Counter
    for cls in ("卷", "期"):
        c = Counter(r["why"] for r in rows if r["cls"] == cls)
        print(cls, dict(c), "total", sum(c.values()))
    # 打印 header 类样例
    for r in rows:
        if r["why"] in ("header", "doc-id+header"):
            print("-", r["doc"], r["cls"], r["gold"], "|", r["header_hits"][:2])
    print("written", out)


if __name__ == "__main__":
    main()
