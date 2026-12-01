# -*- coding: utf-8 -*-
"""T-20261201-JP-CITE-BLOCK: 上标型命中的精确率探针。

96 篇「有 ^{n} 上标但双空」的篇里, 上标有两种来源:
  ① 真引文: 句末/动词前, 如「…が多い $^{2)}$．」
  ② 作者机构上标: 作者名后跟序号, 如「前川 透 $^{1}$ 島田隆男 $^{2}$」——
     这不是引文, 混进来会让 linked_refs 指到错误条目(工单要求「参考文献条目准确率不回退」)。
用「所在 Text 块含机构词且块短(<160 字)」当作者块代理判据, 统计两类占比。

用法: python classify_sup.py
"""
import collections
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
WT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, WT)

from metapy.cspan import SUP_LOOSE, _ref_pages  # noqa: E402

ORG = re.compile(u"大学|大学院|研究科|学部|研究所|株式会社|会社|センター|"
                 u"(?i:Inc\\.|Ltd\\.|Univ|Institute|College|Corp)|㈱|（株）|\\(株\\)")
PAGE_RE = re.compile(r"page_(\d+)\.json$")


def main():
    cache = os.path.join(HERE, "probe_cache.json")
    pool = json.load(io.open(cache, encoding="utf-8"))
    docs = [(x["zone"], x["doc"]) for x in pool["命中篇明细"] if x["sup"]]
    print("上标篇 %d" % len(docs))
    cnt = collections.Counter()
    docs_org, docs_clean = [], []
    samples = []
    for z, d in docs:
        base = "out" if z == "A" else os.path.join("zones", "zone_b", "out")
        udir = os.path.join(WT, base, d, "unified")
        if not os.path.isdir(udir):
            continue
        pages = sorted(int(m.group(1)) for m in
                       (PAGE_RE.match(f) for f in os.listdir(udir)) if m)
        pdata = {p: json.load(io.open(os.path.join(udir, "page_%d.json" % p),
                                      encoding="utf-8-sig")) for p in pages}
        rp = set(_ref_pages(pdata, pages))
        n_org = n_clean = 0
        for p in pages:
            if p in rp:
                continue
            for u in pdata[p].get("unified") or []:
                if (u.get("cross_page") or {}).get("role") == "head":
                    continue
                if u.get("type") != "Text":
                    continue
                t = (u.get("main_text") or "")
                if not t.strip():
                    continue
                hs = list(SUP_LOOSE.finditer(t))
                if not hs:
                    continue
                if ORG.search(t) and len(t) < 160:
                    n_org += len(hs)
                    if len(samples) < 8:
                        samples.append((z, d[:34], p, t[:90]))
                else:
                    n_clean += len(hs)
        cnt["org"] += n_org
        cnt["clean"] += n_clean
        if n_org and not n_clean:
            docs_org.append([z, d])
        elif n_clean:
            docs_clean.append([z, d])
    print("上标条数: 作者块 %d / 正文块 %d（总 %d）"
          % (cnt["org"], cnt["clean"], cnt["org"] + cnt["clean"]))
    print("全为作者块的篇: %d ；至少一条正文块上标的篇: %d" % (len(docs_org), len(docs_clean)))
    print("\n作者块样例:")
    for s in samples:
        print("  %s %-34s p%d %r" % (s[0], s[1], s[2], s[3]))
    json.dump({"org": cnt["org"], "clean": cnt["clean"],
               "docs_org_only": docs_org, "docs_clean": docs_clean},
              io.open(os.path.join(HERE, "sup_classify.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
