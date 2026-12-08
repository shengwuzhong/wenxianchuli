# -*- coding: utf-8 -*-
"""按 out/ 的当前 metadata 重新冻结指定 golden 样例（只更新字段值，保留 ws/note 等元信息）。"""
import io
import json
import os
import sys
import datetime

ROOT = os.path.abspath(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
META_KEYS = ("ws", "frozen_by", "frozen_at", "note", "doc")


def main():
    note = sys.argv[1]
    docs = sys.argv[2:]
    for doc in docs:
        fp = os.path.join(ROOT, "golden", "main", doc + ".json")
        sample = json.load(io.open(fp, encoding="utf-8"))
        src = os.path.join(ROOT, "out", doc, "metadata.json")
        if not os.path.isfile(src):
            src = os.path.join(ROOT, "zones", "zone_b", "out", doc, "metadata.json")
        meta = json.load(io.open(src, encoding="utf-8"))
        out = {}
        for k in sorted(meta):
            out[k] = {"value": meta[k]} if not isinstance(meta[k], dict) else meta[k]
        out["metadata"] = meta          # golden.py 需要整份快照做兜底比较
        for k in META_KEYS:
            if k in sample:
                out[k] = sample[k]
        out["note"] = note
        out["frozen_at"] = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
        with io.open(fp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(out, fh, ensure_ascii=False, indent=1, sort_keys=True)
            fh.write("\n")
        print("refroze", doc, "fields:", len(out))


if __name__ == "__main__":
    main()
