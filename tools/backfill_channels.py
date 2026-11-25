# -*- coding: utf-8 -*-
"""tools/backfill_channels.py — 只补"缺失的那一路渠道", 不重跑已有的两路。

为什么需要它(2026-11-24 实测)
  缺渠道在现有链路里是**静默**的: pipeline.fetch_channels 对每路都是
  `except: log(...); return None`, acquire 只回一句"已获取: …", 从不校验是否 3 路;
  gui_runs.jsonl 记 ok=true/err=null —— 缺渠道的运行和正常完成长得一模一样。
  要补, 过去只能删 raw/<ch>_api 后整篇重跑, 那会把已成功两路一起重取(白花配额)。

本工具做三件事
  1) 只对缺的那一路调用 API, 其余两路原样保留(下游走缓存);
  2) dots 大图扫描件自动降采样: 预览端会拒收整页单图 PDF(实测 01175/00510),
     用 pages/*.jpg 按 150dpi 合成普通 PDF 重传即可通过(5.6s / 17.7s 出 zip);
  3) 补完只重跑呈现类阶段(adapt/merge/unify/viewer/index), 让 index.html 与
     1:3 对照页反映三渠道; metadata 抽取逻辑与渠道数无关, 默认不重算(--with-meta 可开)。

并发与隔离
  与本地批次共用 crossproc 的 ocr_api 名额(默认共享 3 个), 抢不到就跳过并在报告里标
  slot_busy, 不插队、不超额。--jobs>1 时可跨文档并发, 默认 1(串行)。
  临时配置文件写到系统 temp, 不改 channels.local.json, 因此在跑的任务读不到本工具的调参。

用法
  python tools/backfill_channels.py --root out --scan                # 只扫描, 不写盘
  python tools/backfill_channels.py --root out --apply --limit 2     # 补 2 篇
  python tools/backfill_channels.py --root out --doc 01175_xxx --apply
"""
import argparse
import datetime
import glob
import io
import json
import os
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

CH_ALL = ("mineru", "dots", "paddle")
CH_ZH = {"mineru": "MinerU", "dots": "dots.ocr", "paddle": "PaddleOCR"}
DOWNLOAD_STAGES = ["adapt", "merge", "unify", "viewer", "index"]
META_STAGES = ["m3", "refs", "frefs", "front", "abs", "issue", "cspan", "vertical", "normalize"]


# ---------------------------------------------------------------- 扫描


def _present(doc_dir, ch):
    """该路是否有可用产物。判据统一到 pipeline.channel_present(2026-11-25),
    与 pipeline._cached_channel_dir 同源, 免得"补完仍被判缺"或"界面说齐但实际没齐"。"""
    import pipeline
    return pipeline.channel_present(doc_dir, ch)


def _ch_status(doc_dir):
    """{'present','missing','disabled'}; missing 不含被禁用的渠道。"""
    import pipeline
    return pipeline.channel_status(doc_dir)


def _pages(doc_dir):
    fs = glob.glob(os.path.join(doc_dir, "pages", "page_*.jpg"))
    return len(fs)


def _raw_page_count(doc_dir, ch):
    """已落地页数。mineru 是整篇一个 content_list_v2(外层 list 的元素 = 一页), 与 dots/paddle
    的 page_N.json 命名不同, 不区分会把它误报成"页数不足=0"。"""
    d = os.path.join(doc_dir, "raw", ch + "_api")
    if not os.path.isdir(d):
        return 0
    if ch == "mineru":
        best = 0
        for fp in glob.glob(os.path.join(d, "*_content_list_v2.json")):
            try:
                with io.open(fp, encoding="utf-8") as fh:
                    data = json.load(fh)
            except Exception:
                continue
            if isinstance(data, list) and data and isinstance(data[0], list):
                best = max(best, len(data))
            else:
                best = max(best, 1)
        return best
    return len([f for f in os.listdir(d) if f.startswith("page_") and f.endswith(".json")])


def pdf_of(root, doc):
    """uploads 与 out 同级: out/ 与 zones/zone_b/out/ 都成立。"""
    return os.path.join(os.path.dirname(os.path.abspath(root)), "uploads", doc + ".pdf")


def pdf_health(fp):
    """('ok'|'missing'|'empty'|'truncated', bytes)"""
    if not os.path.exists(fp):
        return "missing", 0
    sz = os.path.getsize(fp)
    if sz == 0:
        return "empty", 0
    try:
        with io.open(fp, "rb") as fh:
            if not fh.read(5).startswith(b"%PDF"):
                return "truncated", sz
            fh.seek(max(0, sz - 8192))
            if b"%%EOF" not in fh.read():
                return "truncated", sz
    except OSError:
        return "missing", 0
    return "ok", sz


def scan(root, only_docs=None, only_ch=None):
    """列出完成态(有 metadata.json)但缺渠道的文档。只读。"""
    rows = []
    if not os.path.isdir(root):
        return rows
    for doc in sorted(os.listdir(root)):
        dd = os.path.join(root, doc)
        if not os.path.isdir(dd) or not os.path.isfile(os.path.join(dd, "metadata.json")):
            continue
        if only_docs and doc not in only_docs:
            continue
        miss = _ch_status(dd)["missing"]
        miss_all = list(miss)  # --channel 会过滤 miss, 汇总行必须用未过滤的真实缺口
        if only_ch:
            miss = [c for c in miss if c in only_ch]
        if not miss:
            continue
        fp = pdf_of(root, doc)
        st, sz = pdf_health(fp)
        npg = _pages(dd)
        rows.append({
            "doc": doc, "dir": dd, "root": root, "missing": miss, "missing_all": miss_all,
            "pdf": fp, "pdf_state": st, "pdf_bytes": sz,
            "pages": npg,
            "short": {c: _raw_page_count(dd, c) for c in CH_ALL if _present(dd, c) and npg
                      and _raw_page_count(dd, c) < npg},
        })
    return rows


# ---------------------------------------------------------------- dots 输入归一


def max_image_width(pdf):
    """首 3 页内嵌图像的最大宽度; 0 = 无内嵌图像(纯文本 PDF, dots 通常能过)。"""
    try:
        import pypdfium2 as pdfium
        d = pdfium.PdfDocument(pdf)
        best = 0
        for i in range(min(len(d), 3)):
            for o in d[i].get_objects():
                if o.type == 3:
                    try:
                        bm = o.get_bitmap()
                        best = max(best, bm.width)
                        bm.close()
                    except Exception:
                        pass
        d.close()
        return best
    except Exception:
        return -1


def _page_no(fp):
    base = os.path.basename(fp)
    digits = "".join(c for c in base if c.isdigit())
    return int(digits) if digits else 0


def pdf_from_pages(doc_dir, out_pdf, dpi=150):
    """用已渲染的 pages/*.jpg 合成普通 PDF。页序与 pages 一致, bbox 归一化不受影响。

    页面归一到 A4@150dpi(595x842pt) 是为了和"已实测能过 dots 预览"的那类输入同口径;
    注意这**不代表**"dots 拒收超大页面(pt)"成立 —— 2026-11-24 的复核证明当时那批失败是
    state 判据假阴性(见 pipeline_io._fetch_dots_api_once), pt 尺寸只是未分离验证的假设。
    本函数真正的作用: 把整页单图 PDF 换成普通 JPEG 页图组成的 PDF, 并压小体积。
    """
    files = sorted(glob.glob(os.path.join(doc_dir, "pages", "page_*.jpg")), key=_page_no)
    if not files:
        return None, "无 pages/*.jpg"
    try:
        from PIL import Image
        A4 = (1240, 1754)
        imgs = []
        for f in files:
            im = Image.open(f).convert("RGB")
            if im.size != A4:
                ratio = min(A4[0] / float(im.width), A4[1] / float(im.height))
                im = im.resize((max(1, int(im.width * ratio)), max(1, int(im.height * ratio))),
                               Image.LANCZOS)
            imgs.append(im)
        imgs[0].save(out_pdf, "PDF", save_all=True, append_images=imgs[1:], resolution=dpi)
        for im in imgs:
            im.close()
        return out_pdf, "%d 页 @%ddpi(页面 %.0fx%.0fpt)" % (len(files), dpi, A4[0] / dpi * 72, A4[1] / dpi * 72)
    except Exception as e:
        return None, "合成失败: %s" % str(e)[:80]


# ---------------------------------------------------------------- 配置


def make_cfg(tmpdir, paddle_q, mineru_q, dots_timeout):
    """channels.json + channels.local.json + env 的合成副本, 仅调大三处超时/排队阈值。

    写到独立目录, 不覆盖 channels.local.json —— 在跑的批次仍读原配置, 互不干扰。
    """
    import pipeline_io as _io
    base = _io.load_cfg()
    cfg = json.loads(json.dumps(base or {}))
    cfg.setdefault("paddle_api", {})["queue_timeout"] = int(paddle_q)
    cfg.setdefault("mineru_api", {})["queue_timeout"] = int(mineru_q)
    cfg.setdefault("mineru_api", {})["timeout"] = max(int(cfg["mineru_api"].get("timeout") or 1800), 1800)
    cfg.setdefault("dots_api", {})["timeout"] = int(dots_timeout)
    fp = os.path.join(tmpdir, "channels_backfill.json")
    with io.open(fp, "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, ensure_ascii=False, indent=1)
    return fp, cfg


# ---------------------------------------------------------------- 补一路


def fetch_one(ch, pdf, doc_dir, tmpdir, args, log=print):
    """补一路。返回 (ok, msg, extra)。异常就地吞掉并转成可读原因。"""
    import pipeline_io as _io
    raw = os.path.join(doc_dir, "raw", ch + "_api")
    if os.path.isdir(raw):
        bak_root = os.path.join(doc_dir, "raw", "_backfill_bak",
                                datetime.datetime.now().strftime("%m%d-%H%M%S"))
        os.makedirs(bak_root, exist_ok=True)
        try:
            shutil.move(raw, os.path.join(bak_root, ch + "_api"))
            log("    残留产物已备份 -> %s" % os.path.join(bak_root, ch + "_api"))
        except Exception as e:
            return False, "残留产物备份失败: %s" % str(e)[:70], {}
    os.makedirs(os.path.dirname(raw), exist_ok=True)

    extra = {}
    src = pdf
    if ch == "dots" and args.downsample:
        mb = os.path.getsize(pdf) / 1048576.0
        extra["pdf_mb"] = round(mb, 1)
        if mb >= args.max_upload_mb:
            # 大文件上传会被服务端中途断链(01150 37MB: 上传恒 EOF, 重试 3 次同错),
            # 与像素/编码无关 —— 直接换页图合成件(体积小一个量级)。
            down = os.path.join(tmpdir, "%s_small.pdf" % os.path.basename(doc_dir))
            got, note = pdf_from_pages(doc_dir, down, args.dpi)
            if got:
                src = got
                extra["downsampled"] = "大文件改页图合成: " + note
                log("    dots 输入归一: PDF %.1fMB >= %.0fMB, 改用页图合成 %s" % (mb, args.max_upload_mb, note))
            else:
                log("    dots 输入归一失败(%s), 仍用原件" % note)
        else:
            w = max_image_width(pdf)
            extra["img_width"] = w
            if w >= args.big_threshold:
                down = os.path.join(tmpdir, "%s_down150.pdf" % os.path.basename(doc_dir))
                got, note = pdf_from_pages(doc_dir, down, args.dpi)
                if got:
                    src = got
                    extra["downsampled"] = note
                    log("    dots 输入归一: 内嵌图宽 %dpx >= %d, 改用页图合成 %s" % (w, args.big_threshold, note))
                else:
                    log("    dots 输入归一失败(%s), 仍用原件" % note)

    t0 = time.time()
    try:
        fn = {"dots": _io.fetch_dots_api, "paddle": _io.fetch_paddle_api,
              "mineru": _io.fetch_mineru_api}[ch]
        out = fn(src, raw)
    except Exception as e:
        return False, "%s: %s" % (type(e).__name__, str(e)[:120]), extra
    el = time.time() - t0
    extra["seconds"] = round(el, 1)
    if not out:
        return False, "返回空(该路未产出)", extra
    if not _present(doc_dir, ch):
        return False, "调用返回但产物判定仍缺失", extra
    return True, "耗时 %.1fs" % el, extra


# ---------------------------------------------------------------- 主流程


def process(row, args, tmpdir, log=print):
    import crossproc as _xp
    doc, dd = row["doc"], row["dir"]
    res = {"doc": doc, "root": row["root"], "missing_before": row["missing"],
           "channels": {}, "ok": False}
    if row["pdf_state"] != "ok":
        res["error"] = "PDF %s, 无法重取(需重新上传/下载)" % row["pdf_state"]
        log("  [跳过] %s" % res["error"])
        return res

    for ch in row["missing"]:
        # 与本地批次共用名额: 抢不到就走人, 不超额、不插队
        # 名额数与 pipeline 同源(crossproc.slot_n, 读 KCI_API_PARALLEL) —— 写死 3 会绕过限流
        slot = _xp.Slots("ocr_api", n=_xp.slot_n(), ttl=3600, wait=args.wait_slot)
        with slot:
            if slot.degraded or slot.fp is None:
                res["channels"][ch] = {"ok": False, "reason": "slot_busy",
                                       "msg": "等待 %ds 未拿到 ocr_api 名额" % args.wait_slot}
                log("  [%s] 名额忙, 跳过" % ch)
                continue
            if slot.waited > 1:
                log("  [%s] 等待名额 %.0fs" % (ch, slot.waited))
            ok, msg, extra = fetch_one(ch, row["pdf"], dd, tmpdir, args, log=log)
        res["channels"][ch] = dict(ok=ok, msg=msg, **extra)
        log("  [%s] %s %s" % (ch, "补齐" if ok else "失败", msg))
        if not ok:
            res.setdefault("reasons", []).append("%s: %s" % (ch, msg))

    ch_st = _ch_status(dd)
    after = ch_st["present"]
    res["present_after"] = after
    res["missing_after"] = ch_st["missing"]
    if not any(v.get("ok") for v in res["channels"].values()):
        res["error"] = res.get("error") or "本次未补到任何渠道"
        write_status(dd, res)
        return res

    if not args.no_redraw:
        import stages
        ids = list(DOWNLOAD_STAGES) + (list(META_STAGES) if args.with_meta else [])
        log("  重跑下游: %s" % ", ".join(ids))
        try:
            r = stages.run(doc, ids, pdf=row["pdf"], out_root=row["root"], log=log)
            res["redraw"] = {"ok": r.get("ok"), "error": r.get("error"),
                             "stages": {k: {"ok": v.get("ok"), "elapsed": v.get("elapsed"),
                                            "msg": str(v.get("msg"))[:80]}
                                        for k, v in (r.get("results") or {}).items()}}
        except Exception as e:
            res["redraw"] = {"ok": False, "error": "%s: %s" % (type(e).__name__, str(e)[:120])}
            log("  下游重跑异常: %s" % res["redraw"]["error"])
    res["ok"] = not ch_st["missing"]   # 禁用渠道不算缺, 与 pipeline.run_outcome 同口径
    write_status(dd, res)
    return res


def write_status(doc_dir, res):
    """把渠道状态落到 doc 根(隐藏文件, 不被当成渠道目录扫到)。"""
    fp = os.path.join(doc_dir, ".channel_status.json")
    data = {
        "doc": res["doc"],
        "updated": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "tool": "tools/backfill_channels.py",
        "missing_before": res.get("missing_before"),
        "present_after": res.get("present_after"),
        "channels": {k: {kk: vv for kk, vv in v.items() if kk in
                         ("ok", "msg", "reason", "seconds", "img_width", "downsampled")}
                     for k, v in (res.get("channels") or {}).items()},
        "redraw": (res.get("redraw") or {}).get("ok"),
        "error": res.get("error"),
    }
    try:
        tmp = fp + ".tmp"
        with io.open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, fp)
    except OSError:
        pass


def print_scan(rows):
    if not rows:
        print("没有缺渠道的完成态文档。")
        return
    print("%-46s %-16s %-9s %5s %s" % ("doc", "缺渠道", "PDF", "页", "备注"))
    for r in rows:
        note = r["pdf_state"]
        if r["pdf_state"] == "ok" and r["pdf_bytes"] < 20000:
            note = "ok(仅%dKB)" % (r["pdf_bytes"] // 1024)
        if r["short"]:
            note += " 页数不足:" + ",".join("%s=%d" % (k, v) for k, v in r["short"].items())
        hidden = [c for c in (r.get("missing_all") or []) if c not in r["missing"]]
        if hidden:
            note += " 另缺:" + ",".join(hidden)   # --channel 过滤掉的部分, 免得误读成"只缺这一路"
        print("%-46s %-16s %-9s %5d %s" % (
            r["doc"], ",".join(r["missing"]), note, r["pages"], os.path.basename(r["root"])))
    all_miss = [c for r in rows for c in (r.get("missing_all") or r["missing"])]
    print("\n合计 %d 篇; 缺 dots=%d, 缺 paddle=%d, 缺 mineru=%d" % (
        len(rows), all_miss.count("dots"), all_miss.count("paddle"), all_miss.count("mineru")))


def redraw_only(roots, args):
    """渠道已齐但下游没跑完(进程被中断)时, 只重建呈现层, 不再碰 API。"""
    import stages
    docs = args.doc or []
    if not docs:
        print("--redraw-only 需要 --doc 指定篇目")
        return 2
    ids = list(DOWNLOAD_STAGES) + (list(META_STAGES) if args.with_meta else [])
    rc = 0
    for root in roots:
        root = os.path.abspath(root)
        for doc in docs:
            dd = os.path.join(root, doc)
            if not os.path.isdir(dd):
                continue
            present = _ch_status(dd)["present"]
            pdf = pdf_of(root, doc)
            print("=" * 20, doc, "| 现有渠道:", ",".join(present) or "无")
            t0 = time.time()
            try:
                r = stages.run(doc, ids, pdf=pdf, out_root=root, log=print)
            except Exception as e:
                print("  [异常] %s: %s" % (type(e).__name__, str(e)[:150]))
                rc = 1
                continue
            ok = bool(r.get("ok"))
            print("  下游重跑 %s 用时 %.1fs %s"
                  % ("成功" if ok else "失败", time.time() - t0, r.get("error") or ""))
            write_status(dd, {"doc": doc, "missing_before": [], "present_after": present,
                              "channels": {}, "ok": not _ch_status(dd)["missing"],
                              "redraw": {"ok": ok, "error": r.get("error")}})
            if not ok:
                rc = 1
    return rc


def main(argv=None):
    ap = argparse.ArgumentParser(description="只补缺失渠道(复用已成功两路的缓存)")
    ap.add_argument("--root", action="append", default=None,
                    help="产物根, 可多次; 默认 out")
    ap.add_argument("--doc", action="append", default=None, help="只处理指定 doc, 可多次")
    ap.add_argument("--channel", default=None, help="只补指定渠道, 逗号分隔: dots,paddle,mineru")
    ap.add_argument("--scan", action="store_true", help="只扫描, 不写盘")
    ap.add_argument("--apply", action="store_true", help="执行补齐(不加则等同 --scan)")
    ap.add_argument("--limit", type=int, default=0, help="最多处理几篇")
    ap.add_argument("--jobs", type=int, default=1, help="跨文档并发, 默认 1(串行)")
    ap.add_argument("--wait-slot", type=int, default=20, help="抢 ocr_api 名额最多等几秒(整轮短路, 不需要长等)")
    ap.add_argument("--retry-busy", type=int, default=3, help="名额忙的文档在末尾重试几轮")
    ap.add_argument("--retry-wait", type=int, default=90, help="重试轮之间的等待秒数")
    ap.add_argument("--no-downsample", dest="downsample", action="store_false",
                    help="不启用 dots 大图降采样")
    ap.add_argument("--big-threshold", type=int, default=3000, help="内嵌图宽超过则降采样")
    ap.add_argument("--max-upload-mb", type=int, default=20,
                    help="PDF 超过该体积则直接用页图合成件上传(dots 大文件上传会被服务端断链)")
    ap.add_argument("--dpi", type=int, default=150, help="合成 PDF 的 dpi")
    ap.add_argument("--no-redraw", action="store_true", help="只取渠道产物, 不重跑下游阶段")
    ap.add_argument("--redraw-only", action="store_true",
                    help="只重跑 Downstream(渠道已齐但下游中断, 如进程被批量删除保护打断的篇目); 需配 --doc")
    ap.add_argument("--with-meta", action="store_true", help="下游连带重算元数据字段(较慢)")
    ap.add_argument("--paddle-q", type=int, default=1800, help="paddle 排队超时(仅本次)")
    ap.add_argument("--mineru-q", type=int, default=7200, help="mineru 排队超时(仅本次)")
    ap.add_argument("--dots-timeout", type=int, default=1800, help="dots 单次超时(仅本次)")
    ap.add_argument("--report", default=None, help="报告输出路径(默认 reports/backfill_<ts>.json)")
    a = ap.parse_args(argv)

    roots = a.root or [os.path.join(HERE, "out")]
    only_ch = [c.strip() for c in (a.channel or "").split(",") if c.strip()] or None
    if a.redraw_only:
        return redraw_only(roots, a)
    rows = []
    for root in roots:
        rows.extend(scan(os.path.abspath(root), only_docs=set(a.doc or []) or None, only_ch=only_ch))

    print_scan(rows)
    if not a.apply:
        print("\n(只扫描。加 --apply 执行补齐)")
        return 0
    if not rows:
        return 0
    todo = rows[:a.limit] if a.limit > 0 else rows
    print("\n开始补 %d 篇, 并发 %d\n" % (len(todo), a.jobs))

    tmpdir = tempfile.mkdtemp(prefix="backfill_ch_")
    fp, cfg = make_cfg(tmpdir, a.paddle_q, a.mineru_q, a.dots_timeout)
    import pipeline
    import pipeline_io as _io
    _io.CFG_FP, _io.CFG = fp, cfg
    pipeline.CFG = cfg        # 渠道启用开关/缺渠道判定与本次调参同源(channel_enabled 读它)
    print("临时配置: %s (paddle queue=%s, mineru queue=%s)\n"
          % (fp, cfg["paddle_api"]["queue_timeout"], cfg["mineru_api"]["queue_timeout"]))

    t_all = time.time()
    results = []

    def _one(row):
        print("=" * 20, row["doc"])
        try:
            return process(row, a, tmpdir)
        except Exception as e:
            print("  [异常] %s: %s" % (type(e).__name__, str(e)[:150]))
            return {"doc": row["doc"], "root": row["root"], "ok": False,
                    "missing_before": row["missing"], "error": str(e)[:200]}

    def _busy(r):
        ch = r.get("channels") or {}
        return bool(ch) and all((v or {}).get("reason") == "slot_busy" for v in ch.values())

    pending = list(todo)
    for rnd in range(a.retry_busy + 1):
        if not pending:
            break
        if rnd:
            print("\n>>> 第 %d 轮重试 %d 篇(上轮名额忙), 先等 %ds\n" % (rnd, len(pending), a.retry_wait))
            time.sleep(a.retry_wait)
        nxt = []
        if a.jobs > 1:
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=a.jobs) as ex:
                out = list(ex.map(_one, pending))
            results.extend(out)
            nxt = [p for p, r in zip(pending, out) if _busy(r)]
        else:
            # 名额是全局资源: 这一篇没抢到, 紧接着的也抢不到。整轮短路, 余下计入待重试,
            # 否则 48 篇 × wait_slot 会白白空转一个多小时。
            blocked = False
            for row in pending:
                if blocked:
                    nxt.append(row)
                    continue
                r = _one(row)
                results.append(r)
                if _busy(r):
                    blocked = True
                    nxt.append(row)
        pending = nxt
    # 同一篇可能被重试过多轮: 汇总取最后一次
    final = {}
    for r in results:
        final[r["doc"]] = r
    results = list(final.values())
    results.sort(key=lambda r: r["doc"])

    got_any = [r for r in results if any((v or {}).get("ok") for v in (r.get("channels") or {}).values())]
    fixed = [r for r in results if r.get("ok")]
    partial = [r for r in got_any if not r.get("ok")]
    failed = [r for r in results if r not in got_any and r not in fixed]
    busy = [r for r in results if not got_any and all(
        (v or {}).get("reason") == "slot_busy" for v in (r.get("channels") or {}).values())
        and r.get("channels")]
    print("\n" + "=" * 46)
    print("完成 %d 篇, 用时 %.0fs: 三渠道齐全 %d, 部分补齐 %d, 未补到 %d (其中名额忙 %d)"
          % (len(results), time.time() - t_all, len(fixed), len(partial), len(failed), len(busy)))
    for r in results:
        mark = "OK  " if r.get("ok") else ("部分" if r in got_any else "失败")
        print("  %-6s %-46s 现有=%s %s" % (
            mark, r["doc"], ",".join(r.get("present_after") or []), r.get("error") or ""))

    rep = a.report or os.path.join(HERE, "reports",
                                   "backfill_%s.json" % datetime.datetime.now().strftime("%Y%m%d_%H%M%S"))
    os.makedirs(os.path.dirname(rep), exist_ok=True)
    with io.open(rep, "w", encoding="utf-8") as fh:
        json.dump({"when": datetime.datetime.now().isoformat(timespec="seconds"),
                   "roots": roots, "scanned": len(rows), "attempted": len(results),
                   "fixed": len(fixed), "partial": len(partial), "failed": len(failed),
                   "slot_busy": len(busy),
                   "config": {"paddle_queue_timeout": a.paddle_q, "mineru_queue_timeout": a.mineru_q,
                              "downsample": a.downsample, "big_threshold": a.big_threshold},
                   "results": results}, fh, ensure_ascii=False, indent=1)
    print("报告: %s" % rep)
    return 0


if __name__ == "__main__":
    sys.exit(main())
