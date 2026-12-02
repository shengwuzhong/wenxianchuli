# -*- coding: utf-8 -*-
"""作者条目过滤模拟 v2：规则逐条加，报每一步 flips，并校验「从不丢 gold 命中的条目」。"""
import io, json, os, re, sys, collections
ROOT = r"D:\处理工具\2\multidoc-ocr-compare-main"
sys.path.insert(0, os.path.join(ROOT, "coordination", "eval"))
from eval_16class import fold, load_pred

# ---------- 规则 ----------
_ROLE_PREFIX = re.compile(
    u"^(?:非|正|学|○|◎|名誉会員|名誉|院長|副院長|教授|准教授|講師|助教|部長|課長|主任|"
    u"研究員|技師|医師|Dr\\.|Prof\\.|Mr\\.|Ms\\.)\\s+(?=\\S)")
_AFFIL_CH = re.compile(u"大学|大学院|研究科|学部|学科|研究所|研究センター|センター|機構|"
                       u"株式会社|有限会社|\\(株\\)|（株）|病院|講座|教室|事業部|開発課|"
                       u"工場|支社|本部|生産工|工院|大院|研究院|ラボ|Laborator", re.I)
_PLACE = set("""japan china prchina prc korea taiwan usa uk england france germany india thailand
vietnam singapore malaysia indonesia australia canada italy spain brazil pakistan
shanghai beijing tokyo osaka kyoto nagoya sapporo fukuoka tsukuba suita sendai kobe
yokohama hiroshima nara kanazawa niigata chiba kumamoto okayama nagasaki kagoshima
kotoku koto-ku setagaya bunkyo meguro shinjuku nakano nerima otsu uji hirakata
matsuyama takamatsu tokushima kochi saga oita miyazaki okinawa ibaraki hitachinaka
kyotanabe mahasarakham khonkaen khon kaen bangkok""".split())
_PLACE_RE = re.compile(u"^(?:P\\.?\\s*R\\.?\\s*China|Republic of China|Khon Kaen)$", re.I)
_SECTION = set(u"""緒言 序論 序説 はじめに 手法 方法 実験 結果 考察 結論 謝辞 参考文献 文献
概要 要旨 要約 抄録 目次 目的 原著 総説 解説 特集 設備 企画 司会 以降 一方 利用 摘む
概要 キーワード アブストラクト 教授 年間 日受付 原稿受理""".split())
_SECTION_EN = set("""abstract summary methods method results discussion conclusion
introduction keywords references acknowledgement acknowledgements appendix
senior members president hope worldwide""".split())
_PARTICLE_TAIL = re.compile(u"^[一-鿿々〆]{2,6}[はがをにでともへやの]$")
_BAD_TAIL = re.compile(u"[。、，,]$")
_KATA_ONLY = re.compile(u"^[ァ-ヶー]{2,}$")


def normalize_name(nm):
    """返回清洗后的名字；None 表示丢弃。"""
    s = re.sub(u"[\\s\u3000]+", " ", (nm or "").strip())
    if not s:
        return None
    s2 = _ROLE_PREFIX.sub("", s)
    if s2 != s:
        s = s2.strip()
    low = s.lower()
    if low in _SECTION_EN or s in _SECTION or low in _PLACE or s in _PLACE:
        return None
    if _PLACE_RE.match(s):
        return None
    if _AFFIL_CH.search(s):
        return None
    if _PARTICLE_TAIL.match(s) or _BAD_TAIL.search(s):
        return None
    return s


def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination", "eval", "eval16_gold.json"), encoding="utf-8"))
    rows = []
    bad_drop = []
    for d in gold.get("docs") or []:
        if (d.get("presence") or {}).get("作者") != "present":
            continue
        m, dd = load_pred(d.get("zone"), d.get("doc"))
        if m is None:
            continue
        pv = [(x.get("name") if isinstance(x, dict) else x) for x in (m.get("authors") or [])]
        pv = [x for x in pv if (x or "").strip()]
        if not pv:
            continue
        gv = d.get("authors_normalized") or d.get("authors") or []
        kept, gone = [], []
        for x in pv:
            y = normalize_name(x)
            if y is None:
                gone.append(x)
            else:
                kept.append(y)
        gfold = [fold(x) for x in gv if fold(x)]
        ok0 = sorted(gfold) == sorted(fold(x) for x in pv if fold(x))
        ok1 = sorted(gfold) == sorted(fold(x) for x in kept if fold(x))
        rows.append((d["doc"], ok0, ok1, gone))
        for gx in gone:
            if fold(gx) in set(gfold):
                bad_drop.append((d["doc"], gx))
    n = len(rows)
    a, b = sum(r[1] for r in rows), sum(r[2] for r in rows)
    print("TP=%d  before ok=%d(%.1f%%)  after ok=%d(%.1f%%)" % (n, a, 100.0 * a / n, b, 100.0 * b / n))
    print("ok→fail:", [r[0] for r in rows if r[1] and not r[2]])
    print("fail→ok(%d):" % len([r for r in rows if not r[1] and r[2]]),
          [r[0] for r in rows if not r[1] and r[2]])
    print("误删 gold 条目:", bad_drop[:10])
    print("\n-- 仍未通过的 JUNK 文档（ex 仍在） --")
    for r in rows:
        if not r[2] and r[3]:
            print("  %-36s 剩余丢弃=%s" % (r[0], r[3]))


if __name__ == "__main__":
    main()
