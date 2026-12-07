# -*- coding: utf-8 -*-
"""T-20261207-GOLDCITE-MISS90

对 coordination/eval/tasks_inputs/goldcite_missing_vs_gold.csv 的 90 条 missing_vs_gold 逐条判定：
  WB 漏收 / gold 抽样遗漏 / 形态差异

判据（按顺序，互斥）：
  A. gold 键是「多编号合并」（如 20,31 / 28，29）：
       - 正文能原样找到合并写法 → WB 漏收
       - 正文里两个编号各自存在  → 形态差异（gold 合并、我拆开）
       - 都没有                  → gold 抽样遗漏
  B. 单编号 / 字符串 / 作者-年：
       - 任一块（含 Table、Footnote、in_ref 页）能找到 → WB 漏收，并记为什么被跳过
       - 找不到：漢数字→形态差异；丸数字→形态差异；作者-年退回姓氏检索；否则抽样遗漏

只读 out/，不写产物。输出 coordination/eval/goldcite_missing_vs_gold.csv。
"""
import collections
import csv
import io
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
INPUT = os.path.join(ROOT, "coordination", "eval", "tasks_inputs", "goldcite_missing_vs_gold.csv")
OUTPUT = os.path.join(ROOT, "coordination", "eval", "goldcite_missing_vs_gold.csv")
MARKERS = os.path.join(ROOT, "coordination", "eval", "gold_cite_complete_30.json")
COLS = ["doc", "zone", "missing_key", "kind", "verdict", "page", "block_uid", "block_type",
        "in_ref", "evidence", "note"]


def fold(s):
    return "".join(ch.lower() for ch in (s or "") if ch.isalnum())


def doc_base(doc):
    for b in (os.path.join(ROOT, "out"), os.path.join(ROOT, "zones", "zone_b", "out")):
        if os.path.isdir(os.path.join(b, doc, "unified")):
            return b
    return None


def load_doc(doc):
    base = doc_base(doc)
    if not base:
        return None
    ud = os.path.join(base, doc, "unified")
    ps = sorted(int(m.group(1)) for m in (re.match(r"page_(\d+)\.json$", x) for x in os.listdir(ud)) if m)
    return [(p, json.load(io.open(os.path.join(ud, "page_%d.json" % p), encoding="utf-8"))) for p in ps]


def num_patterns(n):
    return [
        (r"\[\s*%d\s*\]" % n, "方括号"),
        (u"［\\s*%d\\s*］" % n, "全角方括号"),
        (r"\(\s*%d\s*\)" % n, "圆括号"),
        (u"（\\s*%d\\s*）" % n, "全角圆括号"),
        (r"\^\{\s*%d\s*[\)\}]?" % n, "上标"),
        (u"%d\\s*[\\)）]" % n, "编号)"),
        (u"[、,，]\\s*%d\\s*[、,，\\)）]" % n, "列表内"),
        (r"(?<![\d.])%d(?![\d.])" % n, "裸数字"),
    ]


def find_num(pages, n):
    """返回 (页, 块, 体例, 上下文)。优先非文献页的 Text 块。"""
    best = None
    for p, d in pages:
        inref = bool(d.get("in_ref"))
        for u in d["unified"]:
            t = u["main_text"] or ""
            if not t:
                continue
            for pat, label in num_patterns(n):
                m = re.search(pat, t)
                if not m:
                    continue
                if label == "裸数字":
                    pre = t[max(0, m.start() - 2):m.start()]
                    post = t[m.end():m.end() + 2]
                    if re.search(r"[\dA-Za-z.\u2103\uff05%]", pre) or re.search(
                            u"[\dA-Za-z.\u2103%年月日時分秒倍人件個回度kgmlcm]", post):
                        continue
                ctx = re.sub(r"\s+", " ", t[max(0, m.start() - 30):m.end() + 30])
                score = (1 if inref else 0, 0 if u["type"] == "Text" else 1)
                if best is None or score < best[0]:
                    best = (score, (p, u, label, ctx))
    return best[1] if best else None


def find_str(pages, key):
    fk = fold(key)
    if len(fk) < 4:
        return None
    for pass_inref in (False, True):
        for p, d in pages:
            if bool(d.get("in_ref")) != pass_inref:
                continue
            for u in d["unified"]:
                t = u["main_text"] or ""
                ft = fold(t)
                i = ft.find(fk)
                if i >= 0:
                    ctx = re.sub(r"\s+", " ", t[max(0, i - 30):i + len(key) + 30])
                    return (p, u, "字符串", ctx)
    return None


def refs_stat(doc):
    base = doc_base(doc)
    if not base:
        return 0, 0
    f = os.path.join(base, doc, "metadata.json")
    if not os.path.isfile(f):
        return 0, 0
    m = json.load(io.open(f, encoding="utf-8"))
    refs = m.get("references") or []
    mx = 0
    for r in refs:
        for x in re.findall(r"^\s*(\d{1,3})\s*[\\)．.]", (r.get("raw") or "")[:8]):
            mx = max(mx, int(x))
    return len(refs), mx


def main():
    rows_in = list(csv.DictReader(io.open(INPUT, encoding="utf-8-sig")))
    cache = {}
    out = []
    for r in rows_in:
        doc, zone = r["doc"].strip(), (r["zone"] or "A").strip()
        key = (r["missing_key"] or "").strip()
        if doc not in cache:
            cache[doc] = (load_doc(doc), refs_stat(doc))
        pages, (refs_n, refs_max) = cache[doc]
        rec = dict((c, "") for c in COLS)
        rec.update({"doc": doc, "zone": zone, "missing_key": key})
        if pages is None:
            rec["verdict"] = "文档产物缺失"
            out.append(rec)
            continue

        nums = [int(x) for x in re.findall(r"\d{1,3}", key)]
        is_num = bool(re.fullmatch(r"[\d,\s，]+", key))
        multi = is_num and len(nums) >= 2
        rec["kind"] = "编号" if is_num else ("作者-年" if re.search(r"[A-Za-z]", key) else "其他")
        tail = "｜refs_n=%d refs_max=%d" % (refs_n, refs_max)

        def fill(h, note, verdict="WB 漏收"):
            p, u, _lab, ctx = h
            rec.update({"page": p + 1, "block_uid": u["uid"], "block_type": u["type"],
                        "in_ref": "是" if pages[p][1].get("in_ref") else "否",
                        "evidence": ctx[:80], "verdict": verdict, "note": note})

        if multi:
            hs = find_str(pages, key)
            if hs:
                fill(hs, "gold 把合并引用写成单键 %s，正文原样实存" % key + tail)
            elif all(find_num(pages, n) for n in nums):
                rec["verdict"] = "形态差异"
                rec["note"] = "gold 合并写 %s，正文是分开的两处引用；我按单编号各自收" % key + tail
            else:
                rec["verdict"] = "gold 抽样遗漏"
                rec["note"] = "文本层查不到 %s 中任一编号的引用实例" % key + tail
        else:
            hit = find_num(pages, nums[0]) if (is_num and nums) else find_str(pages, key)
            if hit:
                why = []
                if pages[hit[0]][1].get("in_ref"):
                    why.append("在 in_ref 页（整页被跳过）")
                if hit[1]["type"] not in ("Text", "List-item"):
                    why.append("块类型 %s 不在扫描范围" % hit[1]["type"])
                if hit[2] != "裸数字":
                    why.append("体例 %s" % hit[2])
                if is_num and nums and refs_max and nums[0] > refs_n:
                    why.insert(0, "编号 %d > refs_n=%d（实际最大 %d），被越界过滤" % (
                        nums[0], refs_n, refs_max))
                fill(hit, ("；".join(why) or "体例/边界未覆盖") + tail)
            elif re.search(u"[一二三四五六七八九十〇]", key) and not re.search(r"[A-Za-z]", key):
                rec["verdict"] = "形态差异"
                rec["note"] = "漢数字/和历写法（%s），编号体例之外" % key + tail
            elif re.fullmatch(u"[\u2460-\u24ff\u2776-\u2793]+", key):
                rec["verdict"] = "形态差异"
                rec["note"] = "丸数字体例（%s），编号正则只认阿拉伯数字与全角括号" % key + tail
            elif rec["kind"] == "作者-年":
                surname = re.split(r"[^A-Za-z\-]", key.strip("()（）"))[0]
                sh = find_str(pages, surname) if len(surname) >= 4 else None
                if sh:
                    fill(sh, "姓氏 %s 在文本层，整串未命中（年份/标点被 OCR 打坏）" % surname + tail)
                else:
                    rec["verdict"] = "gold 抽样遗漏"
                    rec["note"] = "文本层查不到该串，也查不到姓氏" + tail
            else:
                rec["verdict"] = "gold 抽样遗漏"
                rec["note"] = "文本层（含 in_ref 页与 Table）查不到该串" + tail
        out.append(rec)

    with io.open(OUTPUT, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS, extrasaction="ignore")
        w.writeheader()
        for x in out:
            w.writerow(x)

    print("wrote", OUTPUT, "rows", len(out))
    print("判定:", dict(collections.Counter(x["verdict"] for x in out)))
    print("漏收原因:", dict(collections.Counter(
        x["note"].split("｜")[0].split("；")[0][:24] for x in out if x["verdict"] == "WB 漏收")))
    for x in out:
        print("%-32s %-9s %-9s p%-3s %-8s %s" % (
            x["doc"][:32], x["missing_key"][:9].ljust(9), x["verdict"], x["page"] or "-",
            x["block_type"][:8], x["note"][:50]))


if __name__ == "__main__":
    main()
