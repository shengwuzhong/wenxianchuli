# -*- coding: utf-8 -*-
"""tools/canary.py — 开工前 3~5 分钟的渠道体检(三渠道红绿灯)。

为什么需要它(2026-11-24 两起事故)
  1) dots 服务端把 `load_file_for_preview` 的 state 改成 null(预览图照常生成、推理照常出 zip),
     我们拿 state 当"可预览"判据, 60 篇全被判成"整页大图扫描件", 白跑降采样后仍失败;
  2) mineru 对 300+ 页的 PDF 直接回 `retry limit reached, please replace the file`, 11s 拒收。
  这两类都是**服务端契约漂移**, 单测和文档覆盖不到, 只有真实调用一次才暴露。
  以前是"跑 60 篇、12 分钟后才发现", 现在开工前几分钟就知道今天哪条路不能用、坏在哪一环。
  时长瓶颈是 mineru 排队(实测单格 47~208s, 三格串行), dots/paddle 一般 5~30s 就出结果。

它不判"该不该修""怎么修", 只回答: 今天三渠道还能不能用, 坏在上传/预览/推理/排队/服务端。

用法
  python tools/canary.py                    # 快检: 2 个样本(单页文本 + 37MB 大件) × 3 渠道
  python tools/canary.py --full             # 全部样本(含 14 页普通件)
  python tools/canary.py --channel dots     # 只查一路
  python tools/canary.py --pdf x.pdf        # 临时加一个样本
  python tools/canary.py --slot             # 占 ocr_api 名额(默认不占, 名额满时也能诊断)

产物
  reports/canary/<ts>.json   逐格结果(ok/秒数/失败环节/产物页数)
  退出码: 有红灯 1, 全绿/仅黄 0 —— 可直接串进批处理前面
  (样本 PDF 缺失时降级为黄灯并写明缺哪个: 体检不完整, 但不该因此卡住整批任务)
"""
import argparse
import datetime
import io
import json
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

CH_ALL = ("mineru", "dots", "paddle")
CH_ZH = {"mineru": "MinerU", "dots": "dots.ocr", "paddle": "PaddleOCR"}

# 样本按"最容易坏"的顺序排: 单页文本是基线, 大件扫描件是两个坑的交集
FIXTURES = [
    {"name": "1p_text", "doc": "01159_jsapmeeting_2018.1_0_2018.1_3502",
     "why": "1 页文本: 基线, 三渠道都该秒过"},
    {"name": "16p_37mb", "doc": "01150_stijournal_20_1_20_65",
     "why": "16 页 37MB 扫描件: 大件上传 + 大图预览两个坑"},
    {"name": "14p_text", "doc": "01163_jaems_24_2_24_29",
     "why": "14 页普通件: 多页链路", "full_only": True},
]

STAGES = [
    ("upload", ("上传", "upload", "EOF occurred", "Connection reset")),
    ("preview", ("预览", "preview", "NoPreview", "state", "page_info")),
    ("infer", ("推理", "inference", "结果 zip", "没有结果")),
    ("queue", ("排队", "queue", "轮询超时", "排队总超时")),
    ("server", ("retry limit", "HTTP 500", "状态码 500", "解析失败", "服务端")),
]


def classify(err):
    """把异常文本映射到"坏在哪一环"。认不出来就 other —— 不猜。"""
    s = str(err or "")
    for stage, keys in STAGES:
        if any(k.lower() in s.lower() for k in keys):
            return stage
    return "other"


def find_pdf(doc, roots):
    for root in roots:
        fp = os.path.join(HERE, root, doc + ".pdf")
        if os.path.isfile(fp):
            return fp
    return None


def default_roots():
    """uploads 布局有两个: 主工作区 uploads/, 工作区 zones/<zone>/uploads/。"""
    roots = ["uploads"]
    zones = os.path.join(HERE, "zones")
    if os.path.isdir(zones):
        for z in sorted(os.listdir(zones)):
            roots.append(os.path.join("zones", z, "uploads"))
    return roots


def out_pages(out_dir, ch):
    """产物页数: mineru 是整篇一个 content_list_v2, dots/paddle 是 page_N.json。"""
    if not os.path.isdir(out_dir):
        return 0
    if ch == "mineru":
        # 用 walk 的 dirpath 拼路径: mineru 的 zip 现在解出来是扁平的, 但带子目录时
        # join(out_dir, f) 会指向不存在的文件 -> 被当成"没有产物"误报红灯。
        for dp, _, fs in os.walk(out_dir):
            for f in fs:
                if f.endswith("_content_list_v2.json"):
                    try:
                        with io.open(os.path.join(dp, f), encoding="utf-8") as fh:
                            data = json.load(fh)
                        return len(data) if isinstance(data, list) and data else 1
                    except Exception:
                        return 0
        return 0
    return len([f for f in os.listdir(out_dir) if f.startswith("page_") and f.endswith(".json")])


def run_one(ch, pdf, work_dir, timeout, strict_timeout=False):
    """真跑一次。返回 dict(state=ok|warn|red, seconds, stage, error, pages)。

    超时默认判 **warn 而不是 red**: 排队久说明今天堵, 不等于渠道坏了(我们有 queue_timeout
    可扛, mineru 单格实测 40s~300s+ 波动)。--strict-timeout 时才算红。
    """
    import pipeline_io as _io
    fn = {"mineru": _io.fetch_mineru_api, "dots": _io.fetch_dots_api,
          "paddle": _io.fetch_paddle_api}[ch]
    out_dir = os.path.join(work_dir, ch + "_api")
    t0 = time.time()
    err, timed_out = None, False
    # 用线程 + 超时: 渠道内部有自己的 timeout, 但服务端挂住时它可能远大于体检能接受的时长。
    # 超时后不杀线程(Windows 无法优雅中断), 标记超时即可 —— 进程退出时它自然结束。
    from concurrent.futures import ThreadPoolExecutor
    ex = ThreadPoolExecutor(max_workers=1)
    try:
        fut = ex.submit(fn, pdf, out_dir)
        fut.result(timeout=timeout)
    except TimeoutError:
        timed_out = True
    except Exception as e:
        err = "%s: %s" % (type(e).__name__, str(e)[:160])
    finally:
        ex.shutdown(wait=False)
    el = time.time() - t0
    pages = out_pages(out_dir, ch)
    if timed_out:
        return {"state": "red" if strict_timeout else "warn", "seconds": round(el, 1),
                "stage": "timeout",
                "error": "%ds 内没跑完(排队拥堵, 不等于渠道坏; --strict-timeout 视为红)" % timeout,
                "pages": pages}
    if err:
        return {"state": "red", "seconds": round(el, 1), "stage": classify(err),
                "error": err, "pages": pages}
    if pages <= 0:
        return {"state": "red", "seconds": round(el, 1), "stage": "empty",
                "error": "调用返回但没有产物", "pages": 0}
    return {"state": "ok", "seconds": round(el, 1), "stage": "", "error": None, "pages": pages}


def render(matrix, fixtures, warn_s):
    """终端灯牌。列=样本, 行=渠道; 慢但成功标 WARN。"""
    w = max(10, max(len(f["name"]) for f in fixtures) + 2)
    wch = max(10, max(len(c) for c in CH_ZH.values()) + 2)   # "PaddleOCR" 正好 9 字, 9 会挤掉空格
    line = "%-*s" % (wch, "渠道") + "".join("%-*s" % (w, f["name"]) for f in fixtures)
    print(line)
    print("-" * len(line))
    reds, warns = [], []
    for ch in CH_ALL:
        row = "%-*s" % (wch, CH_ZH[ch])
        for f in fixtures:
            r = matrix.get(ch, {}).get(f["name"])
            if not r:
                row += "%-*s" % (w, "-")
                continue
            st = r["state"]
            if st == "ok" and r["seconds"] > warn_s:
                st = "warn"
                warns.append((ch, f["name"], r))
            elif st == "warn":
                warns.append((ch, f["name"], r))
            elif st == "red":
                reds.append((ch, f["name"], r))
            tag = {"ok": "OK", "warn": "WARN", "red": "RED"}[st]
            row += "%-*s" % (w, "%s %ds" % (tag, r["seconds"]))
        print(row)
    if reds:
        print("\n红灯明细:")
        for ch, name, r in reds:
            print("  %-8s %-12s [%s] %s" % (CH_ZH[ch], name, r["stage"], r["error"]))
    if warns:
        print("\n黄灯(能用但慢, 超过 %ds):" % warn_s)
        for ch, name, r in warns:
            print("  %-8s %-12s %.0fs" % (CH_ZH[ch], name, r["seconds"]))
    return reds, warns


def main(argv=None):
    ap = argparse.ArgumentParser(description="三渠道开工前体检(红绿灯)")
    ap.add_argument("--channel", default=None, help="只查指定渠道, 逗号分隔")
    ap.add_argument("--full", action="store_true", help="跑全部样本(默认只跑快检样本)")
    ap.add_argument("--pdf", action="append", default=None, help="临时样本 PDF 路径, 可多次")
    ap.add_argument("--timeout", type=int, default=300, help="单格体检超时秒数, 默认 300")
    ap.add_argument("--strict-timeout", action="store_true",
                    help="超时算红灯(默认只算黄灯: 排队久不等于渠道坏)")
    ap.add_argument("--warn-s", type=int, default=120, help="超过该秒数标黄, 默认 120")
    ap.add_argument("--slot", action="store_true", help="占 ocr_api 名额(默认不占, 便于名额满时诊断)")
    ap.add_argument("--report", default=None, help="结果 json 路径")
    a = ap.parse_args(argv)

    chs = [c.strip() for c in (a.channel or "").split(",") if c.strip()] or list(CH_ALL)
    bad = [c for c in chs if c not in CH_ALL]
    if bad:
        print("未知渠道: %s (可选 %s)" % (",".join(bad), ",".join(CH_ALL)))
        return 2

    roots = default_roots()
    fixtures, skipped = [], []
    for f in FIXTURES:
        if f.get("full_only") and not a.full:
            continue
        fp = find_pdf(f["doc"], roots)
        if not fp:
            print("[跳过] 样本 %s 的 PDF 找不到: %s.pdf" % (f["name"], f["doc"]))
            skipped.append(f["name"])
            continue
        fixtures.append(dict(f, pdf=fp))
    for i, fp in enumerate(a.pdf or []):
        if os.path.isfile(fp):
            fixtures.append({"name": "custom%d" % (i + 1), "pdf": os.path.abspath(fp),
                             "why": "临时样本"})
        else:
            print("[跳过] 临时样本不存在: %s" % fp)
    if not fixtures:
        print("没有可用样本, 无法体检。")
        return 2

    work_dir = tempfile.mkdtemp(prefix="canary_")   # 不删: 避免批量删除动作, 也便于事后看产物
    print("体检样本 %d 个 × 渠道 %d 路; 产物 %s\n" % (len(fixtures), len(chs), work_dir))

    matrix, t_all = {}, time.time()
    serial = a.slot or len(chs) == 1   # 占名额时必须串行, 否则自己抢自己

    def _one_channel(ch):
        got = {}
        for f in fixtures:
            slot = None
            if a.slot:
                import crossproc as _xp
                slot = _xp.Slots("ocr_api", n=_xp.slot_n(), ttl=3600, wait=20)
                slot.__enter__()
            try:
                r = run_one(ch, f["pdf"], os.path.join(work_dir, f["name"]), a.timeout,
                            a.strict_timeout)
            finally:
                if slot is not None:
                    slot.__exit__(None, None, None)
            print("  %-8s %-12s %s %ds%s" % (
                CH_ZH[ch], f["name"], r["state"].upper(), r["seconds"],
                ("  [%s] %s" % (r["stage"], r["error"][:60])) if r["error"] else ""))
            got[f["name"]] = r
        return ch, got

    if serial:
        for ch in chs:
            c, got = _one_channel(ch)
            matrix[c] = got
    else:
        # 三渠道是三个独立服务, 并行互不干扰。串行会让总时长等于"排队之和"——实测一次
        # --full 串行跑了 8 分钟(mineru 单格排队 300s), 那样就不叫"开工前几分钟"了。
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=len(chs)) as ex:
            for c, got in ex.map(_one_channel, chs):
                matrix[c] = got

    print("")
    reds, warns = render(matrix, fixtures, a.warn_s)
    # 样本缺失 = 体检不完整, 不能算全綠(2026-11-25): 大件样本被清掉后照样"全绿",
    # 等于把最容易坏的那一格静默跳过。降级为黄灯并在结论行写明缺了哪个。
    verdict = "red" if reds else ("yellow" if (warns or skipped) else "green")
    print("\n体检结论: %s (用时 %.0fs)" % (
        {"red": "有红灯, 今天这条渠道不可用",
         "yellow": ("体检不完整: 样本 %s 缺失, 未覆盖" % ",".join(skipped)) if skipped else "全绿但偏慢",
         "green": "全绿"}[verdict],
        time.time() - t_all))

    rep = a.report or os.path.join(HERE, "reports", "canary",
                                   "%s.json" % datetime.datetime.now().strftime("%Y%m%d_%H%M%S"))
    os.makedirs(os.path.dirname(rep), exist_ok=True)
    with io.open(rep, "w", encoding="utf-8") as fh:
        json.dump({"when": datetime.datetime.now().isoformat(timespec="seconds"),
                   "verdict": verdict, "elapsed_s": round(time.time() - t_all, 1),
                   "fixtures": [{"name": f["name"], "doc": f.get("doc"), "pdf": f["pdf"],
                                 "why": f.get("why")} for f in fixtures],
                   "skipped_fixtures": skipped,
                   "matrix": matrix,
                   "reds": [{"channel": c, "fixture": n, **r} for c, n, r in reds]},
                  fh, ensure_ascii=False, indent=1)
    print("报告: %s" % rep)
    return 1 if reds else 0


if __name__ == "__main__":
    rc = main()
    sys.stdout.flush()
    sys.stderr.flush()
    # 超时的格子会留下仍在轮询的线程(服务端还挂着), 正常退出会被 atexit join 卡住 ——
    # 报告已经落盘, 这里直接硬退出。
    os._exit(rc)
