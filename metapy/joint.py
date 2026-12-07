# -*- coding: utf-8 -*-
"""书目字段联合求解（卷/期/年/页）。

设计要点
--------
1. 每个字段先生成**多路候选**（页眉分组 / 文件名 / 同刊账本 / 派生值），带来源与强度。
2. 一次求解四个字段，施加**硬约束**（卷≠期、取值范围、年份区间、页码起止），
   冲突显式保留，不静默丢弃。
3. 默认**保守合并**：只填当前为空的字段，已有值不动（可关掉做诊断）。
4. 输出每个字段的 value/source/score/evidence/conflict，供审计与 GUI 展示。

权重
----
页眉分组: 3 + min(2, 支持页数-1)   (1 页=3, >=3 页=5)
文件名:   +2（非 OCR 来源）
同刊账本: +3（同年）/ +2（相邻年）
年份:     页眉候选 +4, 普通候选 +3, 正文候选 +2
页码:     pp 形态 +3, 裸区间 +2, 现有派生值 +1
"""
import os
import re

from . import ledger as _ledger

__all__ = ["Candidate", "solve", "decide", "collect", "FIELDS"]

FIELDS = ("volume", "issue", "year", "pages")
_RE_ID = re.compile(r"^(\d+)_([A-Za-z][A-Za-z0-9.\-]{2,})_(\d+)_(\d+)_")
_RE_NUM = re.compile(r"^[0-9]{1,4}[A-Za-z]?$")


def _val(meta, key):
    v = (meta or {}).get(key)
    return v.get("value") if isinstance(v, dict) else v


def _num(v, maxlen=3):
    s = str(v or "").strip()
    if s.startswith("vol:"):
        s = s[4:]
    if not _RE_NUM.match(s) or len(s.rstrip("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ")) > maxlen:
        return None
    if set(s) <= {"0"}:
        return None
    return s


def _support(audit, key):
    out = {}
    for v, pages in ((audit or {}).get(key) or {}).items():
        n = _num(v)
        if n is None:
            continue
        out[n] = max(out.get(n, 0), len(pages or []))
    return out


class Candidate(object):
    __slots__ = ("value", "source", "score", "evidence")

    def __init__(self, value, source, score, evidence=None):
        self.value = value
        self.source = source
        self.score = int(score)
        self.evidence = evidence or {}

    def as_dict(self):
        return {"value": self.value, "source": self.source,
                "score": self.score, "evidence": self.evidence}


def _filename(doc):
    m = _RE_ID.match(str(doc or ""))
    if not m:
        return None, None
    return _num(m.group(3)), _num(m.group(4), 3)


def collect(meta, audit, led, doc=None):
    """生成字段候选: {field: [Candidate]}。"""
    iss = (audit or {}).get("issue") or {}
    fvol, fiss = _filename(doc if doc is not None else _val(meta, "doc"))
    cur = {f: _val(meta, f) for f in FIELDS}
    out = {f: [] for f in FIELDS}

    # —— 卷 ——
    vol_sup = {}
    # audit 里卷候选键形如 "kwan:24"/"vol:24"/"jip:24"
    for key, pages in (iss.get("volume_candidates") or {}).items():
        raw = str(key)
        source = "header"
        if ":" in raw:
            g, raw = raw.split(":", 1)
            source = "header" if g in ("kwan", "vol", "jip") else "header"
        n = _num(raw)
        if n is None:
            continue
        s = len(pages or [])
        vol_sup[n] = max(vol_sup.get(n, 0), s)
    for v, s in vol_sup.items():
        out["volume"].append(Candidate(v, "header", 3 + min(2, max(0, s - 1)),
                                       {"support_pages": s}))
    if fvol:
        out["volume"].append(Candidate(fvol, "filename", 2))
    if led is not None:
        for v, w in led.expected(_val(meta, "journal"), cur["year"]).items():
            out["volume"].append(Candidate(v, "ledger", min(5, 2 + w), {"ledger_weight": w}))

    # —— 期 ——
    for v, s in _support(iss, "issue_candidates").items():
        out["issue"].append(Candidate(v, "header", 3 + min(2, max(0, s - 1)),
                                      {"support_pages": s}))
    if fiss:
        out["issue"].append(Candidate(fiss, "filename", 2))

    # —— 年 ——
    for key, score, src in (("year_header_candidates", 4, "header"),
                            ("year_candidates", 3, "regex"),
                            ("year_text_pub_candidates", 2, "text")):
        for v, pages in (iss.get(key) or {}).items():
            n = str(v).strip()
            if not re.fullmatch(r"(19|20)\d{2}", n):
                continue
            out["year"].append(Candidate(n, src, score + min(2, max(0, len(pages or []) - 1)),
                                         {"support_pages": len(pages or [])}))

    # —— 页 ——
    for v, pages in (iss.get("pages_candidates") or {}).items():
        n = str(v).strip()
        m = re.fullmatch(r"(\d{1,5})\s*[-–—]\s*(\d{1,5})", n)
        if not m:
            continue
        a, b = int(m.group(1)), int(m.group(2))
        if a > b or b - a > 100:
            continue
        out["pages"].append(Candidate("%d-%d" % (a, b), "header",
                                      3 + min(2, max(0, len(pages or []) - 1)),
                                      {"support_pages": len(pages or [])}))
    if cur["pages"]:
        out["pages"].append(Candidate(str(cur["pages"]), "derived", 1))

    # 同值多来源合并：保留最高分来源，sources 记全部
    for f in FIELDS:
        best = {}
        for c in out[f]:
            key = str(c.value)
            if key not in best or c.score > best[key].score:
                if key in best:
                    c.evidence = dict(c.evidence or {})
                    c.evidence["sources"] = sorted(set((best[key].evidence or {}).get("sources", [best[key].source]) + [c.source]))
                best[key] = c
            else:
                b = best[key]
                b.evidence = dict(b.evidence or {})
                b.evidence["sources"] = sorted(set((b.evidence.get("sources") or [b.source]) + [c.source]))
        out[f] = list(best.values())
    return out


def _prune(field, cands):
    """硬约束。"""
    out = []
    for c in cands:
        if field in ("volume", "issue"):
            if not re.fullmatch(r"\d{1,3}[A-Za-z]?", str(c.value)):
                continue
            if not (1 <= int(re.sub(r"\D", "", str(c.value)) or 0) <= 999):
                continue
        if field == "year":
            if not (1900 <= int(c.value) <= 2030):
                continue
        out.append(c)
    return out


def decide(field, cands, cur_value, only_fill=True):
    """单一字段决策：返回 {value, source, score, conflict, kept_current}。"""
    cands = sorted(_prune(field, cands), key=lambda c: (-c.score, str(c.value)))
    if not cands:
        return {"value": cur_value, "source": "none", "score": 0,
                "conflict": None, "kept_current": bool(cur_value)}
    best = cands[0]
    conflict = None
    if len(cands) > 1 and cands[1].score == best.score and str(cands[1].value) != str(best.value):
        conflict = {"candidates": [best.as_dict(), cands[1].as_dict()], "reason": "同分不同值"}
    if only_fill and cur_value not in (None, ""):
        return {"value": cur_value, "source": "existing", "score": best.score,
                "conflict": conflict, "kept_current": True,
                "would_be": best.as_dict()}
    return {"value": best.value, "source": best.source, "score": best.score,
            "conflict": conflict, "kept_current": False, "evidence": best.as_dict()}


def solve(meta, audit, led=None, doc=None, only_fill=True):
    """联合求解：先各自决策，再施加跨字段硬约束（卷≠期）。"""
    cands = collect(meta, audit, led, doc)
    cur = {f: _val(meta, f) for f in FIELDS}
    res = {f: decide(f, cands[f], cur[f], only_fill=only_fill) for f in FIELDS}

    # 跨字段约束: 卷 ≠ 期
    if res["volume"]["value"] is not None and res["issue"]["value"] is not None \
            and str(res["volume"]["value"]) == str(res["issue"]["value"]):
        # 保留页眉支持更强的一侧；另一侧退到次优候选
        vc = [c for c in _prune("volume", cands["volume"]) if c.score >= 0]
        ic = [c for c in _prune("issue", cands["issue"]) if c.score >= 0]
        v_best = max((c.score for c in vc if str(c.value) == str(res["volume"]["value"])), default=0)
        i_best = max((c.score for c in ic if str(c.value) == str(res["issue"]["value"])), default=0)
        if v_best >= i_best:
            alt = [c for c in ic if str(c.value) != str(res["volume"]["value"])]
            if alt:
                res["issue"].update({"value": alt[0].value, "source": alt[0].source,
                                     "kept_current": False, "evidence": alt[0].as_dict()})
            else:
                res["issue"].update({"value": None, "source": "none", "kept_current": False})
            res["issue"].setdefault("conflict", {"reason": "卷期同值, 期退让"})
        else:
            alt = [c for c in vc if str(c.value) != str(res["issue"]["value"])]
            if alt:
                res["volume"].update({"value": alt[0].value, "source": alt[0].source,
                                      "kept_current": False, "evidence": alt[0].as_dict()})
            else:
                res["volume"].update({"value": None, "source": "none", "kept_current": False})
            res["volume"].setdefault("conflict", {"reason": "卷期同值, 卷退让"})
    return res


def ledger_for(meta_pairs, cache_path=None):
    """构建（或从缓存加载）账本。cache_path 为空则只在内存里建。"""
    if cache_path and os.path.isfile(cache_path):
        return _ledger.load(cache_path)
    led = _ledger.build_from_metadata(meta_pairs)
    if cache_path:
        try:
            _ledger.save(led, cache_path)
        except Exception:
            pass
    return led
