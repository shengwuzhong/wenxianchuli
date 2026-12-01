# -*- coding: utf-8 -*-
"""只把「本任务允许变化的字段」从现值同步进 golden 快照(逐键、可审计)。

允许键: keywords / keywords_normalized / keywords_auto / keywords_source。
其余字段一律不动 —— 存量漂移(datasets/software/funding)留在快照里当基线, 不被掩盖。
"""
import io, json, os, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
ALLOWED = ("keywords", "keywords_normalized", "keywords_auto", "keywords_source")
DOCS = sys.argv[1:]


def main():
    for doc in DOCS:
        sfp = os.path.join(ROOT, "golden", "main", doc + ".json")
        mfp = os.path.join(ROOT, "out", doc, "metadata.json")
        snap = json.load(io.open(sfp, encoding="utf-8"))
        cur = json.load(io.open(mfp, encoding="utf-8"))
        old = snap["metadata"]
        changed = []
        for k in ALLOWED:
            if old.get(k) != cur.get(k):
                changed.append((k, old.get(k), cur.get(k)))
                old[k] = cur.get(k)
        if not changed:
            print("%-42s 无变化" % doc)
            continue
        snap["patched_at"] = time.strftime("%Y-%m-%d %H:%M")
        snap["patch_note"] = ("T-20261202-JP-KW-RECALL: 补原文关键词落位"
                              "(keywords 空→英文原表; 推定词退场)")
        io.open(sfp, "w", encoding="utf-8").write(
            json.dumps(snap, ensure_ascii=False, indent=1))
        print("%-42s 同步 %d 键: %s" % (doc, len(changed), [c[0] for c in changed]))
        for k, b, a in changed:
            print("    %-20s %s -> %s" % (k, json.dumps(b, ensure_ascii=False)[:60],
                                          json.dumps(a, ensure_ascii=False)[:60]))


if __name__ == "__main__":
    main()
