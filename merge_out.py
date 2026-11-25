# -*- coding: utf-8 -*-
r"""out\ 全渠道分页合并器(按文档产出): 复用 pipeline 适配器(150dpi 页图像素坐标), 每个文档生成:
  out\<doc>\merged\page_<N>.json   该页跨渠道合并块(带渠道标签, 阅读序排序)
  out\<doc>\merged.json            该文档全量合并数据
  out\<doc>\merged.md              该文档人读版合并清单
用法: python merge_out.py [--out <dir>]
"""
import os, re, io, json, argparse, shutil, datetime, sys
import pipeline

ROOT = os.path.dirname(os.path.abspath(__file__))
CH = ("mineru", "dots", "paddle")

# NDLOCR-Lite 作为"渲染侧第 4 渠道": 它的块只进 merged/ 与查看器, 不进 unify(冻结)的视野。
# unify 按自己的 CH 三元组取块(unify.py:207), 所以这里追加 ndl 不会让已有 unified/ 重算或改写。
# 关掉: 环境变量 KCI_NDL=0。
NDL = "ndl"


def render_channels(doc_dir):
    """合并渲染用的渠道序列。仅当 raw/ndl 有产物时才追加, 老文档行为完全不变。"""
    if os.environ.get("KCI_NDL", "1") == "0":
        return CH
    if os.path.isdir(os.path.join(doc_dir, "raw", NDL)):
        return CH + (NDL,)
    return CH


def _box(b):
    bb = b.get("box") or [0, 0, 0, 0]
    try:
        return [float(x) for x in bb[:4]]
    except (TypeError, ValueError):
        return [0.0, 0.0, 0.0, 0.0]


def _column_boundary(blocks, W):
    """Return the x coordinate of a two-column gutter, or None.

    Find the vertical line that has the most body blocks ending on its left and
    starting on its right. Full-width blocks (abstract/keywords/title) span the
    line and therefore count for neither side, which keeps them out of the vote.
    Requiring at least two blocks on each side avoids splitting single-column
    pages that merely have an internal gap.
    """
    if not W or W <= 0:
        return None
    body = []
    for b in blocks:
        if b.get("cat") not in ("Text", "Footnote"):
            continue
        x0, _y0, x1, _y1 = _box(b)
        width = x1 - x0
        if width <= 0 or width > 0.60 * W:
            continue
        if x1 <= 0.08 * W or x0 >= 0.92 * W:
            continue
        body.append((x0, x1))
    if len(body) < 4:
        return None

    best = None
    start = int(0.30 * W)
    stop = int(0.70 * W)
    for x in range(start, stop + 1, 4):
        left = sum(1 for x0, x1 in body if x1 <= x)
        right = sum(1 for x0, x1 in body if x0 >= x)
        if left < 2 or right < 2:
            continue
        score = (min(left, right), left + right, -abs(x - W / 2.0))
        if best is None or score > best[0]:
            best = (score, x)
    return best[1] if best else None


def order_blocks(blocks, W):
    """Column-aware reading order for one page.

    Two-column pages: full-width blocks (headings/abstract/footers) keep their
    y position; body blocks are read left column top-to-bottom, then right
    column top-to-bottom. Full-width blocks are interleaved at their y so a
    title/abstract above the columns and a footer below them stay in place.
    Single-column pages: plain (y, x) order, same as the legacy sort.
    """
    if not blocks:
        return []
    boundary = _column_boundary(blocks, W)
    if boundary is None:
        return sorted(blocks, key=lambda b: (_box(b)[1], _box(b)[0]))

    full, cols = [], [[], []]
    for b in blocks:
        x0, _y0, x1, _y1 = _box(b)
        width = x1 - x0
        spans = x0 < boundary - 8 and x1 > boundary + 8
        # Footnotes sit at the page bottom; headers/footers/pagenos are page
        # furniture. Keep all of them out of the column flow.
        if b.get("cat") in ("Footnote", "Page-header", "Page-footer", "Page-number") \
                or width > 0.65 * W or spans:
            full.append(b)
        else:
            col = 0 if (x0 + x1) / 2.0 < boundary else 1
            cols[col].append(b)

    body = (sorted(cols[0], key=lambda b: (_box(b)[1], _box(b)[0]))
            + sorted(cols[1], key=lambda b: (_box(b)[1], _box(b)[0])))
    full.sort(key=lambda b: (_box(b)[1], _box(b)[0]))

    out, i = [], 0
    for f in full:
        fy = _box(f)[1]
        while i < len(body) and _box(body[i])[1] < fy:
            out.append(body[i])
            i += 1
        out.append(f)
    out.extend(body[i:])
    return out


def adapt_channel(doc_dir, ch, sizes):
    """返回 (per_page dict 或 None, md_text 或 None, src)"""
    src = os.path.join(doc_dir, "raw", ch)
    if not os.path.exists(src):
        alt = os.path.join(doc_dir, "raw", ch + "_api")
        if os.path.exists(alt):
            src = alt
        else:
            return None, None, None
    if os.path.isfile(src):
        if src.lower().endswith(".json"):
            return pipeline.adapt_paddle_json(src, sizes), None, src
        return None, io.open(src, encoding="utf-8", errors="ignore").read(), src  # md 模式
    if ch == "mineru":
        # 前缀按"实际适配源目录"给(_api 缓存 vs inbox 归档), 不再硬编码 raw/mineru/
        rel = pipeline._out_rel(src, os.path.dirname(os.path.dirname(os.path.abspath(src))))
        if rel is None:
            rel = "raw/mineru/"  # out 外来源(inbox 导出): preserve_raw 归档位
        return pipeline.adapt_mineru(src, sizes, pipeline.mineru_calib_key(src), (rel,)), None, src
    if ch == "dots":
        return pipeline.adapt_dots(src, sizes), None, src
    if ch == NDL:
        # NDLOCR-Lite -> raw/ndl/page_N.json: 归一化坐标(0-1)列表, adapt_page_jsons 走免标定分支;
        # channels.json 里没有 ndl 标定也无害(cal() 退回 identity, 归一化页用不到)
        return pipeline.adapt_page_jsons(src, sizes, NDL), None, src
    if ch != "paddle":
        # 不再静默兜底成 paddle(旧行为会把拼错的渠道名解析出"看起来正常"的错结果)
        sys.stderr.write("merge_out: 未知渠道 %r, 已跳过(不兜底为 paddle)\n" % ch)
        return None, None, None
    return pipeline.adapt_paddle(src, sizes), None, src


def merge_doc(doc, doc_dir, sizes=None, in_memory=None):
    r"""合并单文档, 产物写 doc_dir\merged\ 下。返回统计信息 dict。
    sizes/in_memory 供流水线内调用: 直接吃本次 adapt 结果, 不复用磁盘 raw/(否则 --mineru 指定的源会被旧 raw/ 顶掉)。"""
    if sizes is None:
        sizes = []
        pages_dir = os.path.join(doc_dir, "pages")
        if os.path.isdir(pages_dir):
            from PIL import Image
            for x in sorted(os.listdir(pages_dir)):
                if re.match(r"page_\d+\.jpg$", x):
                    sizes.append(Image.open(os.path.join(pages_dir, x)).size)
    n = len(sizes)
    render_chs = render_channels(doc_dir)
    if in_memory is not None and isinstance(in_memory.get(NDL), dict) and NDL not in render_chs:
        render_chs = render_chs + (NDL,)  # 流水线内存直传: raw/ndl 还没落盘也照样渲染
    ch_data, ch_md, ch_src = {}, {}, {}
    if in_memory is not None:
        for ch in render_chs:
            res = in_memory.get(ch)
            if isinstance(res, dict):
                ch_data[ch] = res
            elif isinstance(res, str):
                ch_md[ch] = res
    else:
        for ch in render_chs:
            pp, md_text, src = adapt_channel(doc_dir, ch, sizes)
            if pp is not None:
                ch_data[ch] = pp
                ch_src[ch] = src
            if md_text is not None:
                ch_md[ch] = md_text
    merged_dir = os.path.join(doc_dir, "merged")
    # 原地覆写, 不 rmtree 重建(2026-11-24): 批量补跑时每篇都要整目录删除, 24 篇累计
    # 就上千次删除动作, 会被宿主的批量删除保护(默认 50 文件/turn)判为批量删除而中断
    # 整轮进程(退出码 1, 无 traceback)。这里只清理本次不会再生成的残留(page_*.json 之外),
    # 页数不变时删除数为 0, 页数变少时只删多出来的那几页。
    os.makedirs(merged_dir, exist_ok=True)
    keep = {"page_%d.json" % p for p in range(n)}
    for old in os.listdir(merged_dir):
        if old in keep:
            continue
        stale = os.path.join(merged_dir, old)
        try:
            if os.path.isdir(stale):
                shutil.rmtree(stale)
            else:
                os.remove(stale)
        except OSError:
            pass
    # 作证范围严格锁在 CH 三元组: ndl 只做渲染, 不作证。
    # 原因: mark_crosspage_merge 会遍历传入的全部渠道互相作证, 让 ndl 参与可能新增 xmerge 标记;
    # 而 unify 会读这些标记 -> 已有 unified/ 就会与"按新代码重算"的结果不一致(隐性回归)。
    core = {c: v for c, v in ch_data.items() if c in CH}
    pipeline.mark_crosspage_merge(core, sizes)  # 跨页并入标记(跨渠道证据版, 需全渠道在场)
    pipeline.backfill_empty_blocks(core, CH)  # 空块借其他渠道同区域文本回填, 记 text_from
    page_index = []
    for p in range(n):
        W, H = sizes[p]
        blocks = []
        for ch in render_chs:
            for b in (ch_data.get(ch) or {}).get(p) or []:
                blk = {"ch": ch, "cat": b.get("cat", "Text"), "box": b.get("box", [0, 0, 0, 0]),
                       "text": b.get("text") or ""}
                if b.get("img"):
                    # img 已是 adapt_mineru 补好前缀的相对 out/<doc>/ 路径(与查看器同一实现), 此处不再二次拼 raw/<ch>/
                    blk["img"] = b["img"]
                if b.get("cap"):
                    blk["cap"] = b["cap"]  # 表格题注/脚注(随 html 提出, 免丢失)
                if b.get("text_from"):
                    blk["text_from"] = b["text_from"]  # 跨渠道回填来源(本渠道此区域为空)
                if b.get("xmerge"):
                    blk["xmerge"] = True  # 引擎把下页段首并入上页末块的空块标记
                    if b.get("xev"):
                        blk["xev"] = b["xev"]  # strong=文本证据 / layout=排版推断
                blocks.append(blk)
        blocks = order_blocks(blocks, W)  # 双栏: 栏内 y 序; 单栏: (y,x)
        # merged 数组是 unify(冻结)的唯一输入: 它用这里的块统计行高(line_h)并做渠道分组。
        # ndl 是行级窄框, 混进来会把行高分布整体拉小、改变段落切分 -> unified 块数变化。
        # order_blocks 的栏聚类也会被 ndl 的 x 分布带偏(实测 parts 索引整体偏移)。
        # 因此 merged 只放 CH 三家, 且对这三家**独立排一次序**, 保证与"没有 ndl"时逐字节同序;
        # ndl 只写进 channels 字段(渲染/查看器用), unify 看不见它。
        core_blocks = order_blocks([b for b in blocks if b["ch"] in CH], W)
        io.open(os.path.join(merged_dir, "page_%d.json" % p), "w", encoding="utf-8").write(json.dumps({
            "doc": doc, "page": p + 1, "w": W, "h": H,
            "channels": {ch: [{"cat": b["cat"], "box": b["box"], "text": b["text"]}
                              for b in blocks if b["ch"] == ch] for ch in render_chs if ch in ch_data},
            "merged": core_blocks}, ensure_ascii=False))
        page_index.append(blocks)
    # 文档级 JSON
    payload = {"doc": doc, "generated": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
               "space": "150dpi 页图像素, 左上原点", "pages": n,
               "channels": {ch: {"blocks": sum(len(v) for v in ch_data[ch].values())} for ch in ch_data},
               "md_channels": {ch: len(t) for ch, t in ch_md.items()},
               "page_data": []}
    for p in range(n):
        payload["page_data"].append({
            "page": p + 1, "w": sizes[p][0], "h": sizes[p][1],
            "channels": {ch: [{"cat": b["cat"], "box": b["box"], "text": b["text"],
                               **({"img": b["img"]} if b.get("img") else {}),
                               **({"cap": b["cap"]} if b.get("cap") else {}),
                               **({"text_from": b["text_from"]} if b.get("text_from") else {}),
                               **({"xmerge": True} if b.get("xmerge") else {})}
                              for b in page_index[p] if b["ch"] == ch] for ch in ch_data}})
    io.open(os.path.join(doc_dir, "merged.json"), "w", encoding="utf-8").write(
        json.dumps(payload, ensure_ascii=False))
    # 文档级 Markdown: 渲染式文档(无块标签, 直接可读); 页眉页脚页码剔除, 分页降为源码注释;
    # 表格块嵌入清洗后的 HTML(任何 Markdown 阅读器可渲染); merged.json 仍保留全量带坐标数据
    SKIP_MD = {"Page-header", "Page-footer", "Page-number"}
    L = ["# %s — 全渠道渲染文档" % doc, "",
         "生成时间: %s ｜ 按渠道渲染为独立文档, 阅读序排列, 表格为内嵌 HTML" % payload["generated"], ""]
    for ch in render_chs:
        if ch in ch_data:
            L.append("\n\n---\n\n# %s（%d 块）" % (ch, payload["channels"][ch]["blocks"]))
        elif ch in ch_md:
            L.append("\n\n---\n\n# %s（md 模式, %d 字符, 无块级）" % (ch, len(ch_md[ch])))
            continue
        else:
            L.append("\n\n---\n\n# %s（无产物）" % ch)
            continue
        first_head = True
        for p in range(n):
            for b in page_index[p]:
                if b["ch"] != ch or b["cat"] in SKIP_MD:
                    continue
                t = b["text"].strip()
                if not t:
                    continue
                if b["cat"] == "Table" and t.startswith("<") and "<table" in t:
                    if b.get("cap"):
                        L.append("\n*%s*" % re.sub(r"\s+", " ", b["cap"]))
                    h = pipeline._TAB_BAD.sub("", t)
                    h = pipeline._TAB_ON.sub("", h)
                    L.append("\n" + h)
                elif b["cat"] == "Section-header":
                    L.append("\n\n%s %s" % ("# " if first_head else "## ", re.sub(r"\s+", " ", t)))
                    first_head = False
                elif b["cat"] == "Caption":
                    L.append("\n*%s*" % re.sub(r"\s+", " ", t))
                elif b["cat"] == "Footnote":
                    for ln in t.splitlines():
                        L.append("\n> %s" % ln)
                else:
                    L.append("\n" + t)
            L.append("\n<!-- p%d -->" % (p + 1))
    io.open(os.path.join(doc_dir, "merged.md"), "w", encoding="utf-8").write("\n".join(L))
    return {"doc": doc, "pages": n, "blocks": sum(len(x) for x in page_index)}


def clean_legacy(out_root):
    """删除旧版全局合并产物(已被按文档产物取代)"""
    removed = []
    for p in (os.path.join(out_root, "_merged"), os.path.join(out_root, "_merged_all.json"),
              os.path.join(out_root, "_merged_all.md")):
        if os.path.isdir(p):
            shutil.rmtree(p); removed.append(p)
        elif os.path.exists(p):
            os.remove(p); removed.append(p)
    return removed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "out"))
    a = ap.parse_args()
    removed = clean_legacy(a.out)
    if removed:
        print("清理旧版全局产物:", *removed, sep="\n  ")
    docs = []
    for doc in sorted(os.listdir(a.out)):
        ddir = os.path.join(a.out, doc)
        if not os.path.isdir(ddir) or doc.startswith("_"):
            continue
        info = merge_doc(doc, ddir)
        print("合并: %-28s %d 页 %d 块" % (info["doc"], info["pages"], info["blocks"]))
    print("完成: 每文档 -> merged\\page_N.json + merged.json + merged.md")


if __name__ == "__main__":
    main()
