# -*- coding: utf-8 -*-
"""全量去噪审计: 对本次回刷的 704 篇逐条查「像正文的假词条」。

判据(宽进严出, 只用于定位, 不算判定):
  J1 含句末标点 。．;  J2 含括注「」『』（）（可能合法, 单列）;  J3 以助词/活用结尾(は/が/を/に/で/と/ば/たら);
  J4 CJK 词条 > 40 字;  J5 以 また/なお/しかし/さらに 开头。
"""
import io, json, os, re, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

J5 = re.compile(u"^(?:また|なお|しかし|さらに|そして|また、|及び|および|ならびに)")
J3 = re.compile(u"(?:は|が|を|に|で|と|ば|たら|ながら|ので|ため)$")


def is_cjk(s):
    return bool(re.search(u"[\\u3040-\\u30ff\\u4e00-\\u9fff]", s))


def main():
    man = json.load(io.open(os.path.join(ROOT, "coordination/backups/T-20261202-JP-KW-RECALL/MANIFEST.json"),
                            encoding="utf-8"))
    bad = []
    n_items = 0
    for x in man["files"]:
        base = os.path.join(ROOT, "out" if x["zone"] == "A" else os.path.join("zones", "zone_b", "out"), x["doc"])
        m = json.load(io.open(os.path.join(base, "metadata.json"), encoding="utf-8"))
        for it in (m.get("keywords") or []):
            n_items += 1
            t = str(it).strip()
            why = []
            if re.search(u"[。．]", t):
                why.append("J1_句末")
            if J5.match(t):
                why.append("J5_接续词")
            if is_cjk(t) and len(t) > 40:
                why.append("J4_超长")
            if is_cjk(t) and len(t) > 12 and J3.search(t):
                why.append("J3_助词尾")
            if why:
                bad.append({"zone": x["zone"], "doc": x["doc"], "item": t[:80], "why": why})
    print("回刷 %d 篇 · 词条 %d 条 · 命中疑似假词条 %d 条（%.2f%%）"
          % (len(man["files"]), n_items, len(bad), 100.0 * len(bad) / max(1, n_items)))
    from collections import Counter
    c = Counter(w for b in bad for w in b["why"])
    print("判据分布:", dict(c))
    for b in bad[:20]:
        print("  %-4s %-40s %-50s %s" % (b["zone"], b["doc"][:40], b["item"][:50], ",".join(b["why"])))
    json.dump(bad, io.open(os.path.join(ROOT, "coordination/tasks/T-20261202-JP-KW-RECALL/junk_audit.json"),
                           "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
