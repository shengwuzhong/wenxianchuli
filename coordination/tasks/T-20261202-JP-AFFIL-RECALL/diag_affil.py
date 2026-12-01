# -*- coding: utf-8 -*-
"""机构 FN/FP 诊断: gold 295 篇里 pred 空/误填的篇, 附首页文本行。"""
import io, json, os, re, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, ROOT)


def load(zone, doc):
    rel = "out" if zone == "A" else os.path.join("zones", "zone_b", "out")
    fp = os.path.join(ROOT, rel, doc, "metadata.json")
    return (json.load(io.open(fp, encoding="utf-8")), os.path.join(ROOT, rel, doc)) if os.path.isfile(fp) else (None, None)


def val(m, k):
    v = m.get(k)
    return v.get("value") if isinstance(v, dict) else v


def first_page_lines(dd, n=1):
    out = []
    udir = os.path.join(dd, "unified")
    for p in range(n):
        fp = os.path.join(udir, "page_%d.json" % p)
        if not os.path.isfile(fp):
            continue
        j = json.load(io.open(fp, encoding="utf-8"))
        blocks = [u for u in j["unified"] if (u.get("main_text") or "").strip()]
        blocks.sort(key=lambda u: (u["box"][1], u["box"][0]))
        for u in blocks:
            for ln in (u["main_text"] or "").split("\n"):
                if ln.strip():
                    out.append((u.get("type"), ln.strip()))
    return out


def main():
    gold = json.load(io.open(os.path.join(ROOT, "coordination/eval/eval16_gold.json"), encoding="utf-8"))
    fn, fp_ = [], []
    for d in gold["docs"]:
        pres = (d.get("presence") or {}).get("机构")
        m, dd = load(d["zone"], d["doc"])
        if m is None:
            continue
        pred = val(m, "affiliations") or []
        if pres == "present" and not pred:
            fn.append((d["zone"], d["doc"], d.get("affiliations"), first_page_lines(dd, 1)))
        elif pres in ("absent_in_source", "unknown") and pred:
            fp_.append((d["zone"], d["doc"], pred))
    print("FN=%d FP=%d" % (len(fn), len(fp_)))
    for z, doc, g, lines in fn[:8]:
        print("=" * 20, z, doc)
        print("  gold:", json.dumps(g, ensure_ascii=False)[:140])
        for ty, ln in lines[:26]:
            print("   [%s] %s" % (ty, ln[:100]))
    print("\n--- FP ---")
    for z, doc, p in fp_:
        print(z, doc, json.dumps(p, ensure_ascii=False)[:160])
    json.dump({"fn": [[z, d] for z, d, _, _ in fn], "fp": [[z, d, p] for z, d, p in fp_]},
              io.open(os.path.join(ROOT, "coordination/tasks/T-20261202-JP-AFFIL-RECALL/affil_fn_fp.json"),
                      "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
