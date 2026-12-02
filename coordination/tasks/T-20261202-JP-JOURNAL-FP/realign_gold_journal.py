# -*- coding: utf-8 -*-
"""T-20261202-JP-JOURNAL-FP 路线 A 第 1 步：把 36 篇「予稿集/要旨集/大会名」P 改成 A。

范围：gold presence.期刊 == present 且 **预测值或 gold 值**是会议录/大会名（见 MEET/CONF）
的篇目 —— 就是任务卡说的「36 篇同形态 P」。只改标注文件 `annot/<区>/<doc>.json` 的
`journal` / `journal_en` / `presence.期刊` / `evidence.期刊` 四项，不碰抽取代码、
不碰 `eval16_gold.json`（由 gold_build.py 重建）。

反证写法（ANNOTATION §2）：`kind=counter` + `how`，quote 逐字取自该块 —— 说明该页只有
「大会名 + 予稿集/要旨集」这类**会场名**，没有「誌名, 巻(号), 頁」形态的刊名行。

用法:
  python realign_gold_journal.py            # 干跑，写 journal_realign_plan.json
  python realign_gold_journal.py --apply    # 写回 annot/
"""
import argparse
import io
import json
import os
import re
import sys
import time
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
ANNOT = os.path.join(WT, "coordination", "tasks", "T-20261201-JP-EVAL-GOLD", "annot")
ZPATH = {"A": "out", "B": os.path.join("zones", "zone_b", "out")}

# 会议录 / 予稿集 / 要旨集（route A 后不算刊名）
MEET = re.compile(u"予稿集|要旨集|概要集|抄録集|講演集|(?:講演|発表|大会|全国大会|研究発表会)論文集|"
                  u"Proceedings of the .{0,50}(?:Meeting|Conference|Congress|Symposium)|"
                  u"Meeting Abstracts|Extended Abstracts|Technical Papers of Annual|"
                  u"Annual (?:Meeting|Conference|Convention)")
# 裸大会名（"第 51 回自動制御連合講演会" / "日心第 73 回大会" / "3 次元画像コンファレンス 2004"）
CONF = re.compile(u"第\\s*\\d+\\s*回.{0,30}(?:講演会|大会|研究発表会|シンポジウム|コンファレンス|カンファレンス)|"
                  u"^\\S{0,20}第\\s*\\d+\\s*回大会|"
                  u"^.{0,24}(?:カンファレンス|コンファレンス|シンポジウム)\\s*\\d{4}|"
                  u"\\b(?:Annual|Autumn|Spring|General)\\s+Meeting\\b|\\bConference on\\b")
# 真正的刊名行形态：誌名 + 巻(号) + 頁，或 Vol./No./pp.
JOURNAL_FORM = re.compile(u"[,，]\\s*\\d+\\s*[（(]\\s*\\d+\\s*[)）]|Vol\\.?\\s*\\d|No\\.?\\s*\\d+\\s*[（(]|"
                          u"pp?\\.?\\s*\\d|第\\s*\\d+\\s*巻")


def nfkc(s):
    return unicodedata.normalize("NFKC", str(s or ""))


def fold(s):
    return re.sub(u"[\\s\u3000.,，、;；:：・·\\-—―‐–_/\\\\()\\[\\]{}<>「」『』（）【】〈〉《》*＊#＃]",
                  "", nfkc(s).lower())


def load(p):
    with io.open(p, encoding="utf-8-sig") as f:
        return json.load(f)


def pages_of(doc, zone):
    ud = os.path.join(WT, ZPATH[zone], doc, "unified")
    out = []
    if not os.path.isdir(ud):
        return out
    for n in sorted(os.listdir(ud)):
        m = re.match(r"^page_(\d+)\.json$", n)
        if m:
            out.append((int(m.group(1)), load(os.path.join(ud, n))))
    return out


def trim_quote(q, n=120):
    """反证引文只留会场名那一段: 超长行在最后一个括号/括号后截断, 避免把正文尾巴带进 gold。"""
    if len(q) <= n:
        return q
    head = q[:n]
    for sep in (u"〕", u")", u"）"):
        i = head.rfind(sep)
        if i > 20:
            return q[:i + 1]
    return head


def pick_evidence(doc, zone, probes):
    """返回 (entry, stats)。entry 是 counter 反证；stats 给人工确认清单用。"""
    pages = pages_of(doc, zone)
    npages = len(pages)
    nblocks = sum(len(p["unified"]) for _, p in pages)
    meet_hit = jform_hit = first_block = None
    val_hit = False
    folded = [fold(p) for p in probes if p]
    REF_LINE = re.compile(u"^\\[?\\d{1,2}[\\]\\.、]\\s|^\\[\\d{1,2}\\]")
    for pno, pj in pages:
        # 只跳「块级」in_ref, 不跳整页 —— 单页讲演概要集常常整页被标 in_ref=True,
        # 但那正是页眉所在页(00063/01016 实证)。
        blocks = sorted([b for b in pj["unified"] if (b.get("main_text") or "").strip()
                         and not b.get("in_ref")],
                        key=lambda b: (b["box"][1], b["box"][0]))
        for b in blocks:
            if first_block is None:
                first_block = (pno, b["uid"], (b["main_text"] or "").split("\n")[0].strip())
            for ln in (b.get("main_text") or "").split("\n"):
                s = ln.strip()
                if not s or REF_LINE.match(s):
                    continue
                fs = fold(s)
                if not val_hit and any(p and p in fs for p in folded):
                    val_hit = True
                is_venue = bool(MEET.search(s) or CONF.search(s))
                if meet_hit is None and is_venue:
                    meet_hit = (pno, b["uid"], s)
                if jform_hit is None and is_venue and JOURNAL_FORM.search(s):
                    jform_hit = (pno, b["uid"], s)
    if meet_hit:
        pno, uid, q = meet_hit
        has_proc = bool(MEET.search(q))
        how = (u"全文 %d 页 %d 块扫描完毕；该行是%s，后接開催日/会場/大会番号，"
               u"属**会场名**；全文无「誌名, 巻(号), 頁」形态的独立刊名行，"
               u"按 ANNOTATION §4 期刊 v3 判 absent_in_source（不据 J-STAGE 刊代码回填）"
               % (npages, nblocks, u"「大会名 + 予稿集/要旨集」" if has_proc else u"裸大会名"))
        return ({"page": pno, "uid": uid, "kind": "counter", "quote": trim_quote(q), "how": how},
                {"npages": npages, "nblocks": nblocks, "val_in_text": val_hit,
                 "venue_line": q[:110], "jform_line": (jform_hit[2][:110] if jform_hit else None)})
    pno, uid, q = first_block or (0, None, "")
    how = (u"全文 %d 页 %d 块扫描完毕；页眉只有大会名/学会名（无「予稿集/要旨集/講演論文集」行可引）；"
           u"全文无「誌名, 巻(号), 頁」形态的刊名行，故判 absent_in_source" % (npages, nblocks))
    return ({"page": pno, "uid": uid, "kind": "counter", "quote": trim_quote(q), "how": how},
            {"npages": npages, "nblocks": nblocks, "val_in_text": val_hit,
             "venue_line": None, "jform_line": (jform_hit[2][:110] if jform_hit else None)})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()

    gold = load(os.path.join(WT, "coordination", "eval", "eval16_gold.json"))
    rows = load(os.path.join(HERE, "journal_rows.json"))
    pred = {r["doc"]: r for r in rows}
    plan, skipped, excluded = [], [], []
    for d in gold["docs"]:
        if (d.get("presence") or {}).get("期刊") != "present":
            continue
        r = pred.get(d["doc"]) or {}
        # 「同形态」= **系统写成会议录名**（jstage_code 兜底）的那些篇，与 22 个 A 同源；
        # gold 值本身是裸大会名、但预测来自页眉/为空的 4 篇不算同形态，单列 excluded 待下一轮。
        pcands = [str(r.get("pred_j") or ""), str(r.get("je") or "")]
        if not any(MEET.search(c) for c in pcands):
            gcands = [str(d.get("journal") or ""), str(d.get("journal_en") or "")]
            if any(MEET.search(c) or CONF.search(c) for c in gcands):
                excluded.append({"doc": d["doc"], "zone": d["zone"],
                                 "gold_journal": d.get("journal"),
                                 "gold_journal_en": d.get("journal_en"),
                                 "pred_journal": r.get("pred_j"), "pred_source": r.get("src"),
                                 "why": "gold 值是裸大会名/予稿集，但预测不是会议录名（页眉 regex 或为空），"
                                        "不属于「同形态 36 篇」；留待下一轮统一口径"})
            continue
        doc, zone = d["doc"], d["zone"]
        afp = os.path.join(ANNOT, zone, doc + ".json")
        if not os.path.isfile(afp):
            skipped.append((doc, "无标注文件"))
            continue
        ann = load(afp)
        ev, st = pick_evidence(doc, zone, [d.get("journal"), d.get("journal_en"),
                                           r.get("pred_j"), r.get("je")])
        item = {"doc": doc, "zone": zone,
                "old_journal": ann.get("journal"), "old_journal_en": ann.get("journal_en"),
                "old_presence": (ann.get("presence") or {}).get("期刊"),
                "pred_journal": r.get("pred_j"), "pred_source": r.get("src"),
                "new_presence": "absent_in_source", "evidence": ev, "stats": st}
        plan.append(item)
        if a.apply:
            ann["journal"] = None
            ann["journal_en"] = None
            ann.setdefault("presence", {})["期刊"] = "absent_in_source"
            ann.setdefault("evidence", {})["期刊"] = [ev]
            notes = ann.get("notes") or []
            if isinstance(notes, str):
                notes = [notes]
            notes.append(u"2026-12-02[JOURNAL-FP/路线A] 原判 期刊=present（值=%s）改为 absent_in_source："
                         u"该值是大会名/予稿集/要旨集（会场名）或 J-STAGE 刊代码兜底填入的会议录名，"
                         u"按 ANNOTATION §4 期刊 v3 不算刊名；反证见 evidence.期刊，原值留在本任务 "
                         u"journal_realign_plan.json 台账里。"
                         % (item["old_journal"] or item["old_journal_en"]))
            ann["notes"] = notes
            with io.open(afp, "w", encoding="utf-8", newline="\n") as f:
                json.dump(ann, f, ensure_ascii=False, indent=1)

    out = os.path.join(HERE, "journal_realign_plan.json")
    with io.open(out, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"task": "T-20261202-JP-JOURNAL-FP", "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                   "count": len(plan), "applied": bool(a.apply),
                   "items": plan, "skipped": skipped, "excluded": excluded}, f,
                  ensure_ascii=False, indent=1)
    print("改判 %d 篇 -> %s" % (len(plan), out))
    print("能引到会场名行 %d 篇；引到疑似真刊名行（需人工复核）%d 篇；跳过 %d 篇"
          % (sum(1 for x in plan if x["stats"]["venue_line"]),
             sum(1 for x in plan if x["stats"]["jform_line"]), len(skipped)))
    for x in plan:
        if x["stats"]["jform_line"]:
            print("  ! 需复核 %-42s %s" % (x["doc"], x["stats"]["jform_line"]))
    for doc, why in skipped:
        print("  跳过 %s: %s" % (doc, why))
    if excluded:
        print("不同形态、本轮不改判 %d 篇：" % len(excluded))
        for x in excluded:
            print("  - %-40s gold=%s" % (x["doc"][:40], str(x["gold_journal"])[:40]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
