# -*- coding: utf-8 -*-
"""T-20261202-JP-HYGIENE 第 3 项: 清掉 6 篇漏网的会议录刊名（AGENTS §5.1）。

背景: JOURNAL-FP 的闸门只认 `予稿集/要旨集/...` 与 `Proceedings of ... Conference`,
以下 6 篇的兜底名不在正则覆盖内（不是旧 GUI 覆盖, 见 handoff §3 的时间线）:

  A 00043  日本地質学会学術大会講演要旨                (journal,    jstage_code)
  A 00099  NCTAM papers, National Congress ...          (journal_en, jstage_code)
  A 00560  Japan Society ... Conference Proceedings     (journal_en, jstage_code)
  A 00889  東海北陸理学療法学術大会誌                   (journal,    jstage_code)
  A 00207  日本森林学会大会発表データベース / Congress  (journal+en, jstage_code)  gold=unknown
  B 00458  Journal of the Reports of the ... Meeting    (journal_en, jstage_code)  gold=unknown

做法: 字段级清空（不跑 repair_metadata, 避免连带改其它字段）:
  - journal/journal_en → {value: null, source: proceedings_gate}
  - quality_flags += journal_proceedings; journal 清空时去掉 journal_from_code / journal_from_filename
  - 两边都空 → 补 journal_missing
  - 原值/来源/人工判据写 metadata_audit.json 的 journal_proceedings.blocked
  - metadata_normalized.json 的 fields.<field> 同步置空

备份: coordination/backups/T-20261202-JP-HYGIENE/<区>/<doc>/ 三件套 + MANIFEST.json(sha256)

用法:
  python fix_journal_hits.py             # 干跑
  python fix_journal_hits.py --apply
  python fix_journal_hits.py --restore
"""
import argparse
import hashlib
import io
import json
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
MAIN = WT.split(os.sep + ".worktrees" + os.sep)[0]
sys.path.insert(0, WT)
from metapy import doc_quality  # noqa: E402

TASK = "T-20261202-JP-HYGIENE"
BK = os.path.join(MAIN, "coordination", "backups", TASK)
FILES = ("metadata.json", "metadata_normalized.json", "metadata_audit.json")
ZONES = {"A": os.path.join(WT, "out"), "B": os.path.join(WT, "zones", "zone_b", "out")}

TARGETS = [
    ("A", "00043_geosocabst_2005_0_2005_222_2", "journal",
     "学術大会講演要旨 = 大会予稿集; JA 正则要求「講演要旨集」, 本篇无「集」"),
    ("A", "00099_japannctam_66_0_66_157", "journal_en",
     "NCTAM papers / National Congress = 講演会論文集; EN 正则要求 Proceedings of ... Congress"),
    ("A", "00560_jspehss_70_0_70_178_2", "journal_en",
     "Journal 名以 Conference Proceedings 结尾; EN 正则只认 Proceedings of ... Conference"),
    ("A", "00889_thpt_22_0_22_0_28", "journal",
     "学術大会誌 = 大会 proceedings 卷; JA 正则未收「大会誌」"),
    ("A", "00207_jfsc_130_0_130_628", "journal",
     "大会発表データベース = 大会要旨の DB 版; gold=unknown(不入分母), 口径一致优先"),
    ("A", "00207_jfsc_130_0_130_628", "journal_en",
     "The Japanese Forest Society Congress = 大会名; EN 正则只认 Proceedings of ... Congress"),
    ("B", "00458_jfeskouen_138_0_138_103", "journal_en",
     "Journal of the Reports of the ... Meeting = 大会講演概要集の英題; gold=unknown"),
]


def _L(p):
    with io.open(p, encoding="utf-8-sig") as f:
        return json.load(f)


def _W(p, o):
    tmp = p + ".tmp"
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(o, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def _sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 16), b""):
            h.update(b)
    return h.hexdigest()


def _val(x):
    return x.get("value") if isinstance(x, dict) else x


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--restore", action="store_true")
    a = ap.parse_args()

    if a.restore:
        man = _L(os.path.join(BK, "MANIFEST.json"))
        n = 0
        for x in man["files"]:
            for f in x["files"]:
                s = os.path.join(BK, x["zone"], x["doc"], f["name"])
                d = os.path.join(ZONES[x["zone"]], x["doc"], f["name"])
                if os.path.isfile(s):
                    shutil.copy2(s, d)
                    n += 1
        print("已恢复 %d 个文件" % n)
        return 0

    by_doc = {}
    for zone, doc, field, why in TARGETS:
        by_doc.setdefault((zone, doc), []).append((field, why))

    rows, man = [], []
    for (zone, doc), fields in sorted(by_doc.items()):
        base = ZONES[zone]
        mp = os.path.join(base, doc, "metadata.json")
        if not os.path.isfile(mp):
            rows.append({"zone": zone, "doc": doc, "status": "missing"})
            continue
        before = _L(mp)
        hits = []
        for field, why in fields:
            v = _val(before.get(field))
            if v:
                hits.append((field, v, ((before[field].get("confidence") or {}).get("source") or ""), why))
        if not hits:
            rows.append({"zone": zone, "doc": doc, "status": "already_empty"})
            continue

        bd = os.path.join(BK, zone, doc)
        files = []
        for fn in FILES:
            sp = os.path.join(base, doc, fn)
            if not os.path.isfile(sp):
                continue
            bp = os.path.join(bd, fn)
            os.makedirs(bd, exist_ok=True)
            if not os.path.isfile(bp):
                shutil.copy2(sp, bp)
            files.append({"name": fn, "sha256": _sha(bp)})

        if not a.apply:
            rows.append({"zone": zone, "doc": doc, "status": "would_clear",
                         "detail": "; ".join("%s=%s" % (f, v) for f, v, _s, _w in hits)})
            continue

        after = json.loads(json.dumps(before))
        fl = set(after.get("quality_flags") or [])
        blocked = []
        for field, v, src, why in hits:
            blocked.append({"field": field, "value": v, "source": src,
                            "level": (before[field].get("confidence") or {}).get("level"),
                            "reason": why, "at": time.strftime("%Y-%m-%d %H:%M")})
            after[field] = {"value": None,
                            "confidence": {"level": "low", "source": "proceedings_gate"}}
            if field == "journal":
                fl.discard("journal_from_code")
                fl.discard("journal_from_filename")
                fl.discard("journal_from_en")
        fl.add("journal_proceedings")
        if not _val(after.get("journal")):
            fl.add("journal_missing")
        if not _val(after.get("journal_en")):
            fl.discard("journal_from_en")
        after["quality_flags"] = sorted(fl)
        q = dict(after.get("quality") or {})
        q["flags"] = sorted(fl)
        after["quality"] = q
        doc_quality._record_journal_blocked(os.path.join(base, doc), blocked)
        _W(mp, after)

        np_ = os.path.join(base, doc, "metadata_normalized.json")
        if os.path.isfile(np_):
            nm = _L(np_)
            f = nm.get("fields") or {}
            for field, _v, _s, _w in hits:
                if field in f:
                    f[field] = {"raw": None, "normalized": None, "map": []}
            nm["fields"] = f
            nm["quality_flags"] = after["quality_flags"]
            nm["generated"] = time.strftime("%Y-%m-%d %H:%M")
            _W(np_, nm)

        man.append({"zone": zone, "doc": doc, "files": files})
        rows.append({"zone": zone, "doc": doc, "status": "cleared",
                     "detail": "; ".join("%s=%s(%s)" % (f, v, s) for f, v, s, _w in hits)})

    if a.apply and man:
        mfp = os.path.join(BK, "MANIFEST.json")
        old = _L(mfp)["files"] if os.path.isfile(mfp) else []
        merged = old + [x for x in man if (x["zone"], x["doc"]) not in
                        {(y["zone"], y["doc"]) for y in old}]
        with io.open(mfp, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"task": TASK, "count": len(merged), "files": merged}, f,
                      ensure_ascii=False, indent=1)
        print("MANIFEST: %d 篇" % len(merged))

    with io.open(os.path.join(HERE, "fix_journal_hits_rows.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump({"applied": bool(a.apply), "at": time.strftime("%Y-%m-%d %H:%M"), "rows": rows},
                  f, ensure_ascii=False, indent=1)
    for r in rows:
        print("%-2s %-45s %-14s %s" % (r["zone"], r["doc"], r["status"], r.get("detail", "")))
    print("clear=%d would=%d" % (sum(1 for r in rows if r["status"] == "cleared"),
                                 sum(1 for r in rows if r["status"] == "would_clear")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
