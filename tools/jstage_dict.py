# -*- coding: utf-8 -*-
"""抓 J-STAGE 官方刊名: 刊代码(cdjournal) -> 日文名/英文名/ISSN。

为什么需要
----------
文件名 `<seq>_<刊代码>_<卷>_<期>_<文章ID>` 里的刊代码是唯一稳定键, 但 PDF 页眉常缺刊名
或只印缩写(全库 867/1775 篇 journal 为空, 403 个代码整刊抽不出)。页眉抽取是"从纸面猜",
而 J-STAGE Web API 的 `cdjournal` + `material_title` 是出版方登记的元数据, 属于外部权威
来源, 适合做页眉抽不出时的兜底, 也可反过来校验页眉抽出来的值。

接口
----
    GET https://api.jstage.jst.go.jp/searchapi/do?service=3&cdjournal=<code>&count=1

service=3 是文章检索, 但每条记录都带 `cdjournal` 与 `material_title{en,ja}` 和 ISSN,
`count=1` 只取一条即可拿到刊名(整刊上万篇, 不取全量)。返回码:
    0 / WARN_002  正常(带数据)
    ERR_001       代码不存在

关键守卫: 返回的 `<cdjournal>` 必须与请求的代码逐字相等。API 对未知代码会做模糊匹配
返回别的刊(实测 `nonexistentcode123` 返回 ERR_001, 但部分近似代码会返回邻近期刊),
不校验就会把 A 刊的名字按到 B 刊头上。

产物
----
    metapy/data/jstage_journals.json   字典本体(按代码排序)
    <log>/fetch_log.jsonl              逐请求追加日志(先写日志再落库, 可续传)
    <log>/manifest.json                计数 + sha256 + 抓取时间
"""
import argparse
import hashlib
import json
import os
import random
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_OUT = os.path.join(ROOT, "metapy", "data", "jstage_journals.json")
API = "https://api.jstage.jst.go.jp/searchapi/do"
UA = "Mozilla/5.0 (compatible; multidoc-ocr-compare metadata backfill)"

_CODE_OK = re.compile(r"^[a-z][a-z0-9.]{1,40}$")

_rx_cd = re.compile(r"<cdjournal>\s*(.*?)\s*</cdjournal>")
_rx_mat = re.compile(r"<material_title>(.*?)</material_title>", re.S)
_rx_tag = re.compile(r"<(en|ja)>(.*?)</\1>", re.S)
_rx_status = re.compile(r"<status>\s*(.*?)\s*</status>")
_rx_total = re.compile(r"<opensearch:totalResults>\s*(\d*)\s*</opensearch:totalResults>")
_rx_issn = re.compile(r"<prism:issn>\s*(.*?)\s*</prism:issn>")
_rx_eissn = re.compile(r"<prism:eIssn>\s*(.*?)\s*</prism:eIssn>")
_rx_cdata = re.compile(r"^<!\[CDATA\[(.*?)\]\]>$", re.S)


def _rel(p):
    """跨盘符(--out 指到 C: 时)不能 relpath, 退化为绝对路径。"""
    try:
        return os.path.relpath(p, ROOT)
    except ValueError:
        return os.path.abspath(p)


def _txt(s):
    s = (s or "").strip()
    m = _rx_cdata.match(s)
    return (m.group(1) if m else s).strip()


class Pacer(object):
    """全局最小请求间隔, 保证不并发轰站。"""

    def __init__(self, interval):
        self.interval = interval
        self.lock = threading.Lock()
        self.next_at = 0.0

    def wait(self):
        with self.lock:
            now = time.time()
            if now < self.next_at:
                time.sleep(self.next_at - now)
                now = time.time()
            self.next_at = now + self.interval


def fetch(code, pacer, timeout=25, retries=4):
    """返回 (record|None, http, note)。record 为 None 表示这个代码没有可用刊名。"""
    url = API + "?" + urllib.parse.urlencode(
        {"service": 3, "cdjournal": code, "count": 1})
    last = ""
    for i in range(retries):
        pacer.wait()
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        body, http = None, 0
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                body = r.read().decode("utf-8", "replace")
                http = r.getcode()
        except urllib.error.HTTPError as e:
            last = "HTTP %s" % e.code
            http = e.code
            if 400 <= e.code < 500 and e.code != 429:
                return None, http, last      # 硬失败不重试
            time.sleep(min(8.0, 1.2 * (i + 1)) + random.uniform(0, 0.6))
            continue
        except (urllib.error.URLError, OSError) as e:   # 超时/连接重置 -- 退避重试
            last = "%s: %s" % (type(e).__name__, e)
            time.sleep(min(8.0, 1.2 * (i + 1)) + random.uniform(0, 0.6))
            continue
        if not body:
            last = "empty_body"
            time.sleep(min(8.0, 1.2 * (i + 1)))
            continue

        status = _txt(_rx_status.search(body).group(1)) if _rx_status.search(body) else ""
        total = _rx_total.search(body)
        total = int(total.group(1)) if total and total.group(1) else 0
        if status == "ERR_001" or total == 0:
            return None, http, "not_found(%s)" % (status or "empty")

        got = _txt(_rx_cd.search(body).group(1)) if _rx_cd.search(body) else ""
        if got != code:
            return None, http, "code_mismatch(want=%s got=%s)" % (code, got)

        block = _rx_mat.search(body)
        if not block:
            return None, http, "no_material_title"
        names = {}
        for k, v in _rx_tag.findall(block.group(1)):
            v = _txt(v)
            if v and k not in names:
                names[k] = v
        if not names.get("ja") and not names.get("en"):
            return None, http, "empty_material_title"
        issn = _rx_issn.search(body)
        eissn = _rx_eissn.search(body)
        rec = {
            "ja": names.get("ja", ""),
            "en": names.get("en", ""),
            "issn": _txt(issn.group(1)) if issn else "",
            "eissn": _txt(eissn.group(1)) if eissn else "",
            "articles": total,
            "fetched": time.strftime("%Y-%m-%dT%H:%M:%S"),
        }
        return rec, http, "ok"
    return None, 0, last or "exhausted"


def load_codes(args):
    codes = []
    for p in args.codes_file or []:
        with open(p, encoding="utf-8") as f:
            codes.extend(json.load(f))
    if args.scan_corpus:
        for root in ("out", os.path.join("zones", "zone_b", "out")):
            d = os.path.join(ROOT, root)
            if not os.path.isdir(d):
                continue
            for name in sorted(os.listdir(d)):
                parts = name.split("_")
                if len(parts) >= 3 and _CODE_OK.match(parts[1]):
                    codes.append(parts[1])
    out, seen = [], set()
    for c in codes:
        c = str(c).strip()
        if c and c not in seen and _CODE_OK.match(c):
            seen.add(c)
            out.append(c)
    return sorted(out)


def _dump(known, path):
    """按代码排序写盘(原子替换), 中断时不会留下半截 JSON。"""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({k: known[k] for k in sorted(known)}, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(tmp, path)


def main():
    ap = argparse.ArgumentParser(description="抓 J-STAGE 官方刊名")
    ap.add_argument("--codes-file", action="append",
                    help="JSON 数组文件, 可重复; 与 --scan-corpus 合并")
    ap.add_argument("--scan-corpus", action="store_true",
                    help="从 out/ 与 zones/zone_b/out/ 目录名提取刊代码")
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--log-dir", default=os.path.join(
        ROOT, "coordination", "tasks", "T-20261130-JSTAGE-DICT"))
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--interval", type=float, default=0.30,
                    help="全局最小请求间隔(秒)")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--refresh", action="store_true", help="忽略已有结果重抓")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    codes = load_codes(args)
    if args.limit:
        codes = codes[:args.limit]
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    os.makedirs(args.log_dir, exist_ok=True)
    state_path = args.out
    log_path = os.path.join(args.log_dir, "fetch_log.jsonl")

    known = {}
    if os.path.isfile(state_path) and not args.refresh:
        with open(state_path, encoding="utf-8") as f:
            known = json.load(f)
    else:
        # 续传: state 还没落盘(上次中途被杀)时, 用逐请求日志回放已拿到的条目。
        if os.path.isfile(log_path) and not args.refresh:
            with open(log_path, encoding="utf-8") as f:
                for line in f:
                    try:
                        r = json.loads(line)
                    except ValueError:
                        continue
                    if r.get("rec") and r.get("code"):
                        known[r["code"]] = r["rec"]
    todo = [c for c in codes if c not in known]
    print("代码总数 %d | 已有 %d | 待抓 %d | workers=%d interval=%.2fs"
          % (len(codes), len(known), len(todo), args.workers, args.interval))
    if args.dry_run or not todo:
        return 0

    pacer = Pacer(args.interval)
    lock = threading.Lock()
    done = [0]
    logf = open(log_path, "a", encoding="utf-8")
    t0 = time.time()

    def work(code):
        # 单个代码的异常不能拖垮整批(2026-11-30 实测: 一次 UnboundLocalError 报废 1243 条)
        try:
            rec, http, note = fetch(code, pacer)
        except Exception as e:
            rec, http, note = None, 0, "exc:%s: %s" % (type(e).__name__, e)
        with lock:
            logf.write(json.dumps({"code": code, "http": http, "note": note,
                                   "ok": rec is not None, "rec": rec,
                                   "ts": time.strftime("%Y-%m-%dT%H:%M:%S")},
                                  ensure_ascii=False) + "\n")
            logf.flush()
            if rec is not None:
                known[code] = rec
            done[0] += 1
            if done[0] % 50 == 0:
                _dump(known, state_path)      # 中途落盘: 被杀也不丢已抓到的
            if done[0] % 25 == 0 or done[0] == len(todo):
                el = time.time() - t0
                print("  %d/%d  成功 %d  用时 %.0fs  预计剩余 %.0fs"
                      % (done[0], len(todo), len(known), el,
                         el / done[0] * (len(todo) - done[0])), flush=True)

    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        list(ex.map(work, todo))
    logf.close()

    ordered = {k: known[k] for k in sorted(known)}
    _dump(known, state_path)
    sha = hashlib.sha256(open(state_path, "rb").read()).hexdigest()

    miss = [c for c in codes if c not in ordered]
    manifest = {
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "source": "https://api.jstage.jst.go.jp/searchapi/do?service=3",
        "requested_codes": len(codes),
        "resolved": len(ordered),
        "missing": len(miss),
        "missing_codes": miss,
        "out": _rel(state_path),
        "sha256": sha,
        "log": _rel(log_path),
    }
    with open(os.path.join(args.log_dir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)
    print("完成: 解析 %d / 请求 %d, 未解析 %d, sha256=%s"
          % (len(ordered), len(codes), len(miss), sha[:16]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
