#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-20261130-NER-COVERAGE 同分母前后对比（只读）。

难点: 补跑是分批推进的, 没有「全库 before」快照。但 backfill_ner.py 在写之前把
metadata.json / ner_lite_audit.json 逐字节复制到了
coordination/backups/T-20261130-NER-COVERAGE/<区>/<doc>/, 所以对**每一篇**都能取到
它自己的 before:
    有备份 -> 备份里那两个文件就是该篇未跑前的原样
    无备份 -> 该篇未被写过, before == after
因此可以在 1990 这个固定分母上精确重建 before, 不拿工单 16:32 的旧值凑。

覆盖报两种口径(与 diag_ner.py 一致):
  严格 `llm_completed` —— 有正文块、批次全成功、无丢弃; 25 篇 blocks=0 的永不为真
  宽   `batches>0`    —— LLM 真被调用过(哪怕最后丢弃了命中)

产出报三键条数与有值篇数: 覆盖提升本身不是成绩, 实体条数才是。
"""
from __future__ import print_function

import io
import json
import os
import sys

ROOT = "D:/处理工具/2/multidoc-ocr-compare-main"
WT = os.path.join(ROOT, ".worktrees", "workbuddy")
ZR = (("A", "out"), ("B", os.path.join("zones", "zone_b", "out")))
BK = os.path.join(WT, "coordination", "backups", "T-20261130-NER-COVERAGE")
KEYS = ("funding", "software", "datasets")


def L(p):
    try:
        with io.open(p, encoding="utf-8-sig") as fh:
            return json.load(fh)
    except Exception:
        return None


def main():
    tot = 0
    n_bk = 0
    strict_b = strict_a = wide_b = wide_a = 0
    kb = dict((k, 0) for k in KEYS)
    ka = dict((k, 0) for k in KEYS)
    db = dict((k, 0) for k in KEYS)
    da = dict((k, 0) for k in KEYS)
    any_b = any_a = 0
    for z, rel in ZR:
        base = os.path.join(ROOT, rel)
        nerd = os.path.join(os.path.dirname(base), "out_llm_trial", "fds_extract", "ner_lite")
        for d in sorted(os.listdir(base)):
            meta_fp = os.path.join(base, d, "metadata.json")
            if not os.path.isfile(meta_fp):
                continue
            tot += 1
            after = L(meta_fp) or {}
            bkp = os.path.join(BK, z, d, "metadata.json")
            has_bk = os.path.isfile(bkp)
            before = (L(bkp) or {}) if has_bk else after
            n_bk += int(has_bk)

            aud = L(os.path.join(nerd, d, "ner_lite_audit.json")) or {}
            aud_b = (L(os.path.join(BK, z, d, "ner_lite_audit.json")) or {}) if has_bk else aud
            ca, cb = (aud.get("counts") or {}), (aud_b.get("counts") or {})
            strict_a += int(bool(aud.get("llm_completed")))
            strict_b += int(bool(aud_b.get("llm_completed")))
            wide_a += int(bool(aud.get("model") is not None and ca.get("batches")))
            wide_b += int(bool(aud_b.get("model") is not None and cb.get("batches")))

            for k in KEYS:
                kb[k] += len(before.get(k) or [])
                ka[k] += len(after.get(k) or [])
                db[k] += int(bool(before.get(k)))
                da[k] += int(bool(after.get(k)))
            any_b += int(any(before.get(k) for k in KEYS))
            any_a += int(any(after.get(k) for k in KEYS))

    print(u"分母 %d 篇; 有备份(补跑写过) %d 篇" % (tot, n_bk))
    print(u"\nA. LLM 层覆盖(同分母 %d)" % tot)
    print(u"   严格 llm_completed : %4d -> %4d   %5.2f%% -> %5.2f%%   (%+d 篇, %+.2f pt)"
          % (strict_b, strict_a, 100.0 * strict_b / tot, 100.0 * strict_a / tot,
             strict_a - strict_b, 100.0 * (strict_a - strict_b) / tot))
    print(u"   宽   batches>0     : %4d -> %4d   %5.2f%% -> %5.2f%%   (%+d 篇, %+.2f pt)"
          % (wide_b, wide_a, 100.0 * wide_b / tot, 100.0 * wide_a / tot,
             wide_a - wide_b, 100.0 * (wide_a - wide_b) / tot))
    print(u"\nB. 实体产出")
    for k in KEYS:
        print(u"   %-9s 条数 %4d -> %4d (%+d)   有值篇数 %4d -> %4d (%+d)"
              % (k, kb[k], ka[k], ka[k] - kb[k], db[k], da[k], da[k] - db[k]))
    print(u"   三键合计   条数 %4d -> %4d (%+d)   至少一键有值 %4d -> %4d (%+d)"
          % (sum(kb.values()), sum(ka.values()), sum(ka.values()) - sum(kb.values()),
             any_b, any_a, any_a - any_b))
    return 0


if __name__ == "__main__":
    sys.exit(main())
