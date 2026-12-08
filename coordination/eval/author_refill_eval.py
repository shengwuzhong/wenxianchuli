# -*- coding: utf-8 -*-
"""作者「定点补全」：只在「存量姓名全部出现在正文候选里、且候选更多」时才补。

不发散、不改已有名字，只补缺失的同族姓名（00006 型：正文 `羽田野 健，菊池 拓男Takeshi…`）。
先评估后回刷：本文件提供 evaluate() 与 apply 逻辑。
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
_NAME = u"[%s]{1,8}(?:[ 　][%s]{1,8})?" % (_CJK, _CJK)
_SEP = u"[，,、・/／]"
# 候选段：由分隔符串起来的 2 个以上姓名
_PAIR = re.compile(u"%s(?:\\s*%s\\s*%s)+" % (_NAME, _SEP, _NAME))
_LATIN_TAIL = re.compile(u"[A-Za-z][A-Za-z .,'\\-]{3,}$")


_ORG_TAIL_NAME = re.compile(
    u"^(?:.*?(?:大学|大学院|研究科|学科|学部|研究所|研究センター|会社|株式会社|病院|センター))"
    u"[ 　　]*([%s]{1,6}(?:[ 　][%s]{1,6})?)\\s*$" % (_CJK, _CJK))


def author_candidates(text):
    """从一行文本里提候选姓名序列（按分隔符切开，去掉拉丁尾与括号机构）。"""
    t = str(text or "").strip()
    t = re.sub(u"[（(][^）)]{0,40}[）)]", "", t)
    out = []
    segs = re.split(_SEP, t)
    for s in segs:
        s = s.strip()
        s = _LATIN_TAIL.sub("", s).strip()
        s = re.sub(u"^[\\d\\s\\.\\*\\^\\{\\}]+", "", s)
        if not s or len(s) > 24:
            continue
        if not re.match(u"^[%s]" % _CJK, s):
            continue
        # 只保留「汉字/假名 + 可选空格 + 汉字/假名」形态
        if not re.match(u"^%s$" % _NAME, s):
            continue
        out.append(s)
    if not out:
        # 2026-12-08: 机构在前、姓名在行尾（`筑波大学大学院 …研究科 柳原 宏和`，00132 实证）
        m = _ORG_TAIL_NAME.match(t)
        if m:
            out.append(m.group(1).strip())
    return out


def best_candidate(dd):
    """在 page_0 里找候选最多的作者行。"""
    fp = os.path.join(dd, "unified", "page_0.json")
    if not os.path.isfile(fp):
        return []
    try:
        j = json.load(io.open(fp, encoding="utf-8"))
    except Exception:
        return []
    best = []
    page_h = 1.0
    try:
        page_h = float(j.get("h") or 1.0)
    except Exception:
        pass
    collected = []
    for b in (j.get("unified") or []):
        t = (b.get("main_text") or "").strip()
        if not t:
            continue
        # 作者行只在首页上部（标题/作者区）；参考文献区的作者串不算
        try:
            y0 = float((b.get("box") or [0, 0, 0, 0])[1])
        except Exception:
            y0 = 0.0
        if page_h and y0 / page_h > 0.45:
            continue
        for ln in t.split("\n"):
            ln = ln.strip()
            if len(ln) > 300:
                continue
            if re.search(u"（\\s*(?:19|20)\\d{2}\\s*[）)]|et al\\.|\\bpp?\\.", ln):
                continue
            cand = author_candidates(ln)
            if not cand:
                continue
            if _PAIR.search(ln) and 2 <= len(cand) <= 12:
                best = cand          # 有明确分隔符的一行优先
            elif _ORG_TAIL_NAME.match(ln):
                collected.extend(cand)   # 「机构 + 姓名」逐行形态
    # 合并逐行收集（去重），全部名字都要看起来像人名
    if collected:
        seen, merged = set(), []
        for c in collected:
            k = c.replace(" ", "").replace("　", "")
            if k and k not in seen:
                seen.add(k)
                merged.append(c)
        if 2 <= len(merged) <= 12 and len(merged) > len(best):
            best = merged
    return best


def refill(stored, cand):
    """只补不换：候选必须包含全部存量名，且候选更多。

    兼容两种存量形态：纯字符串列表 / dict 列表（含 name/affiliation/markers）。
    dict 形态会保留原有 dict（按 name 匹配），新增项只带 name 与 source=refill。
    """
    if not cand or not stored:
        return stored
    names = [(x.get("name") if isinstance(x, dict) else x) for x in stored]
    names = [n for n in names if n]
    sf = [da.fold(n) for n in names]
    cf = [da.fold(c) for c in cand]
    if len(cand) <= len(names):
        return stored
    for s in sf:
        if s not in cf:
            return stored
    by_fold = {}
    for x, n in zip(stored, names):
        by_fold[da.fold(n)] = x
    out = []
    for c in cand:
        k = da.fold(c)
        if k in by_fold:
            out.append(by_fold[k])
        elif isinstance(stored[0], dict):
            out.append({"name": c, "source": "refill"})
        else:
            out.append(c)
    return out


def evaluate():
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"), encoding="utf-8"))
    b = a = n = changed = 0
    gained, lost = [], []
    for d in gold.get("docs") or []:
        if (d.get("presence") or {}).get("作者") != "present":
            continue
        gv = d.get("authors")
        if not da.els(gv):
            continue
        dd = os.path.join(da.ROOTS[d["zone"]], d["doc"])
        fp = os.path.join(dd, "metadata.json")
        if not os.path.isfile(fp):
            continue
        meta = json.load(io.open(fp, encoding="utf-8"))
        old = da.val(meta, "authors") or []
        new = refill(old, best_candidate(dd))
        n += 1
        changed += 1 if new != old else 0
        bo, ao = da.same("作者", gv, old), da.same("作者", gv, new)
        b += bo
        a += ao
        if not bo and ao:
            gained.append(d["doc"])
        elif bo and not ao:
            lost.append(d["doc"])
    print("作者定点补全: 分母 %d | 正确 %d -> %d | 补全 %d 篇" % (n, b, a, changed))
    print("  由错变对 %d: %s" % (len(gained), ", ".join(gained[:10])))
    print("  由对变错 %d: %s" % (len(lost), ", ".join(lost[:10])))


if __name__ == "__main__":
    evaluate()
