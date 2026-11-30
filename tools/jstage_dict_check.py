# -*- coding: utf-8 -*-
"""用 J-STAGE 官方字典核对存量 metadata 的 journal 字段。

回答三个问题:
  1. 现在 journal 为空的篇, 有多少能被代码字典补上(覆盖率);
  2. 已有 journal 的篇, 与官方刊名是否一致(一致率 / 分歧清单);
  3. 哪些代码在字典里查不到(剩余缺口)。

只读, 不改任何 metadata。`--csv` 落一份逐篇明细供人工抽查。
"""
import argparse
import csv
import json
import os
import re
import sys
import unicodedata
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DICT_PATH = os.path.join(ROOT, "metapy", "data", "jstage_journals.json")
CODE_OK = re.compile(r"^[a-z][a-z0-9.]{1,40}$")


def norm(s):
    """比对用归一: NFKC + 去空白/标点 + 小写。'Ｆｉｎｅｘ' 与 'Finex' 视为相同。"""
    s = unicodedata.normalize("NFKC", str(s or "")).lower()
    s = re.sub(r"[\s\u3000·・.,:;:()\[\]{}<>「」『』、。\-_/|]+", "", s)
    return s


def value_of(f):
    if isinstance(f, dict):
        return f.get("value")
    return f


def _is_subseq(small, big):
    """small 的字符是否按序出现在 big 里(缩写判据: 日消誌 ⊂ 日本消化器病学会雑誌)。"""
    it = iter(big)
    return all(ch in it for ch in small)


def abbrev_like(cur, ja, en):
    """页眉受版面所限只印缩写, 这不算抽错。

    判据: 归一后的现值与官方名做「子序列」比较 ——
    日消誌 ⊂ 日本消化器病学会雑誌、circj ⊂ circulationjournal、
    chempharmbull ⊂ chemicalpharmaceuticalbulletin。子序列而非前缀,
    因为缩写会跳过中间词(Circ **J** / Chem. **Pharm.** Bull.)。
    """
    c = norm(cur)
    if len(c) < 2:
        return False
    for src in (norm(ja), norm(en)):
        if not src or len(c) >= len(src):
            continue
        if _is_subseq(c, src):
            return True
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dict", default=DICT_PATH)
    ap.add_argument("--root", default=ROOT, help="语料根目录(默认本仓库)")
    ap.add_argument("--zone", choices=("A", "B"))
    ap.add_argument("--csv")
    ap.add_argument("--limit-samples", type=int, default=25)
    args = ap.parse_args()

    with open(args.dict, encoding="utf-8") as f:
        jd = json.load(f)

    roots = [("A", os.path.join(args.root, "out")),
             ("B", os.path.join(args.root, "zones", "zone_b", "out"))]
    if args.zone:
        roots = [r for r in roots if r[0] == args.zone]

    rows = []
    for zid, d in roots:
        if not os.path.isdir(d):
            continue
        for name in sorted(os.listdir(d)):
            mp = os.path.join(d, name, "metadata.json")
            if not os.path.isfile(mp):
                continue
            parts = name.split("_")
            code = parts[1] if len(parts) >= 3 and CODE_OK.match(parts[1]) else ""
            try:
                with open(mp, encoding="utf-8") as f:
                    m = json.load(f)
            except ValueError:
                continue
            cur = value_of(m.get("journal")) or ""
            cur_en = value_of(m.get("journal_en")) or ""
            ent = jd.get(code) or {}
            ja, en = ent.get("ja", ""), ent.get("en", "")
            if not cur:
                status = "fill" if (ja or en) else "still_empty"
            elif not (ja or en):
                status = "no_dict"
            else:
                n_cur, n_ja, n_en = norm(cur), norm(ja), norm(en)
                if n_cur and (n_cur == n_ja or n_cur == n_en):
                    status = "agree"
                elif n_cur and n_ja and (n_cur in n_ja or n_ja in n_cur):
                    status = "agree_partial"
                elif cur_en and (norm(cur_en) == n_en or norm(cur_en) == n_ja):
                    status = "agree_via_en"
                elif abbrev_like(cur, ja, en):
                    status = "abbrev"
                else:
                    status = "disagree"
            rows.append({"zone": zid, "doc": name, "code": code, "status": status,
                         "cur": cur, "cur_en": cur_en, "ja": ja, "en": en})

    c = Counter(r["status"] for r in rows)
    total = len(rows)
    print("篇数 %d | 空刊名 %d | 有刊名 %d"
          % (total, sum(1 for r in rows if not r["cur"]),
             sum(1 for r in rows if r["cur"])))
    print("代码字典条目 %d" % len(jd))
    print("状态: " + "  ".join("%s=%d" % (k, c[k]) for k in
                              ("fill", "agree", "agree_partial", "agree_via_en",
                               "abbrev", "disagree", "no_dict", "still_empty")))
    empty = sum(1 for r in rows if not r["cur"])
    if empty:
        print("空刊名可补 %d/%d (%.1f%%)"
              % (c["fill"], empty, 100.0 * c["fill"] / empty))
    have = total - empty
    if have:
        ok = c["agree"] + c["agree_via_en"]
        print("有刊名一致 %d/%d (%.1f%%), 部分一致 %d, 页眉缩写 %d, 真分歧 %d"
              % (ok, have, 100.0 * ok / have, c["agree_partial"],
                 c["abbrev"], c["disagree"]))

    codes = Counter(r["code"] for r in rows if r["code"])
    miss = sorted(k for k in codes if k not in jd)
    print("语料代码 %d 个, 字典缺 %d 个, 涉及 %d 篇"
          % (len(codes), len(miss), sum(codes[k] for k in miss)))
    print("缺代码样本: " + ", ".join("%s(%d)" % (k, codes[k]) for k in miss[:15]))

    for st in ("disagree", "no_dict"):
        got = [r for r in rows if r["status"] == st]
        if got:
            print("\n[%s] %d 篇, 前 %d:" % (st, len(got), args.limit_samples))
            for r in got[:args.limit_samples]:
                print("  %-46s %-14s 现=%-22s 官ja=%-22s 官en=%s"
                      % (r["doc"][:46], r["code"], r["cur"][:22], r["ja"][:22], r["en"][:30]))

    if args.csv:
        with open(args.csv, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["zone", "doc", "code", "status",
                                              "cur", "cur_en", "ja", "en"])
            w.writeheader()
            w.writerows(rows)
        print("\n明细 -> %s" % args.csv)
    return 0


if __name__ == "__main__":
    sys.exit(main())
