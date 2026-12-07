# -*- coding: utf-8 -*-
"""为交给 WorkBuddy 的 4 个任务生成输入清单（确定性、可复现）。

产出（coordination/eval/tasks_inputs/）：
  cite_extra_targets.csv   引文"多余"归因抽样池（D/E 档）
  gold_cite_30.csv         gold 引文补全的 30 篇抽样（pass/fail 各半）
  abs_missing_86.csv       摘要"没抽到"归因清单
  gui_field_source_samples.csv  6 篇 GUI 来源可视化样例
"""
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
import direct_accuracy as da  # noqa: E402

OUT = os.path.join(ROOT, "coordination", "eval", "tasks_inputs")


def marks(xs):
    num, year = set(), set()
    for x in (xs or []):
        t = x.get("citation_text") if isinstance(x, dict) else x
        for tok in re.split(u"[,，、;；/]", str(t or "")):
            for n in re.findall(r"\d+", tok):
                v = int(n)
                if 1900 <= v <= 2030:
                    year.add(v)
                elif 1 <= v <= 999:
                    num.add(v)
    return num, year


def load(doc, zone):
    base = os.path.join(da.ROOTS[zone], doc)
    mp = os.path.join(base, "metadata.json")
    if not os.path.isfile(mp):
        return None, None, base
    return json.load(io.open(mp, encoding="utf-8")), base, base


def main():
    os.makedirs(OUT, exist_ok=True)
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"), encoding="utf-8"))
    rows_cite, rows_gold, rows_abs = [], [], []
    for d in gold.get("docs") or []:
        doc, zone = d["doc"], d["zone"]
        meta, _base, _ = load(doc, zone)
        if not meta:
            continue
        pres = d.get("presence") or {}
        refs = da.val(meta, "references") or []
        spans = da.val(meta, "citation_spans") or []
        if pres.get("引文句") == "present":
            gn, gy = marks(d.get("citation_spans") or [])
            pn, py = marks(spans)
            G, P = gn | gy, pn | py
            rec = len(G & P) / float(max(1, len(G)))
            extra = sorted(P - G)
            if extra:
                rows_cite.append({"doc": doc, "zone": zone, "refs": len(refs), "spans": len(spans),
                                  "gold_n": len(G), "pred_n": len(P), "recall": round(rec, 3),
                                  "extra_n": len(extra), "extra_sample": " ".join(str(x) for x in extra[:8])})
            ok = (gn == pn and gy == py)
            rows_gold.append({"doc": doc, "zone": zone, "strict_ok": int(ok),
                              "gold_n": len(G), "pred_n": len(P), "recall": round(rec, 3)})
        if pres.get("摘要") == "present" and not (da.val(meta, "abstract") or ""):
            rows_abs.append({"doc": doc, "zone": zone, "gold_abs_len": len(str(d.get("abstract") or "")),
                             "refs": len(refs)})

    # 1) 多余归因池：按 extra 数从多到少，取 92 篇量级（全部写入，抽样由 WB 做）
    rows_cite.sort(key=lambda r: (-r["extra_n"], r["doc"]))
    with io.open(os.path.join(OUT, "cite_extra_targets.csv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("doc,zone,refs,spans,gold_n,pred_n,recall,extra_n,extra_sample\n")
        for r in rows_cite:
            f.write("%s,%s,%d,%d,%d,%d,%s,%d,%s\n" % (
                r["doc"], r["zone"], r["refs"], r["spans"], r["gold_n"], r["pred_n"],
                r["recall"], r["extra_n"], r["extra_sample"]))

    # 2) gold 补全 30 篇：严格 ok 与不 ok 各 15
    okr = [r for r in rows_gold if r["strict_ok"]]
    ng = [r for r in rows_gold if not r["strict_ok"]]
    okr.sort(key=lambda r: r["doc"])
    ng.sort(key=lambda r: r["doc"])
    pick = []
    for i in range(15):
        if i < len(okr):
            pick.append(okr[i * max(1, len(okr) // 15)] if len(okr) >= 15 else okr[i])
        if i < len(ng):
            pick.append(ng[i * max(1, len(ng) // 15)] if len(ng) >= 15 else ng[i])
    seen = set()
    with io.open(os.path.join(OUT, "gold_cite_30.csv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("doc,zone,strict_ok,gold_n,pred_n,recall\n")
        for r in pick:
            if r["doc"] in seen:
                continue
            seen.add(r["doc"])
            f.write("%s,%s,%d,%d,%d,%s\n" % (r["doc"], r["zone"], r["strict_ok"],
                                             r["gold_n"], r["pred_n"], r["recall"]))

    # 3) 摘要缺失
    with io.open(os.path.join(OUT, "abs_missing_86.csv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("doc,zone,gold_abs_len,refs,verdict,citable_rule\n")
        for r in rows_abs:
            f.write("%s,%s,%d,%d,,\n" % (r["doc"], r["zone"], r["gold_abs_len"], r["refs"]))

    # 4) GUI 来源样例（人工指定 + 现存校验）
    samples = [("2025_1", "A", "通巻号: 卷空/期有"),
               ("01218_dncjournal_31_0_31_56", "A", "tongkwan_issue: 卷空/期=31"),
               ("00021_brte_24_1_24_7", "A", "header_bare: 卷 24 来自页眉"),
               ("00011_jacc_51_0_51_0_133", "A", "filename: 卷 51 来自文件名"),
               ("00005_jjsrt_46_4_46_400", "A", "正常: 卷 46/期 4"),
               ("00040_cement_75_1_75_388", "A", "混合: 卷 75(页眉)/期 1(文件名)")]
    with io.open(os.path.join(OUT, "gui_field_source_samples.csv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("doc,zone,expectation,exists\n")
        for doc, zone, exp in samples:
            meta, _b, _ = load(doc, zone)
            f.write("%s,%s,%s,%d\n" % (doc, zone, exp, 1 if meta else 0))

    print("written:", OUT)
    for n in ("cite_extra_targets.csv", "gold_cite_30.csv", "abs_missing_86.csv", "gui_field_source_samples.csv"):
        p = os.path.join(OUT, n)
        print("  %-32s %d 行" % (n, len(io.open(p, encoding="utf-8").read().splitlines()) - 1))


if __name__ == "__main__":
    main()
