# -*- coding: utf-8 -*-
"""ENT-FP: 在内存里复现「当前规则重跑后」的实体记录，评估候选守卫的 P/R 净影响。

不写 out/。规则侧直接调用 metapy.entity 的抽取函数，LLM 侧读现有产物里的 llm 记录，
合并口径与 entity_doc 一致（_merge_records + _dedup）。
"""
import io
import json
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
sys.path.insert(0, ROOT)

import metapy.entity as E  # noqa: E402

GOLD = os.path.join(ROOT, "coordination", "eval", "eval16_gold.json")
OUT = os.path.join(ROOT, "coordination", "tasks", "T-20261202-JP-ENT-FP")
CLASSES = (("基金", "funding", "funding"), ("软件", "software", "software"),
           ("数据集", "datasets", "dataset"))


def _L(p):
    with io.open(p, encoding="utf-8-sig") as fh:
        return json.load(fh)


def zone_root(z):
    return os.path.join(ROOT, "out" if z == "A" else os.path.join("zones", "zone_b", "out"))


def doc_records(doc, z):
    """复现 entity_doc 的合并结果（不写盘）。"""
    root = zone_root(z)
    if not os.path.isdir(os.path.join(root, doc, "unified")):
        return None
    blocks = E.load_body_blocks(doc, root, types=E.CONTENT_TYPES | {"Caption"})
    fblocks = E.load_body_blocks(doc, root, include_ref=True)
    ds_blocks = E.load_body_blocks(doc, root, types=E.CONTENT_TYPES | {"Caption", "Table"})
    funding = E._dedup(E._extract_funding(fblocks))
    software = E._dedup(E._extract_software(blocks))
    datasets = E._dedup(E._extract_datasets(ds_blocks))
    product_fp, audit_fp = E.entity_product_paths(doc, root, None)
    llm_records = []
    if os.path.isfile(product_fp):
        try:
            prod = _L(product_fp)
            llm_records = [r for r in prod.get("records") or []
                           if "llm" in (r.get("sources") or [r.get("source") or ""])]
        except Exception:
            llm_records = []
    recs = E._merge_records(E._rule_records((funding, software, datasets)), llm_records)
    meta = _L(os.path.join(root, doc, "metadata.json"))
    uidmap = {}
    for b in fblocks:
        uidmap[b["uid"]] = (b["text"], b["page"], bool(b.get("in_ref")))
    for b in ds_blocks:
        uidmap.setdefault(b["uid"], (b["text"], b["page"], bool(b.get("in_ref"))))
    recs, dropped = E._prune_false_positives(recs, uidmap, E._ref_uid_set(meta))
    return recs, uidmap, dropped


def locs(rec):
    out = []
    for loc in rec.get("locations") or []:
        for seg in loc.get("segments") or []:
            out.append((seg.get("uid"), seg.get("page"), seg.get("slice") or ""))
    return out


def contexts(rec, uidmap):
    out = []
    for uid, page, sl in locs(rec):
        t, pg, ref = uidmap.get(uid, ("", page, False))
        if not t:
            continue
        i = t.find(sl) if sl else -1
        if i < 0 and rec.get("name_model"):
            i = t.find(rec["name_model"])
        if i < 0:
            continue
        n = len(sl) or len(rec.get("name_model") or "")
        starts = [x for x in (t.rfind("。", 0, i), t.rfind(". ", 0, i)) if x >= 0]
        s = max(starts) if starts else -1
        ends = [x for x in (t.find("。", i + n), t.find(". ", i + n)) if x >= 0]
        e = min(ends) if ends else len(t)
        out.append({"uid": uid, "page": pg, "in_ref": ref, "slice": t[i:i + n],
                    "sent": t[s + 1:e + 1], "block": t})
    return out


# ---------------- 候选守卫 ----------------

YEAR_ONLY = re.compile(r"^[\s\(（\[【]*((?:19|20)\d{2})(?:[.\-/年]\d{1,2})?\s*[\)）\]】]*$")
PAREN_ONLY = re.compile(r"^[\(（\[【]([^\(\)（）\[\]【】]{1,24})[\)）\]】]$")
REF_SECTION = re.compile(u"^(?:参考文献|引用文献|References|REFERENCES|文献)$")


def g1_form(name):
    """裸年份 / 纯括号残片（ASCII 缩写或年份）。"""
    n = (name or "").strip()
    if not n:
        return "空名"
    if YEAR_ONLY.match(n):
        return "裸年份"
    m = PAREN_ONLY.match(n)
    if m:
        inner = m.group(1).strip()
        if YEAR_ONLY.match(inner):
            return "括号年份"
        if re.fullmatch(r"[A-Za-z][A-Za-z0-9\-\.]{0,14}", inner):
            return "括号缩写"
        if re.fullmatch(u"[A-Za-z0-9\-\.&/ ]{1,24}", inner):
            return "括号残片"
    return None


def g2_ref_only(ctxs):
    """所有命中都在参考文献页。"""
    if not ctxs:
        return None
    if all(c["in_ref"] for c in ctxs):
        return "只在文献页"
    return None


ACK_WORDS = re.compile(u"助成|研究助成|支援|研究費|補助金|交付|grant|funded|supported|"
                       u"謝辞|謝意|付記|Acknowledg", re.I)
PROG_WORDS = re.compile(u"会場|日程|プログラム|講演者|講演会|募集|申込|締切|参加費|"
                        u"スポンサー|座長|セッション|Day\\s*\\d", re.I)
MENTION = re.compile(u"によると|という|と呼ばれ|を振り返|を知る|の後半|に着手|"
                     u"以前から|かつて|歴史|当時", re.I)


def g4_non_ack(name, ctxs):
    """非致谢语境：命中句没有资助/致谢词，且所在块像会议日程/募集/机构头。"""
    if not ctxs:
        return None
    for c in ctxs:
        if ACK_WORDS.search(c["sent"]):
            return None
        if not c["in_ref"] and not (PROG_WORDS.search(c["block"]) or
                                    (len(c["block"]) < 200 and re.search(u"大学|研究所|大学院", c["block"]))):
            return None
    if any(PROG_WORDS.search(c["block"]) for c in ctxs):
        return "会议日程/募集"
    return "无致谢语境"


LAT = re.compile(r"^[A-Za-z][A-Za-z0-9\-\.&/]*$")


def g3_collision(name, ctxs):
    """名称碰撞：拉丁名不是独立词 / 相邻词表明是别的概念。"""
    n = (name or "").strip()
    if not LAT.match(n):
        return None
    for c in ctxs:
        sl = c["slice"] or n
        i = c["block"].find(sl)
        if i >= 0:
            pre = c["block"][max(0, i - 2):i]
            post = c["block"][i + len(sl):i + len(sl) + 2]
            if re.search(r"[A-Za-z]", pre) or re.search(r"[A-Za-z]", post):
                return "非独立词"
    if len(n) <= 2:
        if any(not re.search(u"使用|用い|利用|ver|version|ソフト|コード|パッケージ|解析", c["sent"], re.I)
               for c in ctxs):
            return "短名无使用语境"
    for c in ctxs:
        seg = c["block"][max(0, c["block"].find(c["slice"] or n) - 20):
                         c["block"].find(c["slice"] or n) + 40]
        if re.search(r"Ena/\s*$", c["block"][:max(0, c["block"].find(c["slice"] or n))]) and n.upper() == "VASP":
            return "蛋白家族"
        if n.lower() == "gaussian" and re.search(u"^\s*(?:noise|distribution|process|kernel|model|"
                                                 u"mixture|blur|broaden|filter|function|beam|"
                                                 u"shape|profile|statistics|random)",
                                                 c["block"][c["block"].find(sl) + len(sl):], re.I):
            return "统计术语"
        if re.search(u"(?:Scale|Index|Score|Test|Criteria|Assessment|Society)\s*\(\s*" + re.escape(n), seg, re.I):
            return "缩写其他概念"
    return None


GUARDS = (("g1", g1_form), ("g2", g2_ref_only), ("g3", g3_collision), ("g4", g4_non_ack))


def evaluate(rows, keep_fn, tag):
    """文档级判定: 该篇该类只要还有一条记录存活就算 pred 正例（与 16 类口径一致）。"""
    alive = {}
    for row in rows:
        alive.setdefault((row["doc"], row["cls"]), False)
        if keep_fn(row):
            alive[(row["doc"], row["cls"])] = True
    st = {}
    for cls, _, _ in CLASSES:
        st[cls] = {"tp": 0, "fp": 0, "fn": 0}
    gold_of = dict(GOLD_PRES)
    for (doc, cls), g in gold_of.items():
        if g == "present":
            if alive.get((doc, cls)):
                st[cls]["tp"] += 1
            else:
                st[cls]["fn"] += 1
        elif g == "absent_in_source":
            if alive.get((doc, cls)):
                st[cls]["fp"] += 1
    out = {}
    for cls, s in st.items():
        tp, fp, fn = s["tp"], s["fp"], s["fn"]
        p = 100.0 * tp / (tp + fp) if tp + fp else 0
        r = 100.0 * tp / (tp + fn) if tp + fn else 0
        out[cls] = (round(p, 1), round(r, 1), tp, fp, fn)
    print("%-22s" % tag, "  ".join("%s P%.1f R%.1f (%d/%d/%d)" % (c, *out[c]) for c in out))
    return out


DROPPED = {}
GOLD_PRES = {}


def _load_gold_pres():
    g = _L(GOLD)
    for d in g["docs"]:
        for cls, _, _ in CLASSES:
            v = (d.get("presence") or {}).get(cls)
            if v is not None:
                GOLD_PRES[(d["doc"], cls)] = v


def main():
    _load_gold_pres()
    gold = _L(GOLD)
    rows = []
    cache = os.path.join(OUT, "_recs_cache.json")
    for d in gold["docs"]:
        pres = d.get("presence") or {}
        doc, z = d["doc"], d["zone"]
        if not any(pres.get(c) for c, _, _ in CLASSES):
            continue
        got = doc_records(doc, z)
        if not got:
            continue
        recs, uidmap, dropped = got
        for k, v in dropped.items():
            DROPPED[k] = DROPPED.get(k, 0) + v
        for cls, field, kind in CLASSES:
            if pres.get(cls) is None:
                continue
            for rec in recs:
                if rec.get("kind") != kind:
                    continue
                ctxs = contexts(rec, uidmap)
                rows.append({"cls": cls, "doc": doc, "zone": z, "gold": pres[cls],
                             "name": rec.get("name_model") or "",
                             "sources": rec.get("sources") or [],
                             "ctxs": ctxs, "idx": len(rows)})
    json.dump(rows, io.open(cache, "w", encoding="utf-8"), ensure_ascii=False)
    print("rows", len(rows))
    print("prune reasons:", dict(sorted(DROPPED.items(), key=lambda kv: -kv[1])))

    evaluate(rows, lambda r: True, "baseline(no guard)")
    for gname, fn in GUARDS:
        def keep(r, fn=fn):
            if fn is g1_form:
                return not fn(r["name"])
            if fn is g2_ref_only:
                return not fn(r["ctxs"])
            return not fn(r["name"], r["ctxs"])
        evaluate(rows, keep, "only " + gname)
        # 明细
        reasons = {}
        for r in rows:
            if fn is g1_form:
                why = fn(r["name"])
            elif fn is g2_ref_only:
                why = fn(r["ctxs"])
            else:
                why = fn(r["name"], r["ctxs"])
            if why:
                reasons.setdefault((r["cls"], r["gold"], why), []).append(r["doc"] + "|" + r["name"][:30])
        for k in sorted(reasons):
            print("    %s/%s/%s: %d %s" % (k[0], k[1], k[2], len(set(reasons[k])), sorted(set(reasons[k]))[:4]))


if __name__ == "__main__":
    main()
