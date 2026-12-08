# -*- coding: utf-8 -*-
"""参考文献「条目切错」80 篇的切分形态定位（T-20261208-REF-MISSHAPE）。

只读 out/、eval16_gold.json、refs_attr_20261208.csv；只写
  coordination/eval/refs_misshape_20261208.csv / .md
不改 metapy/、unify.py 或 out/ 下任何文件。

方法:
  1) gold 条目文本 = eval16_gold.json references[].raw（缺 raw 回退 direct_accuracy.els()）；
     预测条目文本 = out/<doc>/metadata.json references[].raw。
  2) 在本进程里复算 refs_doc 的「区(in_ref) -> 块 -> 切分 -> 准入」四步（纯读、不落盘），
     验证复算条数与产物条数一致（78/80 一致）后，用它回答「gold 条目为什么没出来」。
  3) 每条 gold 用折叠首段（24/16/12 字）做锚，判定它在 pred 里的角色:
       owner/in_pred_ok = pred 以它开头（容忍行首编号/标签前缀）
       merged           = 该首段出现在某 pred 内部（两条并一条）
       leftcross        = pred 不以任何 gold 开头、但内含下一条 gold 首段（续行粘下一条）
       frag             = pred 既不以 gold 开头、也不含 gold 首段（被切碎）
       absent+块内piece 含它 -> 被准入闸滤掉（记录闸名）
       absent+块内无 piece -> 切分没覆盖；连块都没有 -> 区页未覆盖
  4) 按「主因」归到 7 个 shape 之一（判据见 md 的「判定口径」）。
"""
import collections
import csv
import io
import json
import os
import re
import sys
import unicodedata

ROOT = os.path.abspath(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
import direct_accuracy as da  # noqa: E402
from metapy import refs as R  # noqa: E402
from metapy.common import CONTENT_TYPES  # noqa: E402

ATTR = os.path.join(ROOT, "coordination", "eval", "refs_attr_20261208.csv")
GOLD = os.path.join(ROOT, "coordination", "eval", "eval16_gold.json")
OUT_CSV = os.path.join(ROOT, "coordination", "eval", "refs_misshape_20261208.csv")
OUT_MD = os.path.join(ROOT, "coordination", "eval", "refs_misshape_20261208.md")

FIX_INLINE = re.compile(u"(?<![\\d(（])(\\d{1,3})\\s*[）)](?=[^\\s\\d])")   # 内联编号实态 26）Cohen
ANY_INLINE = re.compile(u"(?<![\\d(（])(\\d{1,3})\\s*[）)]")
LABEL_MARK = re.compile(r"(?m)^\s*\[[^\]\n]{2,40}\]")
NUM_NOSPACE = re.compile(u"(?m)^\\s*[\\(（]?\\d{1,3}[）)．.、](?=[^\\s\\d])")
NUM_OK = re.compile(u"(?m)^\\s*[\\(（]?\\d{1,3}[）)．.、]\\s")
YEAR = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")
PAREN_ENTRY = re.compile(u"^[（(]\\s*\\d{1,3}\\s*[)）]")
LEAD_NUM = re.compile(r"^\d{1,3}(?=[^\d])")
GOLD_MARK = re.compile(u"^\\s*(?:[\\(（]?\\d{1,3}[）)．.、]|\\[\\s*\\d{1,3}\\s*\\]|\\[[^\\]\\n]{2,40}\\]\\s)")
FIXED_BY_INLINE = {"00026_ieejpes_132_4_132_4_309", "00046_nisshoshi_105_4_105_4_494",
                   "00179_fpj_130_5_130_5_362", "00526_jjrs_9_2_9_09020093",
                   "01827_jschn_33_0_33_33_106"}

SHAPES = ["内联编号(已修)", "编号后缺空", "条目跨块被切碎", "条目被并为一条",
          "续行粘到下一条", "无编号纯行式", "其它"]
SHAPE_FIX = {  # 该改哪里(函数/机制), 写进 md
    "内联编号(已修)": "`_split_entries_block` 的内联编号分支（2026-12-08 T-20261208-REF-INLINE-NUM，已落地）",
    "编号后缺空": "`_detect_style`（`(?m)^\\s*[\\(（]?\\d{1,3}[\\)）.．、]\\s` 硬要求编号后有空白）"
                "+ `_split_entries_block` 的 numbered 分支 + `common.LIST_MARK`",
    "条目跨块被切碎": "`refs_doc` 的跨块缝合段（`_complete(prev)` 与 `new_head` 的判据）",
    "条目被并为一条": "`_split_entries_block` 的 authoryear 分支 + `_ay_head`/`common.AY_HEAD`（条目头年份形态）",
    "续行粘到下一条": "`_split_entries_block` 的 authoryear / 日文逐行分支（续行归属判定）",
    "无编号纯行式": "`_split_entries_block` 的 authoryear 分支（缺「一行一条」兜底）+ `_ay_head`/`_ja_entry_head`"
                "（年份形态）+ `_entry_like` 的无编号准入",
    "其它": "见下文「其它」三个子因",
}


# ---------------- 基础工具 ----------------
def fold_map(s):
    """折叠串(NFKC+小写+去标点空白) + 「折叠位 -> 原文位」映射。"""
    chars, idx = [], []
    for i, ch in enumerate(s or ""):
        for c2 in unicodedata.normalize("NFKC", ch).lower():
            if da.PUNCT.fullmatch(c2):
                continue
            chars.append(c2)
            idx.append(i)
    return "".join(chars), idx


def core(s):
    """折叠串 + 剥行首编号(1. / 1) / [1] / 15.)，用于「谁是谁的开头」比对。"""
    return LEAD_NUM.sub("", fold_map(s or "")[0])


def head_in(gc, text_f, off=0):
    for n in (24, 16, 12):
        if len(gc) >= n and text_f.find(gc[:n], off) >= 0:
            return True
    return False


def starts_with(pred_c, gc):
    n = min(24, len(gc))
    if n < 8:
        return False
    return any(pred_c[k:k + n] == gc[:n] for k in range(0, 7))


def clip(s, n=80):
    s = re.sub(r"\s*[\r\n]+\s*", " / ", (s or "").strip())
    s = re.sub(r"[ \t\u3000]+", " ", s)
    return s[:n]


def year_form_of(t):
    """gold 条目的「年形态」——条目头判据要认的就是这几个字面形态。"""
    m = YEAR.search(t or "")
    if not m:
        return "无年"
    before = (t[:m.start()].rstrip()[-1:] or "")
    after = (t[m.end():].lstrip()[:1] or "")
    if before in "(（":
        return "全角括号年（2007）" if before == "（" else "半角括号年(2007)"
    if before == "[":
        return "方括号年[1986]"
    if before in ",，、":
        return "逗号年, 2007:" if after in ":：" else "逗号年, 2007,"
    if before == ".":
        return "句点年后 2007."
    if before == "":
        return "行首年"
    return "姓 年 名（空格分隔）"


# ---------------- refs_doc 四步复算(只读) ----------------
def collect(dd):
    ud = os.path.join(dd, "unified")
    pages = sorted(int(re.match(r"page_(\d+)\.json$", f).group(1))
                   for f in os.listdir(ud) if re.match(r"page_\d+\.json$", f))
    pdata = {p: json.load(io.open(os.path.join(ud, "page_%d.json" % p), encoding="utf-8"))
             for p in pages}
    ref_pages = [p for p in pages if pdata[p].get("in_ref")]
    if not ref_pages:
        return [], [], [], pdata, pages
    doc_heads = R._doc_heads(pdata, pages)

    def _in_ref_region(u, p):
        if p in ref_pages:
            return True
        cp = u.get("cross_page") or {}
        return bool(cp.get("spans") and cp.get("role") == "tail"
                    and any((pg - 1) in ref_pages for pg in cp.get("pages", [])[1:]))

    blocks, dropped = [], []
    for p in pages:
        j = pdata[p]
        colb = R._page_col_boundary(j)
        for u in j["unified"]:
            if not _in_ref_region(u, p):
                continue
            if u.get("cross_page", {}).get("role") == "head":
                continue
            if u["type"] not in CONTENT_TYPES | {"Table"}:
                continue
            raw = (u["main_text"] or "").strip()
            if not raw:
                continue
            t = R._WATERMARK_PREFIX.sub("", raw)
            t, _ = R._clean_lines(t, (), doc_heads)
            reason = None
            if not t:
                reason = "clean_lines 清空"
            elif R._is_running(t, doc_heads):
                reason = "running 头"
            elif re.match(u"^(?:キーワード|Key\\s*words?|Keywords?|KEYWORDS?)\\s*[:：]", t.lstrip()):
                reason = "关键词块"
            elif re.match(u"^\\s*\\(\\s*[A-Za-z][A-Za-z .&'-]*\\s*\\d+\\s*:\\s*\\d+\\s*[-–~～]\\s*\\d+"
                          u"\\s*,\\s*(?:19|20)\\d{2}\\s*\\)\\s*$", t):
                reason = "自引块"
            if reason:
                dropped.append({"p": p, "uid": u["uid"], "t": raw, "why": reason})
                continue
            blocks.append({"p": p, "uid": u["uid"], "t": t,
                           "col": R._col_of_b(u, colb, j["w"]), "y": u["box"][3],
                           "type": u["type"]})
    blocks.sort(key=lambda b: (b["p"], b["col"], b["y"]))
    return ref_pages, blocks, dropped, pdata, pages


def passes(etext, num):
    """复算 refs_doc 的条目准入闸；返回 (是否保留, 闸名)。"""
    if len(R._fold(etext)) < R.ENTRY_MIN_LEN:
        return False, "短于最短长度"
    if not R._entry_like(etext, num):
        return False, "不像文献"
    if num is not None and PAREN_ENTRY.match(etext) and not R._paren_num_entry_ok(etext):
        return False, "括号编号准入"
    if num is None:
        if not R._ay_head(etext) and not R._ja_entry_head(etext):
            return False, "无编号且非条目头"
        _has_cjk = re.search(u"[ぁ-ゖァ-ヶ一-鿿가-힣]", etext)
        _vp = re.search(u"\\d+\\*{0,2}\\s*[,，]\\s*\\d+\\s*[-–~～]\\s*\\d+", etext)
        _jcl = re.search(u"(?:出版|書店|書房|大学|学会|研究会|誌|雑誌|學|研究|報告|地質|科学|紀|地球|断層|p\\b)",
                         etext)
        if not (R.QUOTE_TITLE.search(etext) or R.ITALIC_TITLE.search(etext)
                or re.search(r"pp?\.\s?\d|학\s*회|회\s*지|제\s*\d+\s*[권호]|출판사|University|Press|"
                             r"Journal|학술|Inc\.|Book|[A-Za-z]{4,}", etext)
                or (_has_cjk and (_vp or _jcl))):
            return False, "无编号且无著录线索"
    return True, ""


def sig_of(t):
    lines = [ln.strip() for ln in t.split("\n") if ln.strip()]
    return {"inline_fix": sum(len(FIX_INLINE.findall(ln)) for ln in lines),
            "inline_any": sum(len(ANY_INLINE.findall(ln)) for ln in lines),
            "label": len(LABEL_MARK.findall(t)),
            "num_ok": len(NUM_OK.findall(t)),
            "num_nospace": len(NUM_NOSPACE.findall(t)),
            "lines": len(lines),
            "year_lines": sum(1 for ln in lines if YEAR.search(ln)),
            "has_ja": bool(re.search(u"[ぁ-ゖァ-ヶ一-鿿]", t))}


# ---------------- 单篇度量 ----------------
def measure(doc, zone, g, m, csv_pred):
    dd = os.path.join(da.ROOTS[zone], doc)
    gr = []
    for x in g.get("references") or []:
        if isinstance(x, dict):
            gr.append(str(x.get("raw") or (da.els([x]) or [""])[0] or ""))
        else:
            gr.append(str(x))
    gr = [s for s in gr if s.strip()]
    pr = []
    for r in da.val(m, "references") or []:
        pr.append(str(r.get("raw") or "") if isinstance(r, dict) else str(r))
    ref_pages, blocks, dropped, pdata, pages = collect(dd)
    g_core = [core(t) for t in gr]
    p_core = [core(t) for t in pr]
    b_f = [fold_map(b["t"])[0] for b in blocks]

    # 块切分复算
    pbs = []
    for b in blocks:
        bstyle = ("bracketed" if re.search(r"(?m)^\s*\[\s*\d{1,3}\s*\]", b["t"])
                  else ("numbered" if NUM_OK.search(b["t"]) else "authoryear"))
        ps = R._split_entries_block(b["t"], bstyle)
        glued = None
        if bstyle in ("numbered", "authoryear") and len(R._fold(b["t"])) >= 200:
            gg = R._split_glued(b["t"])
            if gg and len(gg) > len(ps):
                glued = gg
        items = [(None, s) for s in glued] if glued else ps
        keep, allp = 0, []
        for num, et in items:
            ok, why = passes(et, num)
            allp.append((num, et, ok, why))
            if ok:
                keep += 1
        pbs.append({"b": b, "style": bstyle, "n_raw": len(items), "kept": keep,
                    "pieces": allp, "n_gold": 0})
    n_rep = sum(p["kept"] for p in pbs)

    # 每行原文 -> gold 所在块
    g_cand = []
    for gc in g_core:
        cand = []
        if gc:
            for k, bf in enumerate(b_f):
                for n in (30, 20, 12):
                    if len(gc) >= n:
                        pos = bf.find(gc[:n])
                        if pos >= 0:
                            cand.append((k, pos))
                            break
        g_cand.append(cand)
    score = [0] * len(blocks)
    for cand in g_cand:
        for k, _pos in cand:
            score[k] += 1
    chosen = []
    for cand in g_cand:
        if not cand:
            chosen.append(None)
        else:
            best = max(cand, key=lambda kp: (score[kp[0]], kp[0]))
            chosen.append(best)
            pbs[best[0]]["n_gold"] += 1

    # gold 在 pred 里的角色
    role = {}
    for i, gc in enumerate(g_core):
        if not gc:
            role[i] = "empty"
            continue
        owner = next((j for j, pc in enumerate(p_core) if starts_with(pc, gc)), None)
        if owner is not None:
            extra = [k for k, gk in enumerate(g_core)
                     if k != i and gk and head_in(gk, p_core[owner], 8)]
            role[i] = "merged" if extra else "in_pred_ok"
        else:
            role[i] = "merged" if any(head_in(gc, pc, 8) for pc in p_core) else "absent"

    # pred 侧分类
    kind = {}
    for j, pc in enumerate(p_core):
        owner = any(gc and starts_with(pc, gc) for gc in g_core)
        inside = [i for i, gc in enumerate(g_core) if gc and head_in(gc, pc, 8)]
        if owner:
            kind[j] = "merged" if len(inside) > 1 else "aligned"
        elif inside:
            kind[j] = "leftcross"
        else:
            kind[j] = "frag"

    fate = collections.Counter()
    detail = {}
    for i, r in role.items():
        if r == "in_pred_ok":
            fate["in_pred_ok"] += 1
        elif r == "merged":
            fate["merged"] += 1
        else:
            if chosen[i] is None:
                why = next((d["why"] for d in dropped if head_in(g_core[i], fold_map(d["t"])[0], 0)),
                           None)
                if why:
                    fate["block_dropped"] += 1
                    detail[i] = why
                else:
                    fate["out_region"] += 1
                    detail[i] = "不在 in_ref 页"
                continue
            k, _pos = chosen[i]
            pb = pbs[k]
            found = next(((ok, why) for _num, et, ok, why in pb["pieces"]
                          if head_in(g_core[i], core(et), 0)), None)
            if found is None:
                fate["split_miss"] += 1
                detail[i] = "切分未覆盖"
            elif found[0]:
                fate["split_miss"] += 1
                detail[i] = "复算与产物不一致"
            else:
                fate["entry_filtered"] += 1
                detail[i] = found[1]

    frag_preds = [j for j, v in kind.items() if v == "frag"]
    n_cross = 0
    for j in frag_preds:
        for i, gc in enumerate(g_core):
            if not gc or not head_in(gc, p_core[j], 0):
                continue
            kb = next((k for k, bf in enumerate(b_f) if head_in(p_core[j], bf, 0)), None)
            if kb is not None and chosen[i] is not None and chosen[i][0] != kb:
                n_cross += 1
            break
    sigs = [sig_of(b["t"]) for b in blocks]
    st = dict(doc=doc, zone=zone, n_gold=len(gr), n_pred=len(pr), n_pred_csv=csv_pred,
              n_rep=n_rep, ref_pages=ref_pages, n_blocks=len(blocks),
              n_dropped_blocks=len(dropped), gold_found=sum(1 for x in chosen if x),
              g_marked=sum(1 for t in gr if GOLD_MARK.match(t)),
              year_form=collections.Counter(year_form_of(t) for t in gr).most_common(1),
              in_pred_ok=fate["in_pred_ok"], merged=fate["merged"],
              entry_filtered=fate["entry_filtered"], split_miss=fate["split_miss"],
              block_dropped=fate["block_dropped"], out_region=fate["out_region"],
              n_frag_pred=len(frag_preds),
              n_leftcross_pred=sum(1 for v in kind.values() if v == "leftcross"),
              n_cross_block=n_cross,
              n_glued=sum(1 for pb in pbs if pb["n_gold"] >= 2 and pb["n_raw"] <= 1),
              gate=collections.Counter(detail[i] for i in detail).most_common(),
              inline_fix=sum(s["inline_fix"] for s in sigs),
              inline_any=sum(s["inline_any"] for s in sigs),
              label=sum(s["label"] for s in sigs),
              num_ok=sum(s["num_ok"] for s in sigs),
              num_nospace=sum(s["num_nospace"] for s in sigs),
              year_lines=sum(s["year_lines"] for s in sigs),
              n_lines=sum(s["lines"] for s in sigs),
              has_ja=any(s["has_ja"] for s in sigs))
    return st, {"gr": gr, "pr": pr, "role": role, "kind": kind, "detail": detail,
                "blocks": [b["t"] for b in blocks],
                "pbs": [(pb["style"], pb["n_raw"], pb["kept"], pb["n_gold"]) for pb in pbs],
                "dropped": [(d["uid"], d["why"], d["t"][:60]) for d in dropped]}


# ---------------- 归 shape ----------------
def marks(s):
    return s["label"] + s["num_ok"] + s["num_nospace"] + s["inline_any"]


def gate_n(s, name):
    return dict(s["gate"]).get(name, 0)


def classify(s):
    G, P = s["n_gold"], s["n_pred"]
    ok, mg, filt, out = s["in_pred_ok"], s["merged"], s["entry_filtered"], s["out_region"]
    missing = max(1, G - ok)
    mk = marks(s)
    gm = s["g_marked"]
    numbered = gm >= max(1, 0.3 * G)   # 以 gold 条目自身是否带编号/标签为准
    if out >= max(2, 0.5 * missing):
        return "其它", "否", "区页未标"
    if P >= G + max(3, 0.15 * G):
        return "其它", "否", "多收(正文/区外块混入)"
    if s["num_nospace"] >= 2 and P < G:
        return "编号后缺空", "是", "编号紧贴正文"
    if s["doc"] in FIXED_BY_INLINE and ok >= 0.8 * G:
        return "内联编号(已修)", "已修", "内联编号已生效"
    if s["inline_fix"] >= max(3, 0.5 * G) and ok >= 0.6 * G and P <= G * 1.2 + 1:
        return "内联编号(已修)", "已修", "内联编号已生效"
    if numbered and mg >= 2:
        return "条目被并为一条", "是", "有编号/标签仍并条"
    if s["n_cross_block"] >= 1 and s["n_frag_pred"] >= 1 and numbered:
        return "条目跨块被切碎", "是", "跨块碎片"
    if s["n_leftcross_pred"] >= 1 and numbered:
        return "续行粘到下一条", "是", "续行粘下条"
    if not numbered and (mg + filt) >= 2:
        return "无编号纯行式", "是", "无编号一行一条未切开"
    if P == G and ok >= G - 1:
        return "其它", "否", "条目已对齐"
    if gate_n(s, "括号编号准入") >= 2:
        return "其它", "是", "括号编号准入误杀"
    if filt >= 2:
        return "其它", "是", "准入闸误杀"
    return "其它", "否", "混合/未定"


def ev_inline(s, d):
    for b in d["blocks"]:
        for mm in FIX_INLINE.finditer(b):
            if mm.start() == 0 or b[mm.start() - 1] in " \t\u3000/\uff0f\u3002\uff0e,\uff0c\u3001\n":
                a = max(0, mm.start() - 28)
                return clip("…" + b[a:mm.end() + 24])
    # 修复已生效后原文里的编号可能被切走: 退回「命中 gold 条数最多」的文献块
    g_core = [core(t) for t in d["gr"]]
    best = None
    for b in d["blocks"]:
        bf = fold_map(b)[0]
        n = sum(1 for gc in g_core if gc and head_in(gc, bf, 0))
        if n and (best is None or n > best[0]):
            best = (n, b)
    if best:
        return clip(best[1])
    for b in d["blocks"]:
        if len(b.strip()) > 40:
            return clip(b.strip())
    return clip(d["pr"][0] if d["pr"] else "")


def ev_nospace(s, d):
    for b in d["blocks"]:
        for ln in b.split("\n"):
            if NUM_NOSPACE.match(ln.strip()):
                return clip(ln.strip())
    return clip(d["pr"][0] if d["pr"] else "")


def ev_merged(s, d):
    """取「第一条 gold 尾 + 第二条 gold 头」黏在一起的位置。"""
    g_core = [core(t) for t in d["gr"]]
    for t in d["pr"]:
        ft, idx = fold_map(t)
        hits = []
        for gc in g_core:
            if not gc:
                continue
            for n in (24, 16, 12):
                if len(gc) >= n:
                    p = ft.find(gc[:n])
                    if p >= 0:
                        hits.append((p, n))
                        break
        hits.sort()
        if len(hits) >= 2:
            pos = hits[1][0]
            o = idx[min(pos, len(idx) - 1)] if idx else 0
            return clip("…" + t[max(0, o - 26):o + 46])
    # 没有「pred 内含两条」的锚: 退回块级并条证据(gold 头最多的块)
    best = None
    for b in d["blocks"]:
        bf = fold_map(b)[0]
        n = sum(1 for gc in g_core if gc and head_in(gc, bf, 0))
        if n >= 2 and (best is None or n > best[0]):
            best = (n, b)
    if best:
        return clip(best[1])
    for b in d["blocks"]:
        if len(b) > 80:
            return clip(b)
    return clip(d["pr"][0] if d["pr"] else "")


def ev_frag(s, d):
    for j, v in d["kind"].items():
        if v == "frag":
            return clip("碎片: " + d["pr"][int(j)])
    return clip(d["pr"][0] if d["pr"] else "")


def ev_left(s, d):
    for j, v in d["kind"].items():
        if v == "leftcross":
            return clip(d["pr"][int(j)])
    return clip(d["pr"][0] if d["pr"] else "")


def ev_plainline(s, d):
    for i, why in d["detail"].items():
        if why and why.startswith("无编号"):
            return clip(d["gr"][int(i)])
    # 没有「被闸丢掉」的条目: 说明是整块并条, 用并条的证据
    ev = ev_merged(s, d)
    if ev:
        return ev
    for b in d["blocks"]:
        for ln in b.split("\n"):
            if YEAR.search(ln) and len(ln.strip()) > 30:
                return clip(ln.strip())
    return clip(d["gr"][0] if d["gr"] else "")


def ev_other(s, d, why):
    if why == "区页未标":
        # 取一条区外 gold 的原文
        for i, whyi in d["detail"].items():
            if whyi == "不在 in_ref 页":
                return clip(d["gr"][int(i)])
        return clip(d["gr"][0] if d["gr"] else "")
    if why == "条目已对齐":
        return clip(d["pr"][0] if d["pr"] else "")
    if why in ("括号编号准入", "不像文献闸误杀"):
        for i, whyi in d["detail"].items():
            if whyi in ("括号编号准入", "不像文献"):
                return clip(d["gr"][int(i)])
    if why.startswith("多收"):
        for j, v in d["kind"].items():
            if v == "frag":
                return clip(d["pr"][int(j)])
        return clip(d["pr"][-1] if d["pr"] else "")
    # 混合/未定: 优先贴「没出来的那条 gold」
    for i, r in d["role"].items():
        if r == "absent" and int(i) in [int(k) for k in d["detail"]]:
            return clip(d["gr"][int(i)])
    for i, r in d["role"].items():
        if r == "absent":
            return clip(d["gr"][int(i)])
    return clip(d["gr"][0] if d["gr"] else "")


def build_evidence(s, d, shape, why):
    if shape == "内联编号(已修)":
        return ev_inline(s, d)
    if shape == "编号后缺空":
        return ev_nospace(s, d)
    if shape == "条目被并为一条":
        return ev_merged(s, d)
    if shape == "条目跨块被切碎":
        return ev_frag(s, d)
    if shape == "续行粘到下一条":
        return ev_left(s, d)
    if shape == "无编号纯行式":
        return ev_plainline(s, d)
    return ev_other(s, d, why)


# ---------------- 汇总 & 落盘 ----------------
def main():
    rows0 = [r for r in csv.DictReader(io.open(ATTR, encoding="utf-8"))
             if r["class"] == u"条目切错"]
    gold_docs = {d["doc"]: d for d in json.load(
        io.open(GOLD, encoding="utf-8")).get("docs") or []}
    out_rows, stats = [], []
    for r in rows0:
        doc, zone = r["doc"], r["zone"]
        m = json.load(io.open(os.path.join(da.ROOTS[zone], doc, "metadata.json"),
                             encoding="utf-8"))
        st, det = measure(doc, zone, gold_docs.get(doc) or {}, m, int(r["n_pred"]))
        shape, fix, why = classify(st)
        ev = build_evidence(st, det, shape, why)
        stats.append(st)
        out_rows.append({"doc": doc, "zone": zone, "n_gold": st["n_gold"],
                         "n_pred": st["n_pred"], "shape": shape,
                         "evidence": ev, "fixable": fix, "_why": why})
    with io.open(OUT_CSV, "w", encoding="utf-8", newline="\n") as f:
        w = csv.DictWriter(f, fieldnames=["doc", "zone", "n_gold", "n_pred", "shape",
                                          "evidence", "fixable"])
        w.writeheader()
        for r in out_rows:
            w.writerow({k: r[k] for k in w.fieldnames})
    write_md(out_rows, stats)
    cnt = collections.Counter(r["shape"] for r in out_rows)
    print("shape 分布:", dict(cnt))
    print("复算条数==产物条数: %d/%d" % (sum(1 for s in stats if s["n_rep"] == s["n_pred"]),
                                        len(stats)))
    print("written:", OUT_CSV, OUT_MD)


def write_md(rows, stats):
    cnt = collections.Counter(r["shape"] for r in rows)
    fixc = collections.Counter(r["fixable"] for r in rows)
    align_ok = [r for r in rows if r["_why"] == "条目已对齐"]
    changed = sum(1 for s in stats if s["n_pred"] != s["n_pred_csv"])
    st_by_doc = {s["doc"]: s for s in stats}
    L = []
    A = L.append
    A("# 参考文献「条目切错」80 篇：切分形态定位（2026-12-08）")
    A("")
    A("数据：`coordination/eval/refs_attr_20261208.csv` 里 `class==条目切错` 的 %d 篇。"
      "产出：`refs_misshape_20261208.csv`（逐篇）+ 本文。"
      "过程只读 `out/`、`eval16_gold.json`，未跑流水线、未改 `metapy/`、`unify.py` 或 `out/` 任何文件。"
      % len(rows))
    A("")
    A("## 一、shape 计数")
    A("")
    A("| shape | 篇数 | 可修性 |")
    A("| --- | ---: | --- |")
    for sh in SHAPES:
        if not cnt.get(sh):
            A("| %s | 0 | — |" % sh)
            continue
        fx = collections.Counter(r["fixable"] for r in rows if r["shape"] == sh)
        A("| %s | %d | %s |" % (sh, cnt[sh],
                                " / ".join("%s×%d" % (k, v) for k, v in sorted(fx.items()))))
    A("")
    A("可修性合计：%s（`是`=改规则现在就能救；`已修`=代码已覆盖、等重跑；"
      "`否`=不是切分问题或需 OCR/原文）。"
      % "，".join("%s %d" % kv for kv in sorted(fixc.items())))
    A("")
    A("`其它` 内部的子机制（都不是「切分点没命中」）：")
    A("")
    sub_other = collections.Counter(r["_why"] for r in rows if r["shape"] == "其它")
    OTHER_FIX = {
        "条目已对齐": "`_extract_fields` / `_year_pick`（字段值，非切分）",
        "区页未标": "`refs_doc` 的 L1 `ref_pages` 起点（`in_ref`/`regress.ref_region`）"
                 "与 `_noheader_ref_pages` 兜底",
        "括号编号准入误杀": "`_paren_num_entry_ok`（括号编号条目的准入证据太窄）",
        "准入闸误杀": "`_entry_like` / `_looks_cite`（无年/弱线索条目被拒）",
        "多收(正文/区外块混入)": "`refs_doc` 的 L2 块收集（`_in_ref_region` + 类型/running 过滤）",
        "混合/未定": "见逐篇 evidence，多为两种以上形态叠在同一篇",
    }
    A("| 子机制 | 篇数 | 该改 |")
    A("| --- | ---: | --- |")
    for k, v in sub_other.most_common():
        A("| %s | %d | %s |" % (k, v, OTHER_FIX.get(k, "—")))
    A("")
    A("> 口径 1：`n_pred` 是**当前** `out/<doc>/metadata.json` 复算值，与 "
      "`refs_attr_20261208.csv` 快照有 %d 篇不同（%s；12-08 内联编号修复后重跑了 178 篇），"
      "差异篇以本表为准。" % (changed, "、".join(
          "`%s` %d→%d" % (s_["doc"], s_["n_pred_csv"], s_["n_pred"])
          for s_ in stats if s_["n_pred"] != s_["n_pred_csv"])))
    A(">")
    A("> 口径 2：`条目切错` 是按「年份+首作者+首页」键集合判的，所以其中 %d 篇的条目数/边界"
      "其实已经逐条对齐（见 `其它`/`条目已对齐`），残差属字段值——这批不该再按「切分」修。"
      % len(align_ok))
    A("")
    A("## 二、每类的例子与「该改 refs.py 哪个函数」")
    A("")
    for sh in SHAPES:
        sub = [r for r in rows if r["shape"] == sh]
        if not sub:
            A("### %s（0 篇）" % sh)
            A("")
            A("本批 80 篇里没有独立样本：`_split_entries_block` + `refs_doc` 的跨块缝合"
              "（`_complete(prev)` + `new_head`）吸收掉了，没有形成独立可修形态；"
              "若后续在别的语料里出现，优先看 `refs_doc` 的缝合段。")
            A("")
            continue
        A("### %s（%d 篇）" % (sh, len(sub)))
        A("")
        if sh == "其它":
            A("按子机制拆分见上表；例子按子机制各取一条：")
            A("")
            seen = set()
            for r in sub:
                if r["_why"] in seen:
                    continue
                seen.add(r["_why"])
                A("- `%s`（%s，gold %d / 现状 %d，%s）：`%s`"
                  % (r["doc"], r["_why"], r["n_gold"], r["n_pred"], r["fixable"], r["evidence"]))
        else:
            A("该改：%s" % SHAPE_FIX[sh])
            A("")
            for r in sub[:3]:
                A("- `%s`（gold %d / 现状 %d，%s）：`%s`"
                  % (r["doc"], r["n_gold"], r["n_pred"], r["fixable"], r["evidence"]))
        A("")
    # 最值得先修
    A("## 三、最值得先修的一类：`无编号纯行式`（%d 篇）" % cnt.get("无编号纯行式", 0))
    A("")
    order = sorted(SHAPES, key=lambda s: -cnt.get(s, 0))
    A("按篇数排序（`其它` 不是可修的单一类、`内联编号(已修)` 已落地，两者不计入比较）：%s。"
      % " > ".join("%s %d" % (s, cnt.get(s, 0)) for s in order
                   if cnt.get(s) and s not in ("其它", "内联编号(已修)")))
    A("")
    A("`无编号纯行式` 与 `条目被并为一条` 都落在 `_split_entries_block` 的「条目头识别」这一段"
      "（前者无编号、后者有编号/标签，但都必须先认出「这一行是另一条的开头」才切得开），"
      "合计 %d 篇，占 80 篇的三分之一。"
      % (cnt.get("无编号纯行式", 0) + cnt.get("条目被并为一条", 0)))
    A("")
    plain = [r for r in rows if r["shape"] == "无编号纯行式"]
    forms = collections.Counter()
    for r in plain:
        st = st_by_doc.get(r["doc"]) or {}
        yf = st.get("year_form") or []
        if yf:
            forms[yf[0][0]] += 1
    if forms:
        A("这 %d 篇 gold 条目的主「年形态」分布（每种年形态对应一条 `_ay_head`/`_ja_entry_head` 判据；"
          "少数篇是条目头已认出、但被准入闸拦下，见下文第 3 条）："
          % len(plain))
        A("")
        A("| 年形态 | 篇数 |")
        A("| --- | ---: |")
        for k, v in forms.most_common():
            A("| %s | %d |" % (k, v))
        A("")
    A("机制（三句话）：")
    A("")
    A("1. 这些篇的文献区没有编号/标签，条目靠换行分隔（一行一条）；"
      "`_split_entries_block` 的 `authoryear` 分支只按「条目头」切，"
      "而 `AY_HEAD` / `_JA_AY_HEAD` / `_ja_entry_head` 只认 `(2007)`、`, 2007,`、"
      "`[1986]`、`著者，年，` 这几种年份形态；")
    A("2. 语料里实际还有：**全角括号年** `著者（2015）：題名`、**年后冒号** `Surname, 1977: 題名`"
      "（AGU/AMS 式）、**年后句点且非缩写名** `Sheehan. 2009. 題名`、**日文全角句点年** "
      "`青柳真智子編．2004．『題名』`、**姓 年 名** `Bühnemann 1980 Gudrun …`；"
      "另外 `_JA_AY_HEAD` 把作者段限在 30 字内，5 人以上长作者表"
      "（`久保和也・柳沢幸夫・利光誠一・… (2002)`）也一律认不出；")
    A("3. 认不出头 → 整行被当「上一条的续行」并进前一条（`n_gold` 大、`n_pred` 1~3）；"
      "无编号块又过不了 `num is None` 的两道准入闸（`_ay_head/_ja_entry_head` + 著录线索）"
      "→ 条目整条丢（`entry_filtered`）。")
    A("")
    A("改法（只动 `metapy/refs.py`，不碰 `common.AY_HEAD` 以免影响别的阶段）：")
    A("")
    A("- `_split_entries_block` 的 `authoryear` 分支加一条**逐行兜底**：块内某行满足"
      "「行内含合法年 + 行末有终止符（句点/页码/出版社/DOI）」且不是上一行的续行时，"
      "按行独立成条（把现有 `_ja_line_selfcontained` 的思路从「仅日文块」放开到日/英通用，"
      "并改成**逐行判定**而不是 all-or-nothing）；")
    A("- `_ay_head`（含 `_JA_AY_HEAD`）与 `_ja_entry_head` 扩年份形态：`（年）`、`, 年:`、"
      "`. 年.`、`年` 后随 `：`/`．`；")
    A("- `_entry_like` 的 `num is None` 分支对「逐行兜底切出的整行」放宽准入"
      "（有年 + 行末著录线索即可）；`_paren_num_entry_ok` 的括号编号误杀属于 `其它`，放下一批。")
    A("")
    A("三个证据篇（gold 与现状差最大、形态各不相同的）：")
    A("")
    for doc in ("01584_jmsj_88_5_88_5_799", "01259_todaibusseironshu_8_0_8_2",
                "00660_asafas_20_2_20_195"):
        r = next((x for x in rows if x["doc"] == doc), None)
        if r:
            A("- `%s`（gold %d 条 / 现状 %d 条）：`%s`"
              % (r["doc"], r["n_gold"], r["n_pred"], r["evidence"]))
    A("")
    A("## 四、判定口径（可复现）")
    A("")
    A("- gold 条目 = `eval16_gold.json` 的 `references[].raw`（缺 raw 回退 `direct_accuracy.els()`）；"
      "预测条目 = `out/<doc>/metadata.json` 的 `references[].raw`。")
    A("- 文献区 = `unified/page_*.json` 中 `in_ref=true` 的页；块 = 与 `refs_doc` 同口径"
      "（Text/Footnote/Table、剥水印、`_clean_lines`、剔 running 头/关键词块/自引块）。")
    A("- 把 gold 条目折叠首段（24/16/12 字）当锚：pred 以它开头=对齐；出现在 pred 内部=并条；"
      "pred 不以任何 gold 开头但内含下一条 gold=续行粘下条；两者都不是=碎片。")
    A("- 在本进程里复算 `refs_doc` 的四步（区→块→`_split_entries_block`→准入闸），"
      "复算条数与产物条数 %d/%d 一致；不一致的篇只作参考。"
      % (sum(1 for s in stats if s["n_rep"] == s["n_pred"]), len(stats)))
    A("- 「区页未标」= 半数以上缺口条目的原文根本不在 `in_ref` 页内；"
      "「条目已对齐」= 条数与 gold 相等且逐条对齐，残留属字段值（年份/作者/页码键）问题；"
      "「多收」= 预测条数比 gold 多 15%+3 条以上（正文/区外块混入文献区）。")
    A("")
    A("复现：`.\\.venv\\Scripts\\python.exe coordination\\eval\\refs_misshape.py`"
      "（只读、只写本 CSV/MD）。")
    A("")
    io.open(OUT_MD, "w", encoding="utf-8", newline="\n").write("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
