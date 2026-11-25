#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""NDLOCR-Lite 影子渠道: 只对照, 不并入 CH 三元组。

为什么不进 CH: CH 是硬编码三元组(gui/merge_out/unify/local_task_window), 且 unify.py 的
平手裁决按 CH 顺序取第一个(unify.py:73) —— 插入第 4 渠道会改变既有 502 篇的 unified 结果。
所以本工具把 NDLOCR 产物一律写到 coordination/shadow/<doc>/, 与 out/ 完全隔离。

子命令:
  inspect            打印 ndlocr 原始 JSON 的字段形状(首次适配用)
  convert            原始 JSON -> page_N.json(归一化 0-1, 免标定)
  compare            与 unified/ 逐页对照, 出 report.md / report.json
  run                调 ndlocr-lite 跑页图, 再 convert + compare

口径声明: char_dice 与 order_lcs 都是"顺序"或"字符集"单侧指标, 不等价于准确率;
本工具不判断谁对, 只回答"NDLOCR 与现有产物差在哪、差多少"。
"""
import argparse
import collections
import io
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHADOW = os.path.join(ROOT, "coordination", "shadow")
DEFAULT_REPO = os.path.join(os.path.dirname(ROOT), "_thirdparty", "ndlocr-lite")
FFFD = u"\ufffd"
PUA = re.compile(u"[\ue000-\uf8ff]")


# ---------------- 通用 ----------------
def _load(fp):
    with io.open(fp, encoding="utf-8", errors="ignore") as fh:
        return json.load(fh)


def _dump(fp, obj):
    os.makedirs(os.path.dirname(fp), exist_ok=True)
    with io.open(fp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1)


def _now():
    import datetime
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _squash(s):
    return re.sub(r"\s+", "", s or "")


_TAG = re.compile(r"<[^>]{1,400}>")


def strip_tags(s):
    """去掉表格/公式的标记: unified 的表格是 <table><tr><td>…, 直接数字符会把标记算成正文
    (一个空单元格就占 9 字符), 与 NDLOCR 的行级纯文本不可比。"""
    return _TAG.sub("", s or "")


def bigram_dice(a, b):
    """整页字符 bigram 集合 dice: 只看"读到了哪些字", 不看顺序。"""
    A = {a[i:i + 2] for i in range(len(a) - 1)}
    B = {b[i:i + 2] for i in range(len(b) - 1)}
    if not A or not B:
        return 0.0
    return 2.0 * len(A & B) / (len(A) + len(B))


def _pair_dice(a, b):
    """块级相似度: 与 pipeline_io._gdice 同口径(去空白 bigram dice)。"""
    A = {a[i:i + 2] for i in range(len(a) - 1)}
    B = {b[i:i + 2] for i in range(len(b) - 1)}
    if not A or not B:
        return 0.0
    return 2.0 * len(A & B) / (len(A) + len(B))


def _center(b):
    x0, y0, x1, y1 = b["box"]
    return (x0 + x1) / 2.0, (y0 + y1) / 2.0


def _map_lines(lines, blocks, tol=40.0):
    """每个 NDLOCR 行 -> 它落在哪个 unified 块里(中心命中优先, 否则取最近块, 容差 tol 像素)。
    返回 (seq, n_miss)。粒度不同(行 vs 段)时, 只能靠这种归属关系比"序", 不能直接比块序列。"""
    seq, miss = [], 0
    for ln in lines:
        cx, cy = _center(ln)
        hit = None
        for i, b in enumerate(blocks):
            x0, y0, x1, y1 = b["box"]
            if x0 - 2 <= cx <= x1 + 2 and y0 - 2 <= cy <= y1 + 2:
                hit = i
                break
        if hit is None and blocks:
            best = min((( (_center(b)[0] - cx) ** 2 + (_center(b)[1] - cy) ** 2 ) ** 0.5, i)
                       for i, b in enumerate(blocks))
            if best[0] <= tol:
                hit = best[1]
        if hit is None:
            miss += 1
        else:
            seq.append(hit)
    return seq, miss


def order_mono(seq):
    """保序度 = 1 - 逆序对/最大逆序对。1=与 unified 同序, 0=完全反序。
    同块多行不算逆序(粒度差异), 只惩罚"本该在前面的块被排到后面"。"""
    n = len(seq)
    if n < 2:
        return None
    inv = 0
    for i in range(n):
        for j in range(i + 1, n):
            if seq[i] > seq[j]:
                inv += 1
    return 1.0 - inv / float(n * (n - 1) / 2)


def _box_from_any(b):
    """把 NDLOCR 的 boundingBox 归一成 [x0,y0,x1,y1]。
    实测形状: 四角点 [[x,y],[x,y],[x,y],[x,y]](左上/右上/左下/右下);
    兼容: [x,y,w,h] 与 [x1,y1,x2,y2]。"""
    if not isinstance(b, (list, tuple)) or not b:
        return None
    if isinstance(b[0], (list, tuple)):  # 多边形/四角点
        pts = [(float(p[0]), float(p[1])) for p in b if isinstance(p, (list, tuple)) and len(p) >= 2]
        if not pts:
            return None
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        return [min(xs), min(ys), max(xs), max(ys)]
    if len(b) == 4 and all(isinstance(v, (int, float)) for v in b):
        x, y, a, c = [float(v) for v in b]
        if a > x and c > y:      # 已是 xyxy
            return [x, y, a, c]
        return [x, y, x + a, y + c]  # xywh
    return None


def _parse_ndl_page(j):
    """解析 ndlocr-lite 单页 JSON -> (w, h, [block])。block: box 像素 + text + vertical。
    实测结构: {"contents": [[{boundingBox, id, isVertical, text, isTextline, confidence}]], "imginfo": {...}}"""
    w = h = None
    info = j.get("imginfo") if isinstance(j, dict) else None
    if isinstance(info, dict):
        w, h = info.get("img_width"), info.get("img_height")
    groups = j.get("contents") if isinstance(j, dict) else None
    items = []
    if isinstance(groups, list):
        for grp in groups:
            if isinstance(grp, list):
                items.extend([e for e in grp if isinstance(e, dict)])
            elif isinstance(grp, dict):
                items.append(grp)
    if not items:  # 兜底: 老结构里可能直接是 {"blocks": [...]}
        items = _find_boxes(j)
        items = [dict(n["node"], _box_hint=n["box"]) for n in items]
    blocks = []
    for seq, e in enumerate(items):
        text = (e.get("text") or e.get("TEXT") or "").strip()
        box = _box_from_any(e.get("boundingBox") or e.get("BOX") or e.get("bbox") or e.get("_box_hint"))
        if not text or not box:
            continue
        v = e.get("isVertical")
        vertical = None if v is None else str(v).lower() == "true"
        oid = e.get("id")
        blocks.append({"box": box, "text": text, "vertical": vertical,
                       "order": float(oid) if isinstance(oid, (int, float)) else float(seq)})
    blocks.sort(key=lambda b: b["order"])
    return w, h, blocks


def vshare(blocks):
    """竖排块占比(纯几何: 高 > 1.5×宽)。两侧用同一判据才可比 —— 引擎自报的 isVertical
    另走 vflag(), 不混进这条。"""
    cand = [b for b in blocks if len(_squash(b.get("text"))) >= 6 and b.get("box")
            and (b["box"][2] - b["box"][0]) > 0]
    if not cand:
        return None, 0
    v = [b for b in cand
         if (b["box"][3] - b["box"][1]) > 1.5 * (b["box"][2] - b["box"][0])]
    return len(v) / float(len(cand)), len(cand)


def vflag(blocks):
    """引擎自报 isVertical 的占比(只有 NDLOCR 侧有), 用作与几何判据的交叉参考。"""
    cand = [b for b in blocks if len(_squash(b.get("text"))) >= 6 and b.get("vertical") is not None]
    if not cand:
        return None
    return len([b for b in cand if b["vertical"]]) / float(len(cand))


# ---------------- 原始 JSON 解析(自适应) ----------------
def _looks_like_box(v):
    return isinstance(v, (list, tuple)) and len(v) == 4 and all(
        isinstance(x, (int, float)) for x in v)


def _find_boxes(node, path="", acc=None, depth=0):
    """递归找出所有"带文本框"的节点, 用于 inspect 与 convert 两种 schema 兜底。"""
    acc = acc if acc is not None else []
    if depth > 6:
        return acc
    if isinstance(node, dict):
        box = None
        for k in ("BOX", "box", "bbox", "BBox"):
            if _looks_like_box(node.get(k)):
                box = list(node[k])
                break
        text = None
        for k in ("TEXT", "text", "Text", "content"):
            if isinstance(node.get(k), str) and node[k].strip():
                text = node[k]
                break
        if box and text:
            acc.append({"path": path, "box": box, "text": text, "node": node})
            return acc
        for k, v in node.items():
            _find_boxes(v, path + "/" + str(k), acc, depth + 1)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            _find_boxes(v, path + "/%d" % i, acc, depth + 1)
    return acc


def _page_size(pages_dir, idx):
    """取页图尺寸; 没有 PIL 就回退读 PNG/JPEG 头。"""
    fp = os.path.join(pages_dir, "page_%d.jpg" % idx)
    if not os.path.isfile(fp):
        cands = [f for f in os.listdir(pages_dir) if re.match(r".*%d\..*" % idx, f)]
        if not cands:
            return None
        fp = os.path.join(pages_dir, sorted(cands)[0])
    try:
        from PIL import Image
        with Image.open(fp) as im:
            return im.size
    except Exception:
        pass
    try:  # JPEG SOF 扫描
        with open(fp, "rb") as fh:
            data = fh.read()
        i = 2
        while i < len(data):
            if data[i] != 0xFF:
                i += 1
                continue
            mk = data[i + 1]
            if mk in (0xC0, 0xC1, 0xC2, 0xC3):
                h = (data[i + 5] << 8) | data[i + 6]
                w = (data[i + 7] << 8) | data[i + 8]
                return (w, h)
            seg = (data[i + 2] << 8) | data[i + 3]
            i += 2 + seg
    except Exception:
        return None
    return None


def inspect_raw(raw_dir, limit=3):
    """打印原始 JSON 的解析结果, 供首次适配确认字段名/坐标约定。"""
    files = sorted(f for f in os.listdir(raw_dir) if f.lower().endswith(".json"))
    if not files:
        print("目录内无 json:", raw_dir)
        return 1
    for f in files[:limit]:
        j = _load(os.path.join(raw_dir, f))
        w, h, blocks = _parse_ndl_page(j)
        print("==", f, "| 顶层:", list(j) if isinstance(j, dict) else type(j).__name__)
        print("   画幅 %sx%s | 解析出 %d 行 | 竖排 %d" % (
            w, h, len(blocks), len([b for b in blocks if b.get("vertical")])))
        for b in blocks[:3]:
            print("   box=%s v=%s %s" % ([round(v, 1) for v in b["box"]], b["vertical"],
                                         b["text"][:40].replace("\n", " ")))
        if not blocks:
            print("   未解析到行; 前 300 字符:", json.dumps(j, ensure_ascii=False)[:300])
    return 0


# ---------------- convert ----------------
def convert(raw_dir, doc, pages_dir, dst_dir, assume_size=None):
    """原始 JSON -> coordination/shadow/<doc>/page_<n>.json
    元素: {bbox:[x0,y0,x1,y1] 归一化0-1, category, text, order}
    """
    os.makedirs(dst_dir, exist_ok=True)
    files = {}
    for f in sorted(os.listdir(raw_dir)):
        m = re.search(r"page[_-]?(\d+)", f, re.I)
        if f.lower().endswith(".json") and m:
            files[int(m.group(1))] = f
    if not files:  # 没有页码则按排序序号
        js = sorted(f for f in os.listdir(raw_dir) if f.lower().endswith(".json"))
        files = {i: f for i, f in enumerate(js)}
    out = []
    for idx in sorted(files):
        j = _load(os.path.join(raw_dir, files[idx]))
        w, h, blocks_px = _parse_ndl_page(j)
        if not (w and h):
            size = _page_size(pages_dir, idx) if pages_dir else None
            size = size or assume_size
            if not size:
                print("  ! 取不到页图尺寸, 跳过 page %d" % idx)
                continue
            w, h = size
        recs = []
        for b in blocks_px:
            x0, y0, x1, y1 = b["box"]
            recs.append({
                "bbox": [round(max(0.0, min(1.0, x0 / w)), 5),
                         round(max(0.0, min(1.0, y0 / h)), 5),
                         round(max(0.0, min(1.0, x1 / w)), 5),
                         round(max(0.0, min(1.0, y1 / h)), 5)],
                "category": "Text",
                "text": b["text"],
                "vertical": b["vertical"],
            })
        _dump(os.path.join(dst_dir, "page_%d.json" % idx), recs)
        nv = len([r for r in recs if r["vertical"]])
        out.append((idx, len(recs), w, h, len(blocks_px), nv))
    for idx, nb, w, h, nraw, nv in out:
        print("  page %d: %d 块 (竖排 %d), 画幅 %dx%d" % (idx, nb, nv, w, h))
    return out


# ---------------- 读取现有产物 ----------------
def unified_pages(doc):
    d = os.path.join(ROOT, "out", doc, "unified")
    if not os.path.isdir(d):
        return {}
    res = {}
    for f in os.listdir(d):
        m = re.match(r"page_(\d+)\.json$", f)
        if not m:
            continue
        j = _load(os.path.join(d, f))
        res[int(m.group(1))] = {
            "w": j.get("w"), "h": j.get("h"),
            "blocks": [{"box": b.get("box"), "text": b.get("main_text") or ""}
                       for b in j.get("unified") or []],
            "raw": j,
        }
    return res


def channel_pages(doc, ch):
    d = os.path.join(ROOT, "out", doc, "merged")
    res = {}
    if not os.path.isdir(d):
        return res
    for f in os.listdir(d):
        m = re.match(r"page_(\d+)\.json$", f)
        if not m:
            continue
        j = _load(os.path.join(d, f))
        blocks = []
        for b in j.get("merged") or j.get("blocks") or []:
            if isinstance(b, dict) and b.get("box") and b.get("ch") == ch:
                blocks.append({"box": b["box"], "text": b.get("text") or ""})
        res[int(m.group(1))] = {"w": j.get("w"), "h": j.get("h"), "blocks": blocks}
    return res


def shadow_pages(doc):
    d = os.path.join(SHADOW, doc)
    res = {}
    if not os.path.isdir(d):
        return res
    for f in os.listdir(d):
        m = re.match(r"page_(\d+)\.json$", f)
        if not m:
            continue
        blocks = _load(os.path.join(d, f))
        res[int(m.group(1))] = {"blocks": [{"box": b["bbox"], "text": b.get("text") or "",
                                            "vertical": b.get("vertical")}
                                           for b in blocks]}
    return res


# ---------------- compare ----------------
def compare(doc, chs=("mineru", "dots", "paddle")):
    nd = shadow_pages(doc)
    if not nd:
        print("无影子产物, 先跑 convert:", os.path.join(SHADOW, doc))
        return None
    uf = unified_pages(doc)
    per = []
    chcache = {ch: channel_pages(doc, ch) for ch in chs}
    for idx in sorted(nd):
        nb = nd[idx]["blocks"]
        ntext = _squash("".join(b["text"] for b in nb))
        u = uf.get(idx) or {"w": None, "h": None, "blocks": []}
        uraw = "".join(b["text"] for b in u["blocks"])
        utext = _squash(strip_tags(uraw))
        # unified 的 box 在页图像素空间; ndl 的 bbox 已归一化 -> 统一换到像素再比位置
        pw = u.get("w") or (max((b["box"][2] for b in nb), default=1.0) or 1.0)
        ph = u.get("h") or 1.0
        nb_px = [{"box": [b["box"][0] * pw, b["box"][1] * ph,
                          b["box"][2] * pw, b["box"][3] * ph], "text": b["text"],
                  "vertical": b.get("vertical")} for b in nb]
        seq, miss = _map_lines(nb_px, u["blocks"]) if u["blocks"] else ([], len(nb))
        hit_blocks = len(set(seq))
        row = {
            "page": idx,
            "n_lines": len(nb),
            "u_blocks": len(u["blocks"]),
            "n_chars": len(ntext),
            "u_chars": len(utext),
            "u_tags": len(_squash(uraw)) - len(utext),
            "n_fffd": ntext.count(FFFD),
            "u_fffd": utext.count(FFFD),
            "n_pua": len(PUA.findall(ntext)),
            "u_pua": len(PUA.findall(utext)),
            "char_dice": round(bigram_dice(ntext, utext), 4),
            "order_mono": (round(order_mono(seq), 4) if order_mono(seq) is not None else None),
            "cover_n": round(len(seq) / float(len(nb)), 3) if nb else None,
            "cover_u": round(hit_blocks / float(len(u["blocks"])), 3) if u["blocks"] else None,
            "vshare_n": round(vshare(nb_px)[0], 3) if vshare(nb_px)[0] is not None else None,
            "vshare_u": round(vshare(u["blocks"])[0], 3) if vshare(u["blocks"])[0] is not None else None,
            "vflag_n": round(vflag(nb_px), 3) if vflag(nb_px) is not None else None,
        }
        # 与各单渠道比: 看 NDLOCR 在字面上更像谁
        for ch in chs:
            cp = chcache[ch].get(idx)
            if not cp or not cp["blocks"]:
                row["dice_" + ch] = None
                continue
            ctext = _squash(strip_tags("".join(b["text"] for b in cp["blocks"])))
            row["dice_" + ch] = round(bigram_dice(ntext, ctext), 4)
        per.append(row)

    def agg(k):
        vals = [r[k] for r in per if isinstance(r.get(k), (int, float))]
        return round(sum(vals) / len(vals), 4) if vals else None

    tot = {
        "doc": doc, "generated": _now(),
        "pages": len(per),
        "n_chars": sum(r["n_chars"] for r in per),
        "u_chars": sum(r["u_chars"] for r in per),
        "u_tags": sum(r["u_tags"] for r in per),
        "n_fffd": sum(r["n_fffd"] for r in per),
        "u_fffd": sum(r["u_fffd"] for r in per),
        "n_pua": sum(r["n_pua"] for r in per),
        "u_pua": sum(r["u_pua"] for r in per),
        "char_dice_avg": agg("char_dice"),
        "order_mono_avg": agg("order_mono"),
        "cover_n_avg": agg("cover_n"),
        "cover_u_avg": agg("cover_u"),
        "vshare_n_avg": agg("vshare_n"),
        "vshare_u_avg": agg("vshare_u"),
        "vflag_n_avg": agg("vflag_n"),
        "dice_ch": {ch: agg("dice_" + ch) for ch in chs},
    }
    rep = {"total": tot, "pages": per}
    _dump(os.path.join(SHADOW, doc, "report.json"), rep)
    write_md(rep, os.path.join(SHADOW, doc, "report.md"))
    print_md(rep)
    return rep


def write_md(rep, fp):
    t = rep["total"]
    L = []
    L.append("# NDLOCR-Lite 影子对照 — %s" % t["doc"])
    L.append("")
    L.append("生成于 %s · **只读对照, 未改动 out/ 任何产物, 未进入 CH 三元组**" % t["generated"])
    L.append("")
    L.append("## 汇总")
    L.append("")
    L.append("| 项 | NDLOCR-Lite | unified(现有) |")
    L.append("| --- | --- | --- |")
    L.append("| 页数 | %d | %d |" % (t["pages"], t["pages"]))
    L.append("| 去空白字符(已去表格标记) | %d | %d |" % (t["n_chars"], t["u_chars"]))
    L.append("| 其中被判为标记而剔除 | — | %d |" % t["u_tags"])
    L.append("| U+FFFD | %d | %d |" % (t["n_fffd"], t["u_fffd"]))
    L.append("| 私用区字符 | %d | %d |" % (t["n_pua"], t["u_pua"]))
    L.append("| 竖排块占比(几何,均值) | %s | %s |" % (t["vshare_n_avg"], t["vshare_u_avg"]))
    L.append("| 竖排块占比(引擎自报 isVertical) | %s | — |" % t["vflag_n_avg"])
    L.append("")
    L.append("对照口径: 与 unified 整页 **char_dice = %s**(字符集相似, 不看序)、"
             "**order_mono = %s**(行->块归属的保序度, 1=同序 0=反序)。"
             % (t["char_dice_avg"], t["order_mono_avg"]))
    L.append("")
    L.append("覆盖: NDLOCR 行落到 unified 块内的比例 **%s**; unified 块被 NDLOCR 覆盖的比例 **%s**。"
             % (t["cover_n_avg"], t["cover_u_avg"]))
    L.append("")
    dc = t["dice_ch"]
    L.append("与三个单渠道的整页 char_dice: " + " · ".join(
        "%s=%s" % (k, dc.get(k)) for k in ("mineru", "dots", "paddle")))
    L.append("")
    L.append("## 逐页")
    L.append("")
    L.append("| 页 | 行数 ndl / 块数 uni | 字符 ndl/uni | FFFD ndl/uni | char_dice | order_mono | 覆盖 行→块 / 块←行 | 竖排比 ndl/uni(几何) |")
    L.append("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for r in rep["pages"]:
        L.append("| %d | %d/%d | %d/%d | %d/%d | %s | %s | %s / %s | %s/%s |" % (
            r["page"], r["n_lines"], r["u_blocks"], r["n_chars"], r["u_chars"],
            r["n_fffd"], r["u_fffd"], r["char_dice"], r["order_mono"],
            r["cover_n"], r["cover_u"], r["vshare_n"], r["vshare_u"]))
    L.append("")
    L.append("## 读法(避免误判)")
    L.append("")
    L.append("- `char_dice` 是集合相似度: **只说明读到了同一批字, 不说明顺序对**。")
    L.append("- `order_mono` 低于 1 有两种可能: NDLOCR 序不同, 或 unified 因跨渠道合并改了序 —— 需看 viewer 定谁对。")
    L.append("- NDLOCR 只出行级文本, unified 是段落块级, 二者粒度不同: 因此比的是"
             "「行归属哪个块」的序, 不是块序列本身。")
    L.append("- 字符数少不等于漏字(可能未拆行/并块); 字符数多也不等于更好(可能重复)。")
    L.append("- 本报告不产出「谁更准」的结论; 准确率需人工抽页核对。")
    with io.open(fp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(L))


def print_md(rep):
    t = rep["total"]
    print("== %s | %d 页" % (t["doc"], t["pages"]))
    print("   字符 ndl/uni = %d/%d | FFFD %d/%d | char_dice=%s order_mono=%s"
          % (t["n_chars"], t["u_chars"], t["n_fffd"], t["u_fffd"],
             t["char_dice_avg"], t["order_mono_avg"]))
    print("   覆盖 行->块/块<-行 = %s/%s" % (t["cover_n_avg"], t["cover_u_avg"]))
    print("   与单渠道 dice:", json.dumps(t["dice_ch"], ensure_ascii=False))
    print("   竖排占比 ndl/uni = %s/%s (引擎自报 %s)"
          % (t["vshare_n_avg"], t["vshare_u_avg"], t["vflag_n_avg"]))
    print("   报告: coordination/shadow/%s/report.md" % t["doc"])


# ---------------- run ----------------
def run_ndl(repo, pages_dir, out_dir, python=None, timeout=3600, extra=()):
    py = python or sys.executable
    src = os.path.join(repo, "src")
    if not os.path.isdir(src):
        print("仓库缺 src/:", repo)
        return None
    script = os.path.join(src, "ocr.py")
    if not os.path.isfile(script):
        print("缺 src/ocr.py")
        return None
    os.makedirs(out_dir, exist_ok=True)
    cmd = [py, script, "--sourcedir", pages_dir, "--output", out_dir,
           "--json-only", "--enable-tcy"] + list(extra)
    print("调用:", " ".join(cmd))
    r = subprocess.run(cmd, cwd=src, capture_output=True, text=True, timeout=timeout)
    print("退出码", r.returncode)
    tail = (r.stdout or "")[-1500:] + (r.stderr or "")[-1500:]
    if tail.strip():
        print(tail)
    return out_dir if r.returncode == 0 else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--doc")
    ap.add_argument("--pages")
    ap.add_argument("--raw")
    ap.add_argument("--repo", default=DEFAULT_REPO)
    ap.add_argument("--python", help="跑 ndlocr 的解释器(默认当前)")
    ap.add_argument("--assume-size", help="取不到页图尺寸时用, 如 1241x1654")
    ap.add_argument("--cmd", choices=["inspect", "convert", "compare", "run"], required=True)
    ap.add_argument("--timeout", type=int, default=3600)
    ap.add_argument("extra", nargs="*", help="透传给 ocr.py 的额外参数")
    a = ap.parse_args()

    doc = a.doc
    pages = a.pages or (os.path.join(ROOT, "out", doc, "pages") if doc else None)
    shadow = os.path.join(SHADOW, doc) if doc else None
    size = None
    if a.assume_size:
        w, h = re.split(r"[xX*,]", a.assume_size)[:2]
        size = (int(w), int(h))

    if a.cmd == "inspect":
        return inspect_raw(a.raw)
    if a.cmd == "convert":
        if not (a.raw and shadow):
            print("需要 --raw 与 --doc")
            return 2
        convert(a.raw, doc, pages, shadow, assume_size=size)
        return 0
    if a.cmd == "compare":
        return 0 if compare(doc) else 2
    if a.cmd == "run":
        out = os.path.join(shadow, "_raw")
        got = run_ndl(a.repo, pages, out, python=a.python, timeout=a.timeout, extra=a.extra)
        if not got:
            return 2
        convert(out, doc, pages, shadow, assume_size=size)
        return 0 if compare(doc) else 2
    return 2


if __name__ == "__main__":
    sys.exit(main())
