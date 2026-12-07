# -*- coding: utf-8 -*-
"""同刊账本：journal → year → volume 的对应关系，用于「页眉没数字」时反查卷号。

只收「多页一致」的卷号（audit.volume_candidates 支持页 ≥2），避免把错值传染给整刊。
账本是**证据**，不是权威：joint 求解只把它当一路候选（权重低于页眉、高于文件名推断）。
"""
import io
import json
import os

__all__ = ["Ledger", "build_from_metadata", "load", "save"]


def _fold(s):
    return "".join(str(s or "").split()).lower()


class Ledger(object):
    def __init__(self):
        # journal_fold -> {year:int -> {volume:str -> count:int}}
        self.data = {}

    def add(self, journal, year, volume, weight=1):
        if not journal or year is None or not volume:
            return
        try:
            y = int(str(year)[:4])
        except Exception:
            return
        if not (1900 <= y <= 2030):
            return
        slot = self.data.setdefault(_fold(journal), {}).setdefault(y, {})
        v = str(volume)
        slot[v] = slot.get(v, 0) + int(weight)

    def years(self, journal):
        return self.data.get(_fold(journal), {})

    def expected(self, journal, year, window=1):
        """返回 {volume: score}：同年命中 weight*3；相邻年命中 weight*2（卷号需连续）。"""
        out = {}
        slot = self.years(journal)
        if not slot or year is None:
            return out
        try:
            y = int(str(year)[:4])
        except Exception:
            return out
        for dy in range(0, window + 1):
            targets = [y] if dy == 0 else [y - dy, y + dy]
            for yy in targets:
                for vol, w in (slot.get(yy) or {}).items():
                    out[vol] = out.get(vol, 0) + w * (3 if dy == 0 else 2)
        return out

    def size(self):
        return len(self.data)

    def to_json(self):
        return {j: {str(y): dict(v) for y, v in years.items()} for j, years in self.data.items()}

    @classmethod
    def from_json(cls, obj):
        led = cls()
        for j, years in (obj or {}).items():
            for y, vols in (years or {}).items():
                try:
                    yy = int(y)
                except Exception:
                    continue
                for v, w in (vols or {}).items():
                    led.data.setdefault(j, {}).setdefault(yy, {})[v] = int(w)
        return led


def _val(meta, key):
    v = (meta or {}).get(key)
    return v.get("value") if isinstance(v, dict) else v


def _cand_support(audit, key):
    out = {}
    for v, pages in ((audit or {}).get(key) or {}).items():
        s = str(v)
        if s.startswith("vol:"):
            s = s[4:]
        out[s] = max(out.get(s, 0), len(pages or []))
    return out


def build_from_metadata(pairs, min_support=2):
    """pairs: iterable of (meta, audit)。只收多页一致的卷号。"""
    led = Ledger()
    for meta, audit in pairs:
        journal = _val(meta, "journal")
        year = _val(meta, "year")
        if not journal or not year:
            continue
        sup = _cand_support((audit or {}).get("issue") or {}, "volume_candidates")
        multi = [v for v, s in sup.items() if s >= min_support]
        if len(multi) != 1:
            continue
        led.add(journal, year, multi[0], weight=sup[multi[0]])
    return led


def load(path):
    if not os.path.isfile(path):
        return Ledger()
    try:
        return Ledger.from_json(json.load(io.open(path, encoding="utf-8")))
    except Exception:
        return Ledger()


def save(ledger, path):
    tmp = path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(ledger.to_json(), f, ensure_ascii=False, sort_keys=True)
    os.replace(tmp, path)
