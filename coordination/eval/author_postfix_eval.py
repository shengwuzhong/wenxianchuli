# -*- coding: utf-8 -*-
"""作者/机构「存量值后处理」规则：先只评估，不改数据。

背景：存量 authors/affiliations 不是一次 front_doc 的产物，而是 front + 多次字段级修补
（T-20261130-JP-AUTHORS、T-20261201-JP-AUTHORS-FIX、T-20261202-JP-AUTHOR-VALUE 等）。
因此改进只能以后处理方式做，并在 gold 上直接对比「处理前/处理后」。

规则：
  R1 全角/半角逗号或顿号连接的多个 CJK 姓名要切开（`羽田野 健，菊池 拓男Takeshi…`）
  R2 逐字空格的 CJK 姓名先合并（`藤 田 哲 也` -> `藤田哲也`）
  R3 去掉姓名后的括号机构/职称/学位尾巴（`（法政大学）`、`主任研究員`）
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

_CJK = u"ぁ-ゖァ-ヶ一-鿿々"
_RE_CJK_NAME = re.compile(u"^[%s]{1,6}(?:[\\s　][%s]{1,6})?$" % (_CJK, _CJK))
_RE_SPLIT_SEP = re.compile(u"[，,、;；]")
_RE_ROLE_TAIL = re.compile(
    u"(?:[（(][^）)]{0,40}[）)])|(?:\\s*(?:主任研究員|研究員|教授|准教授|講師|助教|技師|"
    u"工学修士|修士|博士|正会員|学生会員|非会員)\\s*)$")
_RE_LATIN_TAIL = re.compile(u"[A-Za-z][A-Za-z .]{4,}$")


def _merge_spaced_chars(s):
    """R2: `藤 田 哲 也` -> `藤田哲也`（全部是 1 字 CJK 片段时才合并）。"""
    parts = [p for p in re.split(u"[\\s　]+", s.strip()) if p]
    if len(parts) >= 3 and all(len(p) == 1 and re.match(u"[%s]" % _CJK, p) for p in parts):
        return u"".join(parts)
    return s


def fix_author(name):
    n = _merge_spaced_chars(str(name or "").strip())
    n = _RE_ROLE_TAIL.sub("", n).strip()
    return n


def split_authors(authors):
    out = []
    for a in (authors or []):
        s = _merge_spaced_chars(str(a or "").strip())
        # R3: 去括号机构与职称尾巴
        s = _RE_ROLE_TAIL.sub("", s).strip()
        # R1: 全角逗号/顿号连接的多姓名
        parts = [p.strip() for p in _RE_SPLIT_SEP.split(s) if p.strip()]
        if len(parts) > 1:
            for p in parts:
                p = _RE_LATIN_TAIL.sub("", p).strip()   # `菊池 拓男Takeshi Hadano and…` 去拉丁尾
                p = _RE_ROLE_TAIL.sub("", p).strip()
                if p:
                    out.append(p)
        elif s:
            out.append(s)
    # 去重、去空
    seen, res = set(), []
    for x in out:
        k = da.fold(x)
        if k and k not in seen:
            seen.add(k)
            res.append(x)
    return res


def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"), encoding="utf-8"))
    stat = {"作者": [0, 0, 0, 0], "机构": [0, 0, 0, 0]}   # before_ok, after_ok, n, changed
    gained, lost = [], []
    for d in gold.get("docs") or []:
        pres = d.get("presence") or {}
        dd = os.path.join(da.ROOTS[d["zone"]], d["doc"])
        fp = os.path.join(dd, "metadata.json")
        if not os.path.isfile(fp) or pres.get("作者") != "present":
            continue
        meta = json.load(io.open(fp, encoding="utf-8"))
        gv = d.get("authors")
        if not da.els(gv):
            continue
        old = da.val(meta, "authors") or []
        new = split_authors(old)
        st = stat["作者"]
        st[2] += 1
        st[3] += 1 if new != old else 0
        bo, ao = da.same("作者", gv, old), da.same("作者", gv, new)
        st[0] += bo
        st[1] += ao
        if not bo and ao:
            gained.append(d["doc"])
        elif bo and not ao:
            lost.append(d["doc"])
    b, a, n, ch = stat["作者"]
    print("作者: 分母 %d | 正确 %d -> %d | 值有变化 %d 篇" % (n, b, a, ch))
    print("  由错变对 %d: %s" % (len(gained), ", ".join(gained[:10])))
    print("  由对变错 %d: %s" % (len(lost), ", ".join(lost[:10])))


if __name__ == "__main__":
    main()
