# -*- coding: utf-8 -*-
"""分类 115 FN: (a) keywords_en 已有(字段落位) (b) 日文行解析失败 (c) 无标记; 并估算 FP 风险。"""
import io, json, os, re, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)
from metapy.issue import scan_keywords, collect_source, KW_EXT, _kw_parse
def load_pred(zone, doc):
    rel = "out" if zone == "A" else os.path.join("zones", "zone_b", "out")
    fp = os.path.join(ROOT, rel, doc, "metadata.json")
    return (json.load(io.open(fp, encoding="utf-8")), os.path.join(ROOT, rel, doc)) if os.path.isfile(fp) else (None, None)
def val(m, k):
    v = m.get(k)
    return v.get("value") if isinstance(v, dict) else v
gold = json.load(io.open(os.path.join(ROOT, "coordination/eval/eval16_gold.json"), encoding="utf-8"))
cls = {"a_en_only": [], "b_ja_fail": [], "c_none": []}
fp_risk = []
for d in gold["docs"]:
    pres = (d.get("presence") or {}).get("关键词")
    m, dd = load_pred(d["zone"], d["doc"])
    if m is None: continue
    kw, kwe = val(m, "keywords"), val(m, "keywords_en")
    if pres == "present" and not kw:
        if kwe:
            cls["a_en_only"].append(d["doc"])
        else:
            pages, pdata, _, _ = collect_source(dd, m)
            g = scan_keywords(pdata, pages)
            # 日文标记行?
            ja_line = None
            for p in pages:
                for u in pdata[p]["unified"]:
                    for ln in (u.get("main_text") or "").split("\n"):
                        if re.search(u"キー\\s*ワード|キーワーズ|索引用語|鍵\\s*語", ln):
                            ja_line = ln.strip(); break
                    if ja_line: break
                if ja_line: break
            (cls["b_ja_fail"] if ja_line else cls["c_none"]).append((d["doc"], ja_line))
    if pres in ("absent_in_source", "unknown") and kwe and not kw:
        fp_risk.append(d["doc"])
print("a_en_only:", len(cls["a_en_only"]))
print("b_ja_fail:", len(cls["b_ja_fail"]), cls["b_ja_fail"][:12])
print("c_none:", len(cls["c_none"]), [x[0] for x in cls["c_none"]][:15])
print("FP risk (gold absent but keywords_en 非空):", len(fp_risk), fp_risk[:10])
json.dump(cls, io.open(os.path.join(ROOT,"coordination/tasks/T-20261202-JP-KW-RECALL/fn_class.json"),"w",encoding="utf-8"), ensure_ascii=False, indent=1)
