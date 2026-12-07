# -*- coding: utf-8 -*-
"""T-20261207-AUTHOR-AFFIL-40: 作者/机构各 40 篇值错分类（只读）。

输入 CSV 的 gold/pred 都是「全角逗号分隔的伪 Python 列表」字符串，这里用正则取元素，
归一（去空格/全半角/邮编地址）后算：命中率、漏、多、粘连，再按规则给错因，最后人工复核。
"""
import collections
import csv
import io
import os
import re
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
SRC = os.path.join(ROOT, "coordination", "eval", "tasks_inputs", "author_affil_targets.csv")
OUT_A = os.path.join(ROOT, "coordination", "eval", "author_40_review.csv")
OUT_F = os.path.join(ROOT, "coordination", "eval", "affil_40_review.csv")

RE_ITEM = re.compile(u"'([^']*)'")
RE_AFFIL_WORD = re.compile(u"大学|大学院|株式会社|研究所|センター|学部|研究科|専攻|学校|庁|協会|学会|会社|機構|研究院|Laborator|Univ|College|Inc\\.")
RE_ADDR = re.compile(u"〒|\\d{3}-\\d{4}|東京都|大阪|市|区|町|丁目|番地")
RE_EN = re.compile(r"[A-Za-z]{3,}")


def parse(cell):
    """从伪列表里取元素：优先 'name': '...'（dict 串），否则取所有引号串。"""
    names = re.findall(u"'name':\\s*'([^']*)'", cell)
    if names:
        return [n for n in names if n.strip()]
    items = [x for x in RE_ITEM.findall(cell) if x.strip() and x.strip() not in ("name", "markers")]
    return items


def norm(s):
    s = unicodedata.normalize("NFKC", s or "")
    s = re.sub(u"[〒\\s　・,，.。、]", "", s)
    s = re.sub(u"\\d{3}-?\\d{4}", "", s)
    return s


def classify(kind, gold, pred):
    g = [norm(x) for x in gold if norm(x)]
    p = [norm(x) for x in pred if norm(x)]
    gs, ps = set(g), set(p)
    hit = gs & ps
    miss, extra = gs - ps, ps - gs
    raw_p = pred
    # ---- 规则 ----
    tag = []
    if not p:
        tag.append("未抽到")
    elif not hit:
        # 完全没有交集：串味 or 全错
        if any(g0 and g0[:4] in "".join(p) for g0 in g[:1]):
            tag.append("截断/粘连")
        else:
            tag.append("取错块/邻篇串味")
    else:
        if len(gs) > len(ps):
            tag.append("漏切（gold %d → pred %d）" % (len(gs), len(ps)))
        if extra:
            tag.append("多出 %d 项" % len(extra))
    # 空格逐字（人名被拆）
    if kind == "作者" and any(re.match(u"^\\S( \\S)+$", r) for r in raw_p):
        tag.append("姓名逐字拆开")
    if kind == "作者" and any(RE_AFFIL_WORD.search(r) for r in raw_p):
        tag.append("机构串残留")
    if kind == "机构":
        if any(len(RE_AFFIL_WORD.findall(r)) >= 2 for r in raw_p):
            tag.append("多机构粘连")
        if any(RE_ADDR.search(r) and not RE_ADDR.search(gx) for r in raw_p for gx in g):
            tag.append("地址残留")
        if any(RE_EN.search(r) for r in raw_p) and not any(RE_EN.search(x) for x in g):
            tag.append("英日不一致")
    # 英文名替代日文名：pred 全拉丁、gold 以汉字/假名为主（与是否有交集无关）
    if p and all(RE_EN.search(r) and not re.search(u"[ぁ-ヶ一-鿿]", r) for r in p) \
            and sum(1 for x in g if re.search(u"[ぁ-ヶ一-鿿]", x)) * 2 > max(1, len(g)):
        if "英文名替代日文名" not in tag:
            tag.append("英文名替代日文名")
    return {
        "gold_n": len(gs), "pred_n": len(ps), "hit": len(hit),
        "miss": sorted(miss)[:6], "extra": sorted(extra)[:6],
        "tag": "；".join(tag) if tag else "值级差异（顺序/写法）",
        "extra_n": len(extra),
    }


FIX = {
    "取错块/邻篇串味": "版面",
    "未抽到": "看源（可能版面/源缺失）",
    "漏切": "规则",
    "多机构粘连": "规则",
    "地址残留": "规则",
    "英日不一致": "规则",
    "英文名替代日文名": "规则",
    "姓名逐字拆开": "规则",
    "截断/粘连": "规则",
    "多出": "规则",
    "英文名替代日文名": "规则",
    "值级差异": "归一",
}
PRIORITY = ["未抽到", "英文名替代日文名", "取错块/邻篇串味", "多机构粘连", "地址残留", "英日不一致", "漏切", "截断/粘连", "姓名逐字拆开", "多出", "值级差异"]


def pick_primary(tag, kind):
    toks = [t.split("（")[0] for t in tag.split("；")]
    toks = ["多出" if t.startswith("多出") else t for t in toks]
    for p in PRIORITY:
        if p in toks:
            return p
    return toks[0] if toks else "值级差异"


def load_pred(doc, zone):
    """输入 CSV 的 pred 列只截到 120 字，必须回产物读真实值。"""
    import json
    for base in (os.path.join(ROOT, "out"), os.path.join(ROOT, "zones", "zone_b", "out")):
        mp = os.path.join(base, doc, "metadata.json")
        if os.path.isfile(mp):
            m = json.load(io.open(mp, encoding="utf-8"))
            auth = [a.get("name") or "" for a in (m.get("authors") or [])]
            aff = []
            for a in (m.get("affiliations") or []):
                if isinstance(a, str):
                    aff.append(a)
                elif isinstance(a, dict):
                    aff.append(a.get("value") or a.get("name") or "")
            return [x for x in auth if x.strip()], [x for x in aff if x and x.strip()]
    return [], []


def main():
    rows = list(csv.DictReader(io.open(SRC, encoding="utf-8-sig")))
    out = {"作者": [], "机构": []}
    for r in rows:
        kind = r["class"].strip()
        gold = parse(r["gold"])
        pa, pf = load_pred(r["doc"].strip(), r["zone"].strip())
        pred = pa if kind == "作者" else pf
        c = classify(kind, gold, pred)
        primary = pick_primary(c["tag"], kind)
        c["primary"] = primary
        c["fix"] = FIX.get(primary, "待定")
        out[kind].append({
            "doc": r["doc"].strip(), "zone": r["zone"].strip(),
            "gold_n": c["gold_n"], "pred_n": c["pred_n"], "hit": c["hit"],
            "tag": c["tag"], "miss": " | ".join(c["miss"]), "extra": " | ".join(c["extra"]),
            "primary": c.get("primary", ""), "fix": c.get("fix", ""),
            "gold": " | ".join(gold)[:300], "pred": " | ".join(pred)[:300],
        })
    cols = ["doc", "zone", "gold_n", "pred_n", "hit", "primary", "fix", "tag", "miss", "extra", "gold", "pred"]
    for kind, path in (("作者", OUT_A), ("机构", OUT_F)):
        with io.open(path, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols)
            w.writeheader()
            for x in out[kind]:
                w.writerow(x)
        c = collections.Counter(x["primary"] for x in out[kind])
        fx = collections.Counter(x["fix"] for x in out[kind])
        print("==", kind, len(out[kind]), "篇 ->", os.path.basename(path))
        for k, n in c.most_common():
            print("   %-24s %d" % (k, n))
        print("   可修性:", dict(fx))
        print("   gold 总 %d / pred 总 %d / 命中 %d" % (
            sum(x["gold_n"] for x in out[kind]), sum(x["pred_n"] for x in out[kind]),
            sum(x["hit"] for x in out[kind])))


if __name__ == "__main__":
    main()
