# -*- coding: utf-8 -*-
"""作者串过滤原型：先在存量 metadata.json 上模拟，看能不能到 60%，且不误删真名。"""
import io, json, os, re, sys, collections

ROOT = r"D:\处理工具\2\multidoc-ocr-compare-main"
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
from eval_16class import fold, load_pred

# ---- 候选过滤器 ----
_COUNTRY = set("""japan china prchina prc korea korea taiwan usa uk england france germany
india thailand vietnam singapore malaysia indonesia australia canada italy spain brazil
shanghai beijing tokyo osaka kyoto nagoya sapporo fukuoka tsukuba suita sendai kobe
yokohama hiroshima nara kanazawa niigata chiba kumamoto okayama nagasaki kagoshima
kotoku setagaya bunkyo meguro shinjuku nakano nerima otsu uji hirakata suita
matsuyama takamatsu tokushima kochi saga oita miyazaki okinawa""".split())

_SECTION = set(u"""緒言 序論 序説 はじめに 手法 方法 実験 結果 考察 結論 謝辞 参考文献 文献
概要 要旨 要約 抄録 目次 abstract summary keywords introduction methods results discussion
conclusion references acknowledgements appendix キーワード アブストラクト""".split())

_PARTICLE_TAIL = re.compile(u"^[一-鿿々〆]{1,5}[はがをにでともへやの]$")


def drop_reason(nm):
    s = re.sub(u"[\\s\u3000]", "", nm or "")
    if not s:
        return "empty"
    low = s.lower()
    if low in _COUNTRY or (re.fullmatch(r"[A-Za-z]{3,14}", s) and low in _COUNTRY):
        return "place"
    if s.lower() in _SECTION or s in _SECTION:
        return "section"
    if _PARTICLE_TAIL.match(s):
        return "sentence"
    return None


def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"), encoding="utf-8"))
    rows, drop_cnt = [], collections.Counter()
    dropped = []
    for d in gold.get("docs") or []:
        pres = d.get("presence") or {}
        if pres.get("作者") != "present":
            continue
        m, dd = load_pred(d.get("zone"), d.get("doc"))
        if m is None:
            continue
        pa = m.get("authors") or []
        pv = [(x.get("name") if isinstance(x, dict) else x) for x in pa]
        pv = [x for x in pv if (x or "").strip()]
        if not pv:
            continue
        gv = d.get("authors_normalized") or d.get("authors") or []
        gset = set(fold(x) for x in gv if fold(x))
        kept, gone = [], []
        for x in pv:
            r = drop_reason(x)
            if r:
                drop_cnt[r] += 1
                gone.append(x)
                if fold(x) in gset:
                    dropped.append((d["doc"], x, r, "GOLD!"))
            else:
                kept.append(x)
        ok0 = sorted(fold(x) for x in gv if fold(x)) == sorted(fold(x) for x in pv if fold(x))
        ok1 = sorted(fold(x) for x in gv if fold(x)) == sorted(fold(x) for x in kept if fold(x))
        rows.append((d["doc"], ok0, ok1, gone))
    n = len(rows)
    print("TP=%d  原始ok=%d(%.1f%%)  过滤后ok=%d(%.1f%%)" % (
        n, sum(r[1] for r in rows), 100.0 * sum(r[1] for r in rows) / n,
        sum(r[2] for r in rows), 100.0 * sum(r[2] for r in rows) / n))
    print("丢弃:", dict(drop_cnt))
    print("翻转 ok→fail:", [r[0] for r in rows if r[1] and not r[2]])
    print("翻转 fail→ok:", len([r for r in rows if not r[1] and r[2]]))
    print("误删 gold 内条目:", dropped[:20])
    print("\n-- 仍未修的 fail 样例 --")
    for r in rows:
        if not r[2]:
            pass


if __name__ == "__main__":
    main()
