# -*- coding: utf-8 -*-
"""引文 gold v2：LLM 取证（T-20261211-GOLD-CITE-V2）。

规则扫描出 950 个候选里混着公式号 `(12)`、小数 `t(19.32)`、型号 `Mode3`，精度不够。
改为 LLM 读全文、只认「文内引用标记」（上标编号 / 作者-年），并且每个标记必须配一段
**原文逐字引文**；程序用引文在全文里定位、核对标号是否出现在引文里。

产物：coordination/eval/gold_cite_v2/llm_<doc>.json（逐篇可复核，可断点续跑）
用法：python llm_cite_gold.py --start 0 --limit 40
"""
import argparse
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
import direct_accuracy as da  # noqa: E402

GOLD = os.path.join(ROOT, "coordination", "eval", "eval16_gold.json")
OUTDIR = os.path.join(ROOT, "coordination", "eval", "gold_cite_v2")
PROMPT_SYS = "你是学术文献的引文标注员。只输出 JSON。"
PROMPT_TPL = """下面是一篇日文/英文学术论文的正文全文（OCR 文本）。

请找出文中**引用参考文献的标记**，也就是指向文末文献表的编号或作者-年，例如
上标 `1)` `2,3)` `12)`、方括号 `[4]`、括号 `(5)`、或 `(Tanaka 2004)`。

要求：
- 每条给 `mark`（纯数字/逗号列表，或作者-年字符串）与 `quote`（**原文中连续出现**的 15–60 字，
  必须包含该标记本身，用来定位）；
- 只收真正的文献引用；不要收公式号（如 `(12)` 在公式后）、图/表号、单位量值、型号、页码、年份本身；
- 同一标记只报一次（重复引用没关系）；
- 最多 30 条；只输出 JSON 数组：{{"marks": [{{"mark": "3", "quote": "…^{{3)}}…"}}]}}

文本：
{body}
"""


def doc_text(dd, limit=14000):
    ud = os.path.join(dd, "unified")
    if not os.path.isdir(ud):
        return ""
    parts = []
    for n in sorted([x for x in os.listdir(ud) if re.match(r"page_\d+\.json$", x)],
                    key=lambda x: int(re.findall(r"\d+", x)[0])):
        try:
            j = json.load(io.open(os.path.join(ud, n), encoding="utf-8"))
        except Exception:
            continue
        for u in j.get("unified") or []:
            t = (u.get("main_text") or "").strip()
            if t:
                parts.append(t)
    return "\n".join(parts)[:limit]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", type=int, default=0)
    ap.add_argument("--limit", type=int, default=40)
    ap.add_argument("--docs", default="")
    a = ap.parse_args()
    import ner_lite  # noqa: E402
    cfg = json.load(io.open(os.path.join(ROOT, "channels.json"), encoding="utf-8")).get("llm") or {}
    if not (os.environ.get("KCI_ZJLAB_KEY") or os.environ.get("KCI_LLM_KEY")):
        fp = os.path.join(ROOT, ".zjlab.key")
        if os.path.isfile(fp):
            os.environ["KCI_ZJLAB_KEY"] = io.open(fp, encoding="utf-8").read().strip()
    model = ner_lite.make_model(cfg)
    os.makedirs(OUTDIR, exist_ok=True)
    gold = json.load(io.open(GOLD, encoding="utf-8"))
    pri = []
    for d in gold.get("docs") or []:
        if (d.get("presence") or {}).get("引文句") != "present":
            continue
        if not da.els(d.get("citation_spans")):
            continue
        dd = os.path.join(da.ROOTS[d["zone"]], d["doc"])
        if not os.path.isdir(os.path.join(dd, "unified")):
            continue
        fp = os.path.join(OUTDIR, d["doc"] + ".json")
        if os.path.isfile(fp):
            continue
        gn, gy = da.cite_marks(da.els(d.get("citation_spans")))
        g = gn | gy
        try:
            m = json.load(io.open(os.path.join(dd, "metadata.json"), encoding="utf-8"))
        except Exception:
            m = None
        pn, py = da.cite_marks(da.val(m, "citation_spans") if m else None)
        extra = len((pn | py) - g)
        pri.append((extra, d))
    pri.sort(key=lambda x: -x[0])
    docs = [d for _e, d in pri]
    if a.docs:
        want = set(x.strip() for x in a.docs.split(","))
        docs = [d for d in docs if d["doc"] in want]
    docs = docs[a.start:a.start + a.limit]
    print("本批 %d 篇" % len(docs))
    ok = fail = 0
    for d in docs:
        dd = os.path.join(da.ROOTS[d["zone"]], d["doc"])
        txt = doc_text(dd)
        if len(txt) < 400:
            continue
        raw = None
        for _body in (txt, txt[:7000], txt[:4000]):
            try:
                raw = model(PROMPT_TPL.format(body=_body))
                break
            except Exception as ex:
                err = str(ex)[:50]
        if raw is None:
            print("  LLM 失败 %s: %s" % (d["doc"], err))
            fail += 1
            continue
        m = re.search(r"\[.*\]", raw or "", re.S)
        if not m:
            fail += 1
            continue
        try:
            items = json.loads(m.group(0))
        except Exception:
            fail += 1
            continue
        acc, rej = [], []
        for it in items if isinstance(items, list) else []:
            mk = str((it or {}).get("mark") or "").strip()
            q = str((it or {}).get("quote") or "").strip()
            if not mk or len(q) < 8:
                continue
            if q not in txt:
                rej.append({"mark": mk, "quote": q, "why": "quote_not_found"})
                continue
            nums = re.findall(r"\d{1,3}", mk)
            if nums and not all(n in q for n in nums):
                rej.append({"mark": mk, "quote": q, "why": "mark_not_in_quote"})
                continue
            acc.append({"mark": mk, "quote": q})
        rec = {"doc": d["doc"], "zone": d["zone"], "model": getattr(model, "model_name", None),
               "gold": da.els(d.get("citation_spans")), "accepted": acc, "rejected": rej}
        with io.open(os.path.join(OUTDIR, d["doc"] + ".json"), "w", encoding="utf-8",
                     newline="\n") as f:
            json.dump(rec, f, ensure_ascii=False, indent=1)
        ok += 1
        if ok % 10 == 0:
            print("  ... %d/%d" % (ok, len(docs)), flush=True)
    print("完成 %d, 失败 %d" % (ok, fail))


if __name__ == "__main__":
    main()
