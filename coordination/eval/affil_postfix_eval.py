# -*- coding: utf-8 -*-
"""机构「存量值后处理」清洗规则评估（按 WB handoff 的函数级定位：粘连截断类）。

规则（只做确定性清洗，不加内容）：
  A1 去掉英文对照前缀/后缀：`The authors are with `、`Member: `、`Member, `、`(Member)`、`E-mail: …`
  A2 去掉上标序号残留：`*1`、`＊1`、`(1)`、`a.`、`$^{1}$`
  A3 去掉末尾孤立标点与 `同`（「同…」是前一条机构的省略写法，单独一条时无意义）
"""
import io
import json
import os
import re
import sys

ROOT = os.path.abspath(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
import direct_accuracy as da  # noqa: E402

_PREFIX = re.compile(
    u"^(?:The authors are with|The author is with|Authors are with|Member\\s*[:：,]?\\s*|"
    u"\\(Member\\)|Member)\\s*", re.I)
_EMAIL = re.compile(u"\\s*(?:E-?mail|e-mail)\\s*[:：]\\s*\\S+\\s*$", re.I)
_SUP = re.compile(u"(?:\\$?\\s*\\^\\{[^}]{0,6}\\}\\s*\\$?|\\*\\s*\\d{1,2}|[＊*]\\s*\\d{1,2}|"
                  u"\\(\\s*\\d{1,2}\\s*\\)\\s*$|^[a-z]\\.\\s*)")
_TAIL_PUNCT = re.compile(u"[,，、;；:.。・\\s]+$")


def clean_affil(s):
    t = str(s or "").strip()
    if not t:
        return t
    t = _EMAIL.sub("", t)
    t = _PREFIX.sub("", t)
    t = _SUP.sub("", t)
    t = _TAIL_PUNCT.sub("", t)
    t = re.sub(u"^同\\s*", "", t) if len(t) <= 3 else t
    return t.strip()


def clean_list(vals):
    out = []
    for v in (vals or []):
        c = clean_affil(v)
        if c:
            out.append(c)
    seen, res = set(), []
    for x in out:
        k = da.fold(x)
        if k and k not in seen:
            seen.add(k)
            res.append(x)
    return res


def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"), encoding="utf-8"))
    b = a = n = changed = 0
    gained, lost = [], []
    for d in gold.get("docs") or []:
        if (d.get("presence") or {}).get("机构") != "present":
            continue
        gv = d.get("affiliations")
        if not da.els(gv):
            continue
        dd = os.path.join(da.ROOTS[d["zone"]], d["doc"])
        fp = os.path.join(dd, "metadata.json")
        if not os.path.isfile(fp):
            continue
        meta = json.load(io.open(fp, encoding="utf-8"))
        old = da.val(meta, "affiliations") or []
        new = clean_list(old)
        n += 1
        changed += 1 if new != old else 0
        bo, ao = da.same("机构", gv, old), da.same("机构", gv, new)
        b += bo
        a += ao
        if not bo and ao:
            gained.append(d["doc"])
        elif bo and not ao:
            lost.append(d["doc"])
    print("机构: 分母 %d | 正确 %d -> %d | 值有变化 %d 篇" % (n, b, a, changed))
    print("  由错变对 %d: %s" % (len(gained), ", ".join(gained[:10])))
    print("  由对变错 %d: %s" % (len(lost), ", ".join(lost[:10])))


if __name__ == "__main__":
    main()
