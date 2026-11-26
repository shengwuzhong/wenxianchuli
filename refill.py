# -*- coding: utf-8 -*-
"""refill.py — 二次收敛·只填空回刷(2026-11-19 上游, 2026-11-26 移植): 新本事安全兑现到老数据,
不重跑全链。

做法: 对每个文档重跑 front/abs/issue 拿到"新本事视角的值", 但**只把当前为空的字段
写上**; 已有值的字段一律恢复原值(含 confidence 证据)——阶段重跑可能已把它覆写,
这里强制盖回。结构性豁免同样保留: 旧值 confidence.source 为 volume_only(原文不编
期号)/ web_record(联网回填)时, 即使值为空也不填——那不是抽不出, 是不该有。

安全标准(配合 meta_diff.py): 跑前 snapshot, 跑后 diff——所有变更必须是
"空 → 有值"; 出现 "有值 → 变化" 即为工具 bug, 立即从快照还原。

本库新增(-- 相对上游):
  - 每篇跑前把 metadata.json 复制成 `<doc>/_metadata_pre_refill.json`; 阶段抛异常时
    直接把旧文件原样盖回(上游只保证正常路径, 异常路径会留下半写状态)。
  - 支持 --ws(口径同 golden/meta_diff), 保留 --root 兼容旧用法。

用法:
  python refill.py                              # 主工作区(out/)
  python refill.py --ws main --docs 00005_jjsrt_46_4_46_400
  python refill.py --root E:/jp_corpus          # 直接给语料根
"""
import argparse
import io
import json
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from metapy.front import front_doc
from metapy.abs import abstract_doc
from metapy.issue import issue_doc

HERE = os.path.dirname(os.path.abspath(__file__))
PRE_RUN_NAME = "_metadata_pre_refill.json"

FIELDS = ("title", "title_en", "journal", "journal_en", "year", "volume", "issue",
          "pages", "abstract", "abstract_en", "keywords", "keywords_en",
          "authors", "affiliations")
# web_record 在本库暂无生产者(联网回填模块未移植), 保留在豁免表里是为了兼容
# 历史归档与其它库的产物: 见到这个来源就说明"当初就不该有值", 不该被本次回刷填上。
KEEP_SRC = ("volume_only", "web_record")


def _empty(v):
    if isinstance(v, dict):
        v = v.get("value")
    return v is None or v == "" or v == [] or v == {}


def _keep_old(old_field):
    """旧值该保留吗: 有值 → 保留; 空但来源是结构性豁免(volume_only/web_record) → 也保留。"""
    if not _empty(old_field):
        return True
    if isinstance(old_field, dict):
        return ((old_field.get("confidence") or {}).get("source")) in KEEP_SRC
    return False


def _write(fp, obj):
    with io.open(fp, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(obj, ensure_ascii=False, indent=1))


def refill_doc(doc, out_root):
    """单篇: 重跑三阶段 → 只合并空字段。

    返回 (changed, err): changed = {字段: [旧, 新]}(仅实际填上的);
    err 非空表示阶段抛异常, 此时 metadata.json 已原样盖回, changed 为空。
    """
    fp = os.path.join(out_root, doc, "metadata.json")
    if not os.path.exists(fp):
        return None, None
    try:
        old = json.load(io.open(fp, encoding="utf-8"))
    except Exception as ex:
        return None, "读 metadata 失败: %s" % ex
    try:
        shutil.copy2(fp, os.path.join(out_root, doc, PRE_RUN_NAME))
    except Exception:
        pass
    before = {k: old.get(k) for k in FIELDS}
    try:
        for fn in (front_doc, abstract_doc, issue_doc):
            fn(doc, out_root)                   # 阶段自写盘(可能覆写旧值)
        new = json.load(io.open(fp, encoding="utf-8"))
    except Exception as ex:
        _write(fp, old)                         # 异常路径: 原样盖回, 不留半写状态
        return {}, "%s: %s" % (type(ex).__name__, str(ex)[:120])
    merged = dict(new)
    changed = {}
    for k in FIELDS:
        ov, nv = before.get(k), new.get(k)
        if _keep_old(ov):
            if k in old:
                merged[k] = old[k]              # 有值/豁免: 强制盖回旧值
        elif _empty(ov):
            if not _empty(nv):                  # 空 → 有值: 采用新本事
                changed[k] = [ov, nv]           # merged[k] 已是 nv
    dirty = (changed
             or any(merged.get(k) != new.get(k) for k in FIELDS))
    if dirty:
        _write(fp, merged)
    return changed, None


def _selftest():
    """合并纪律冒烟: 只填空/不盖旧/豁免源保留。不触网不碰真库。"""
    ok1 = (_keep_old({"value": "X", "confidence": {}})              # 有值保留
           and _keep_old({"value": None, "confidence": {"source": "volume_only"}})
           and _keep_old({"value": None, "confidence": {"source": "web_record"}})
           and not _keep_old({"value": None, "confidence": {"source": "regex"}})
           and not _keep_old({"value": ""})
           and not _keep_old(None)
           and _keep_old(["著者名"])                                  # 列表有值保留
           and not _keep_old([]))
    print("refill selftest: %s" % ("PASS" if ok1 else "FAIL"))
    return ok1


def _out_root(a):
    if a.root:
        return os.path.join(a.root, "out")
    import workspaces
    try:
        root, name, src = workspaces.resolve_ws_root(explicit=a.ws, here=HERE)
    except ValueError as e:
        raise SystemExit(str(e))
    if a.ws is not None or root:
        print("[工作区] %s (%s) · 来源 %s" % (name, root or HERE, src))
    return os.path.join(root, "out") if root else os.path.join(HERE, "out")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="", help="语料根(含 out/); 与 --ws 二选一")
    ap.add_argument("--ws", default=None, help="工作区名或路径(口径同 golden/meta_diff)")
    ap.add_argument("--docs", default="")
    a = ap.parse_args()
    out_root = _out_root(a)
    if not os.path.isdir(out_root):
        raise SystemExit("无此目录: %s" % out_root)
    if a.docs:
        docs = [d.strip() for d in a.docs.split(",") if d.strip()]
    else:
        docs = sorted(d for d in os.listdir(out_root)
                      if os.path.isdir(os.path.join(out_root, d))
                      and os.path.exists(os.path.join(out_root, d, "metadata.json")))
    n_fill, n_docs, n_err = 0, 0, 0
    for i, d in enumerate(docs, 1):
        ch, err = refill_doc(d, out_root)
        if err:
            n_err += 1
            print("err  %s: %s" % (d, err))
        elif ch:
            n_docs += 1
            n_fill += len(ch)
            print("fill %s: %s" % (d, ", ".join(sorted(ch))))
        if i % 100 == 0:
            print("... %d/%d" % (i, len(docs)))
    print("== 只填空回刷完成: %d 篇被补, 共填 %d 个空字段 / 总 %d 篇 (异常 %d 篇) ==" % (
        n_docs, n_fill, len(docs), n_err))


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "selfcheck":
        raise SystemExit(0 if _selftest() else 1)
    main()
