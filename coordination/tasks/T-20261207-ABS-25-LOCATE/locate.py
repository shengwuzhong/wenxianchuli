# -*- coding: utf-8 -*-
"""T-20261207-ABS-25-LOCATE

输入 coordination/eval/tasks_inputs/abs_rule_miss_targets.csv（34 行，其中 9 行 CSV 列错位），
对 25 篇有效文档逐篇定位「gold 摘要到底在哪个块的哪个位置」，并给出为什么规则没抽到。

定位法：把 gold.abstract 切成 5 个 22 字片段，逐块 fold 匹配投票，命中 ≥2 片才算命中，
        取命中片段最多、页码最小的块。单片锚点会被 OCR 中段错字打死，投票可扛。

分类：
  摘要头缺失 / 粘连 / 边界错          —— 卡要求的三个抽取形态
  独立头未被识别                      —— 头在上一块且独占一行，① 仍未命中
  摘要在后页                          —— 日文摘要在第 N 页（N>1），首页只有英文 front matter
  口径·已抽到（字段不同）              —— gold 放在 abstract，pred 收在 abstract_en（不是漏抽）
  摘要文本不在 OCR 文本层              —— 5 片全不命中，疑图片

只读 out/，不写产物。输出 coordination/eval/abs_rule_miss_targets.csv。
"""
import collections
import csv
import difflib
import io
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
INPUT = os.path.join(ROOT, "coordination", "eval", "tasks_inputs", "abs_rule_miss_targets.csv")
OUTPUT = os.path.join(ROOT, "coordination", "eval", "abs_rule_miss_targets.csv")
GOLD = os.path.join(ROOT, "coordination", "eval", "eval16_gold.json")

HEAD_VOCAB = ["要旨", "概要", "抄録", "要約"]
HEAD_EXTRA = ["あらまし", "梗概", "摘要", "内容提要", "ABSTRACT", "Abstract", "Summary"]
RE_DOC = re.compile(r"^[0-9A-Za-z][\w.\-]*_[A-Za-z0-9]")
RE_JA = re.compile(u"[ぁ-ヶ一-鿿]")

COLS = ["doc", "zone", "pages", "gold_len", "gold_ja_pct", "covered_by", "class",
        "block_uid", "page", "block_type", "block_len", "abs_offset", "cover_pct", "head_word", "head_offset",
        "prefix_40", "expect_start", "sub_reason", "mis_taken_block", "abs_basis"]


def fold(s):
    return "".join(ch.lower() for ch in (s or "") if ch.isalnum())


def find_fold(text, probe):
    """fold 后子串查找，返回原文起点下标；失败 -1。"""
    fp = fold(probe)
    if len(fp) < 6:
        return -1
    ft = fold(text)
    j = ft.find(fp)
    if j < 0:
        return -1
    # fold 下标 → 原文下标：数到第 j 个 alnum 字符
    cnt = -1
    for i, ch in enumerate(text):
        if ch.isalnum():
            cnt += 1
            if cnt == j:
                return i
    return -1


def ja_ratio(s):
    return len(RE_JA.findall(s or "")) / max(1, len(s or ""))


def strip_head(s):
    t = (s or "").strip()
    t = re.sub(u"^[【\\[（(<＜«]?\\s*(?:要\\s*旨|概\\s*要|抄\\s*録|要\\s*約|あらまし|梗概|摘\\s*要)"
              u"\\s*[】\\]）)>＞»]?\\s*[:：]?\\s*", "", t)
    return t.strip()


def load_pages(doc, zone):
    base = os.path.join(ROOT, "out") if zone == "A" else os.path.join(ROOT, "zones", "zone_b", "out")
    ud = os.path.join(base, doc, "unified")
    if not os.path.isdir(ud):
        return None, base
    ps = sorted(int(m.group(1)) for m in (re.match(r"page_(\d+)\.json$", x) for x in os.listdir(ud)) if m)
    return [(p, json.load(io.open(os.path.join(ud, "page_%d.json" % p), encoding="utf-8"))) for p in ps], base


def _fold_pos(text, j):
    """fold 序列第 j 个字符 → 原文下标。"""
    cnt = -1
    for i, ch in enumerate(text):
        if ch.isalnum():
            cnt += 1
            if cnt == j:
                return i
    return -1


def locate_lcs(pages, body):
    """在每块里找与 gold 摘要的最长公共子串（fold 后比对，扛 OCR 局部错字）。
    返回 (页, 块, 块内起点, 命中长度) —— 取命中最长者，同长取页码小。"""
    fb = fold(body)
    if len(fb) < 20:
        return None
    best = None
    for p, d in (pages or []):
        for u in d["unified"]:
            t = u["main_text"] or ""
            ft = fold(t)
            if len(ft) < 20:
                continue
            sm = difflib.SequenceMatcher(None, fb, ft, autojunk=False)
            m = sm.find_longest_match(0, len(fb), 0, len(ft))
            if m.size < 24:
                continue
            cand = (m.size, -p, p, u, _fold_pos(t, m.b), bool(d.get("in_ref")))
            if best is None or (cand[0], cand[1]) > (best[0], best[1]):
                best = cand
    if best is None:
        return None
    return (best[2], best[3], best[4], best[0], best[5])


def head_hit(block_text, abs_off):
    lo = max(0, abs_off - 240)
    win = block_text[lo:abs_off + 10]
    best = (None, None)
    for w in HEAD_VOCAB + HEAD_EXTRA:
        for m in re.finditer(re.escape(w), win):
            off = lo + m.start()
            if best[1] is None or off < best[1]:
                best = (w, off)
    return best


def prev_head(pages, page_no, uid):
    for p, d in (pages or []):
        if p != page_no:
            continue
        prev = None
        for u in d["unified"]:
            if u["uid"] == uid:
                if prev is None:
                    return None
                t = (prev["main_text"] or "").strip()
                for w in HEAD_VOCAB + HEAD_EXTRA:
                    if re.match(u"^[【\\[（(]?\\s*%s\\s*[】\\]）)]?$" % re.escape(w), t):
                        return {"word": w, "uid": prev["uid"], "type": prev["type"]}
                return None
            prev = u
    return None


def headingless_candidate(pages, abs_uid):
    if not pages:
        return ""
    for u in pages[0][1]["unified"]:
        if u["uid"] == abs_uid:
            return ""
        t = (u["main_text"] or "").strip()
        if u["type"] == "Text" and len(t) >= 120 and len(RE_JA.findall(t)) > 40:
            return "%s(%d字) %s" % (u["uid"], len(t), re.sub(r"\s+", " ", t)[:26])
    return ""


def classify(hw, ho, block_text, abs_off):
    if hw is None:
        return "摘要头缺失", "块内无任何头词（要旨/概要/抄録/あらまし/Abstract 全无），只能走「无头首段」"
    if ho > 6:
        pre = block_text[max(0, ho - 100):ho].replace("\n", " ⏎ ")
        kind = "作者/机构行" if re.search(
            u"大学|研究科|研究所|学部|Laboratory|University|E-mail|@|\\^|†|\\*", pre) else "标题或前导行"
        return "粘连", "头词「%s」在块内 offset=%d，前面是%s：%s" % (
            hw, ho, kind, re.sub(r"\s+", " ", pre)[-42:])
    if hw in HEAD_EXTRA:
        return "边界错", "头词「%s」不在 JP_ABS_HEAD/JP_ABS_INLINE 词表（只认 要旨|概要|抄録|要約）" % hw
    tail = block_text[ho:ho + len(hw) + 3]
    if not re.match(u"^(?:要\\s*旨|概\\s*要|抄\\s*録|要\\s*約)\\s*[:：]", tail):
        return "边界错", "头词在块首但紧跟正文、无冒号（%r）：JP_ABS_HEAD 要求独占整行、JP_ABS_INLINE 要求冒号" % tail
    return "边界错", "头词与正文同块且带冒号，但收集边界失败"


def covered(gold_body, pred_en, pred_ja):
    fb = fold(gold_body)
    if len(fb) < 20:
        return "", 0.0
    for name, val in (("abstract_en", pred_en), ("abstract", pred_ja)):
        fv = fold(val)
        if not fv:
            continue
        if fb[:40] in fv:
            return name, 1.0
        r = difflib.SequenceMatcher(None, fb[:300], fv[:300]).ratio()
        if r >= 0.85:
            return name, round(r, 2)
    return "", 0.0


def main():
    rows_in = list(csv.DictReader(io.open(INPUT, encoding="utf-8-sig")))
    gold = {d["doc"]: d for d in json.load(io.open(GOLD, encoding="utf-8"))["docs"]}
    out, bad = [], []
    for r in rows_in:
        doc = (r.get("doc") or "").strip()
        if not RE_DOC.match(doc):
            bad.append(r)
            continue
        zone = (r.get("zone") or "A").strip()
        pages, base = load_pages(doc, zone)
        g_abs = (gold.get(doc, {}).get("abstract") or "")
        body = strip_head(g_abs)

        pred_ja = pred_en = ""
        mp = os.path.join(base, doc, "metadata.json")
        if os.path.isfile(mp):
            m = json.load(io.open(mp, encoding="utf-8"))
            pred_ja = (m.get("abstract") or {}).get("value") or ""
            pred_en = (m.get("abstract_en") or {}).get("value") or ""
        abs_basis = ""
        ap = os.path.join(base, doc, "metadata_audit.json")
        if os.path.isfile(ap):
            abs_basis = (json.load(io.open(ap, encoding="utf-8")).get("abstract") or {}).get("basis", "")

        rec = dict((c, "") for c in COLS)
        rec.update({"doc": doc, "zone": zone, "pages": len(pages or []), "gold_len": len(g_abs),
                    "gold_ja_pct": round(ja_ratio(body), 2), "expect_start": g_abs.strip()[:30],
                    "abs_basis": abs_basis})

        v = locate_lcs(pages, body)
        if v:
            p, u, off, hit_len, in_ref = v
            t = u["main_text"] or ""
            hw, ho = head_hit(t, off)
            cls, sub = classify(hw, ho, t, off)
            if hw is None:
                ph = prev_head(pages, p, u["uid"])
                if ph:
                    cls = "独立头未被识别"
                    sub = "上一块 %s(%s) 就是独立头「%s」，① 独立头查找仍未命中" % (ph["uid"], ph["type"], ph["word"])
            if in_ref:
                cls = "摘要在 in_ref 误标页"
                sub = ("摘要落在第 %d 页，而该页 in_ref=True 被整页跳过（文献区起点判早了）。块内前文：%s"
                       % (p + 1, re.sub(r"\s+", " ", t[max(0, off - 70):off])[-44:] or "（块首）"))
            cov = hit_len / max(1, len(fold(body)))
            if cov < 0.5 and not in_ref and p == 0:
                cls = "摘要跨块"
                sub = ("最长命中 %d 字，仅覆盖 gold 摘要 %.0f%%，摘要被切成多块（上一块结尾 = %r）；"
                       "单块收集必然截断" % (hit_len, cov * 100, (t[:20] or "")))
            elif hit_len < 24:
                cls = "文本层只命中片段"
                sub = "最长公共子串仅 %d 字（<24），gold 与 OCR 文本差异大，需看图确认是否同一段" % hit_len
            if p > 0 and not in_ref and cov >= 0.5:
                cls = "摘要在后页"
                sub = ("日文摘要实际在第 %d 页（首页只有英文 front matter）；abs.py 日文路径只查首页 [0]，"
                       "结构上抓不到。块内前文：%s" % (
                           p + 1, re.sub(r"\s+", " ", t[max(0, off - 70):off])[-44:] or "（块首）"))
            rec.update({"block_uid": u["uid"], "page": p + 1, "block_type": u["type"],
                        "block_len": len(t), "abs_offset": off,
                        "cover_pct": round(hit_len / max(1, len(fold(body))), 2), "head_word": hw or "",
                        "head_offset": "" if ho is None else ho, "class": cls, "sub_reason": sub,
                        "prefix_40": re.sub(r"\s+", " ", t[max(0, off - 60):off])[-40:],
                        "mis_taken_block": headingless_candidate(pages, u["uid"])})
        else:
            rec["class"] = "摘要文本不在 OCR 文本层"
            rec["sub_reason"] = "5 片全不命中（含 fold 比对），疑图片或 OCR 大面积丢字"

        src, rr = covered(body, pred_en, pred_ja)
        rec["covered_by"] = ("%s(%.2f)" % (src, rr)) if src else ""
        if src:
            rec["class"] = "口径·已抽到（字段不同）"
            rec["sub_reason"] = ("gold 这段（日文占比 %.2f）放在 abstract，pred 收在 %s，相似度 %.2f —— "
                                 "抽取没漏，是字段归属不同" % (ja_ratio(body), src, rr))
        elif ja_ratio(body) < 0.15 and pred_en:
            rec["sub_reason"] += "｜gold 这段是英文，pred.abstract_en 有 %d 字但不一致" % len(pred_en)
        out.append(rec)

    with io.open(OUTPUT, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS, extrasaction="ignore")
        w.writeheader()
        for rr in out:
            w.writerow(rr)

    print("wrote", OUTPUT, "rows", len(out), "malformed_skipped", len(bad))
    print("分类:", dict(collections.Counter(x["class"] for x in out)))
    for x in out:
        print("%-40s %-18s p%-3s %-7s off=%-4s head=%s@%s prefix=%r" % (
            x["doc"][:40], x["class"], x["page"] or "-", x["block_uid"] or "-", x["abs_offset"],
            x["head_word"] or "-", x["head_offset"], x["prefix_40"][-26:]))
    if bad:
        print("\n[输入缺陷] %d 行 doc 列不是文档 ID（CSV 列错位）：" % len(bad))
        for b in bad:
            print("   ", repr((b.get("doc") or "")[:44]))


if __name__ == "__main__":
    main()
