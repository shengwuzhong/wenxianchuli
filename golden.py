# -*- coding: utf-8 -*-
"""golden.py — 黄金样本回归集(2026-11-24 上游, 2026-11-26 移植): 每修好一篇, 把它的 metadata
存成"标准答案"; 改完代码跑 golden run, 秒级知道以前修好的有没有被改坏。

  python golden.py add main 00005_jjsrt_46_4_46_400        # 冻结当前 metadata 为样本
  python golden.py add main 00005_jjsrt_46_4_46_400 --note "作者序口径"
  python golden.py run [--ws main] [--workers 4]           # 重跑元数据段并逐字段 diff
  python golden.py list
  python golden.py rm main 00005_jjsrt_46_4_46_400

为什么是 golden run 而不是"重跑全库": 改一条守卫只需证明"已知正确的还正确",
样本集(几十篇)秒级跑完; 全库 878 篇是 meta_diff/failures 的活, 不需要天天做。

样本 = golden/<ws键>/<doc>.json (metadata.json 全量拷贝, 附冻结说明)。
run 复用 stages.run_batch(一篇一子进程, 与 GUI 同实现), 阶段 = 本库收敛链元数据段
(stages.ORDER 里的 m3..cspan + 竖排/规范化), viewer/index 是 HTML 呈现, 不进样本比对。
比对忽略 "generated" 时间戳; 其余字段有任何不同即报, 由人判定是回归还是该更新样本。

本库新增(-- 相对上游):
  - 跑前把每篇的 metadata.json 备份成 `<doc>/_metadata_pre_golden.json`(在 out/ 内,
    随运行产物不入库)。回归是可逆的: 判成回归而暂时不想改代码时, 直接把这文件盖回去。
  - 阶段集合含 vertical/normalize(本库把竖排题名与字段规范化也算进元数据收敛链),
    顺序严格取 stages.ORDER, 不手抄。
"""
import argparse
import io
import json
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
# 2026-12-08: 流水线里多处用 set 决定顺序, 不同 PYTHONHASHSEED 会产生不同 metadata,
# 导致 golden 同一代码两次重跑结果不同(set 迭代序)。测试统一固定 seed, 子进程继承。
os.environ.setdefault("PYTHONHASHSEED", "0")
if HERE not in sys.path:
    sys.path.insert(0, HERE)

GOLDEN_DIR = os.path.join(HERE, "golden")
IGNORE_KEYS = {"generated"}
PRE_RUN_NAME = "_metadata_pre_golden.json"
# 本库额外的"会改 metadata"的阶段(不在 stages.META_IDS 里)。
EXTRA_IDS = ("vertical", "normalize")


def _meta_ids():
    """收敛链元数据段: 取 stages.ORDER 里属于元数据链的阶段, 顺序即执行顺序。"""
    import stages
    want = set(stages.META_IDS) | set(EXTRA_IDS)
    return [sid for sid in stages.ORDER if sid in want]


def _ws_root(ws):
    import workspaces
    return workspaces.resolve_ws_root(explicit=ws, here=HERE)


def _sample_fp(ws_name, doc):
    return os.path.join(GOLDEN_DIR, ws_name, doc + ".json")


def _load_meta(fp):
    try:
        return json.load(io.open(fp, encoding="utf-8"))
    except Exception:
        return None


_PROV_KEYS = {"uid", "box", "page"}


def _norm(v):
    """语义值归一: 剥出处键(uid/box/page), 解包 {'value':...} 置信度壳。
    golden 判"值对不对", 不判"出处标注变没变"——后者是 meta_diff/audit 的活。"""
    if isinstance(v, dict):
        if "value" in v:
            return _norm(v.get("value"))
        return {k: _norm(x) for k, x in v.items() if k not in _PROV_KEYS}
    if isinstance(v, list):
        return [_norm(x) for x in v]
    return v


def diff_meta(expected, actual):
    """逐字段 diff(忽略 IGNORE_KEYS 与出处类扰动)。返回 [(字段, 前值摘要, 后值摘要)]。"""
    out = []
    keys = [k for k in expected if k not in IGNORE_KEYS]
    for k in keys:
        b, a = _norm(expected.get(k)), _norm(actual.get(k))
        if json.dumps(b, sort_keys=True, ensure_ascii=False) \
                != json.dumps(a, sort_keys=True, ensure_ascii=False):
            out.append((k, _brief(b), _brief(a)))
    return out


def _brief(v, n=70):
    s = json.dumps(v, ensure_ascii=False)
    return s[:n] + ("…" if len(s) > n else "")


def cmd_add(ws, doc, note="", from_stored=True):
    root, name, src = _ws_root(ws)
    out_root = os.path.join(root, "out") if root else os.path.join(HERE, "out")
    fp = os.path.join(out_root, doc, "metadata.json")
    meta = _load_meta(fp)
    if meta is None:
        raise SystemExit("无 metadata: %s(先跑收敛链)" % fp)
    # 2026-12-08[T-20261208-GOLDEN-ADD] add 与 run 必须同源。
    # 旧 add 冻结的是「存量 metadata」，而 run 比的是「重跑结果」；存量含定点回刷的增量，
    # 两者不等 -> add 完 run 仍 ≠（entity 那次即如此）。默认改为先重跑该篇，冻结重跑结果；
    # 重跑失败时退回存量并告警。--from-stored 保留旧行为。
    if not from_stored:
        try:
            if os.path.isfile(fp):
                try:
                    shutil.copy2(fp, os.path.join(out_root, doc, PRE_RUN_NAME))
                except Exception:
                    pass
            # 在独立子进程里重跑（当前进程直接 run_batch 会触发
            # "semaphore or lock released too many times"，Windows 多进程 finalizer 冲突）
            ids = _meta_ids()
            tmp_root = _make_temp_root(out_root, doc)
            code = ("import json,stages;"
                    "r=stages.run_batch([{'doc':%r,'ids':%r,'pdf':None}],workers=1,"
                    "log=lambda s:None,out_root=%r);"
                    "print(json.dumps({'ok':bool((r.get(%r) or {}).get('ok'))}))"
                    % (doc, list(ids), tmp_root, doc))
            env = dict(os.environ)
            env["KCI_BATCH_CONSOLE"] = "1"
            p = subprocess.run([sys.executable, "-c", code], cwd=HERE, env=env,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=600)
            ok = b'"ok": true' in (p.stdout or b"")
            fresh = _load_meta(os.path.join(tmp_root, doc, "metadata.json"))
            if ok and fresh is not None:
                meta = fresh
            else:
                print("[golden] 警告: %s 重跑未成功，回退冻结存量" % doc)
        except Exception as ex:
            print("[golden] 警告: %s 重跑异常(%s)，回退冻结存量" % (doc, str(ex)[:60]))
    os.makedirs(os.path.dirname(_sample_fp(name, doc)), exist_ok=True)
    payload = {"doc": doc, "ws": name, "frozen_at": time.strftime("%Y-%m-%d %H:%M"),
               "frozen_by": "golden add", "note": note, "metadata": meta}
    with io.open(_sample_fp(name, doc), "w", encoding="utf-8") as fh:
        fh.write(json.dumps(payload, ensure_ascii=False, indent=1))
    print("已冻结 %s/%s (%d 字段%s)" % (name, doc, len(meta),
                                      " · " + note if note else ""))


def cmd_rm(ws, doc):
    _, name, _ = _ws_root(ws)
    fp = _sample_fp(name, doc)
    if not os.path.isfile(fp):
        raise SystemExit("无此样本: %s" % fp)
    os.remove(fp)
    print("已删除 %s/%s" % (name, doc))


def cmd_list(ws=None):
    if not os.path.isdir(GOLDEN_DIR):
        print("（无样本）")
        return
    for wname in sorted(os.listdir(GOLDEN_DIR)):
        if ws and wname != ws:
            continue
        d = os.path.join(GOLDEN_DIR, wname)
        if not os.path.isdir(d):
            continue
        docs = sorted(f[:-5] for f in os.listdir(d) if f.endswith(".json"))
        print("%s: %d 篇" % (wname, len(docs)))
        for doc in docs:
            p = json.load(io.open(os.path.join(d, doc + ".json"), encoding="utf-8"))
            print("  %-40s %s%s" % (doc, p.get("frozen_at", "?"),
                                    " · " + p["note"] if p.get("note") else ""))


def cmd_run(ws=None, workers=4):
    import stages
    root, name, src = _ws_root(ws)
    out_root = os.path.join(root, "out") if root else os.path.join(HERE, "out")
    d = os.path.join(GOLDEN_DIR, name)
    if not os.path.isdir(d):
        raise SystemExit("无样本目录: %s(先 golden add)" % d)
    samples = sorted(f[:-5] for f in os.listdir(d) if f.endswith(".json"))
    if not samples:
        raise SystemExit("无样本")
    ids = _meta_ids()
    # 2026-12-09: 英文文献归档后, golden 样本可能只存在于 archive/(00170_arfe 实证)。
    # 这类样本改用临时根跑(复制 metadata + junction unified/merged/pages), 不往生产 out/ 重建目录。
    archive_root = os.path.join(HERE, "archive")
    live = [d for d in samples if os.path.isfile(os.path.join(out_root, d, "metadata.json"))]
    moved = [d for d in samples if d not in live]
    if moved:
        print("[golden] %d 篇不在 out/, 改用 archive/ 临时根: %s" % (len(moved), ", ".join(moved)))
    print("[golden] %s · %d 篇 × %d 段 · 工作区 %s (%s)" % (name, len(samples), len(ids),
                                                            name, src))
    print("[golden] 阶段链: %s" % ",".join(ids))
    # 跑前备份: 回归可逆(样本只说明"原来是什么", 不提供文件级还原)
    backed = 0
    for doc in live:
        mp = os.path.join(out_root, doc, "metadata.json")
        if os.path.isfile(mp):
            try:
                shutil.copy2(mp, os.path.join(out_root, doc, PRE_RUN_NAME))
                backed += 1
            except Exception as ex:
                print("  ! 备份失败 %s: %s" % (doc, ex))
    if backed:
        print("[golden] 已备份跑前 metadata: %d 篇 -> out/<doc>/%s" % (backed, PRE_RUN_NAME))
    jobs = [{"doc": doc, "ids": list(ids), "pdf": None} for doc in live]
    t0 = time.time()
    results = stages.run_batch(jobs, workers=workers,
                               log=lambda s: print("  " + s), out_root=out_root) if jobs else {}
    tmp_roots = {}
    for doc in moved:
        troot = _make_temp_root(archive_root, doc,
                                os.path.join(archive_root, doc, "out"))
        tmp_roots[doc] = troot
        results.update(stages.run_batch([{"doc": doc, "ids": list(ids), "pdf": None}],
                                        workers=1,
                                        log=lambda s: print("  " + s), out_root=troot))
    # 2026-12-07: 无桌面/受限环境里 pythonw 子进程会立刻退出(exitcode=1),
    # 表现为「全部 ✗ 阶段失败」而不是真的回归。此时用 KCI_BATCH_CONSOLE=1
    # 强制回到 python.exe 再跑一次（stages.batch_child_python 的官方 opt-out）。
    if samples and all(not (results.get(d) or {}).get("ok") for d in samples):
        os.environ["KCI_BATCH_CONSOLE"] = "1"
        try:
            from multiprocessing import spawn as _mp_spawn
            _mp_spawn.set_executable(sys.executable)   # 撤掉之前的 pythonw 切换
        except Exception:
            pass
        try:
            stages._CONSOLE_FREE_READY = True          # 阻止再次切回 pythonw
        except Exception:
            pass
        print("[golden] 全部子进程失败，疑似 pythonw 子进程不可用 → 用 python.exe 重跑一次")
        results = stages.run_batch(jobs, workers=workers,
                                   log=lambda s: print("  " + s), out_root=out_root)
    wall = time.time() - t0
    n_ok = n_diff = n_fail = 0
    # 2026-12-08: run 会在生产 out/ 上重跑，结束前把跑前备份盖回，
    # 否则每跑一次 golden 就把这些篇的定点回刷增量冲掉。
    for doc in samples:
        pre = os.path.join(out_root, doc, PRE_RUN_NAME)
        cur = os.path.join(out_root, doc, "metadata.json")
        if os.path.isfile(pre):
            try:
                shutil.copy2(pre, cur)
            except Exception:
                pass
    for doc in samples:
        base = out_root if doc in live else tmp_roots.get(doc)
        res = results.get(doc) or {}
        if not res.get("ok"):
            n_fail += 1
            print("✗ %-40s 阶段失败: %s" % (doc, str(res.get("error"))[:80]))
            continue
        actual = _load_meta(os.path.join(base, doc, "metadata.json")) or {}
        expected = json.load(io.open(os.path.join(d, doc + ".json"), encoding="utf-8"))["metadata"]
        diffs = diff_meta(expected, actual)
        if diffs:
            n_diff += 1
            print("≠ %-40s %d 处差异:" % (doc, len(diffs)))
            for k, b, a in diffs[:6]:
                print("    %-14s 样本: %s" % (k, b))
                print("    %-14s 现值: %s" % ("", a))
        else:
            n_ok += 1
            print("✓ %s" % doc)
    print("\n[golden] 墙钟 %.1fs · ✓%d ≠%d ✗%d —— %s" % (
        wall, n_ok, n_diff, n_fail,
        "全部通过" if not (n_diff or n_fail) else "有差异: 逐条判定是回归还是该 golden add 更新"))
    if n_diff:
        print("[golden] 判定为回归且暂不改代码时, 用 out/<doc>/%s 盖回 metadata.json" % PRE_RUN_NAME)
    # 2026-12-08: 比对用的是本次重跑结果；结束后把跑前备份盖回，
    # 避免每次 golden 都把生产 out/ 里的定点回刷增量冲掉。
    restored = 0
    _no_restore = os.environ.get("KCI_GOLDEN_NO_RESTORE") == "1"
    for doc in (live if not _no_restore else []):
        pre = os.path.join(out_root, doc, PRE_RUN_NAME)
        cur = os.path.join(out_root, doc, "metadata.json")
        if os.path.isfile(pre):
            try:
                shutil.copy2(pre, cur)
                restored += 1
            except Exception:
                pass
    if restored:
        print("[golden] 已还原跑前 metadata: %d 篇（生产数据不受 golden 影响）" % restored)
    return 1 if (n_diff or n_fail) else 0


def _make_temp_root(out_root, doc, doc_dir=None):
    """为单篇建临时根: 复制 metadata + junction unified/merged/pages, 供 add 重跑用。
    doc_dir: 显式指定产物目录(归档样本在 archive/<doc>/out, 不是 <root>/<doc>)。"""
    import tempfile
    tmp = tempfile.mkdtemp(prefix="golden_add_")
    dst = os.path.join(tmp, doc)
    os.makedirs(dst)
    doc_dir = doc_dir or os.path.join(out_root, doc)
    src = os.path.join(doc_dir, "metadata.json")
    if os.path.isfile(src):
        shutil.copy2(src, os.path.join(dst, "metadata.json"))
    # 归档样本(<doc>/out 布局)里除 metadata.json 外的顶层文件也复制过来: 审计/查看器这类
    # 产物会被后续阶段读回(confidence 来源), 少了它们重跑结果与生产不一致。
    if doc_dir != os.path.join(out_root, doc):
        for fn in os.listdir(doc_dir):
            s0 = os.path.join(doc_dir, fn)
            if os.path.isfile(s0) and fn != "metadata.json":
                try:
                    shutil.copy2(s0, os.path.join(dst, fn))
                except OSError:
                    pass
    for sub in ("unified", "merged", "pages", "raw"):
        s = os.path.join(doc_dir, sub)
        if os.path.isdir(s):
            os.system('cmd /c mklink /J "%s" "%s" >nul 2>nul' % (os.path.join(dst, sub), s))
    # entity 阶段按 out_root 的父目录找 LLM 产物(out_llm_trial)；临时根也要链过去，
    # 否则重跑会丢 LLM 补的实体，冻结值与生产不一致。
    llm_src = os.path.join(os.path.dirname(os.path.abspath(out_root)), "out_llm_trial")
    if os.path.isdir(llm_src):
        os.system('cmd /c mklink /J "%s" "%s" >nul 2>nul' % (os.path.join(tmp, "out_llm_trial"), llm_src))
    return tmp


def main(argv):
    ap = argparse.ArgumentParser(description="黄金样本回归集")
    sub = ap.add_subparsers(dest="cmd")
    p_add = sub.add_parser("add")
    p_add.add_argument("ws")
    p_add.add_argument("doc")
    p_add.add_argument("--note", default="")
    p_add.add_argument("--from-pipeline", action="store_true",
                       help="先重跑该篇再冻结(默认冻结存量 metadata)")
    p_rm = sub.add_parser("rm")
    p_rm.add_argument("ws")
    p_rm.add_argument("doc")
    p_ls = sub.add_parser("list")
    p_ls.add_argument("ws", nargs="?")
    p_run = sub.add_parser("run")
    p_run.add_argument("--ws", default=None)
    p_run.add_argument("--workers", type=int, default=4)
    a = ap.parse_args(argv)
    if a.cmd == "add":
        return cmd_add(a.ws, a.doc, a.note, not a.from_pipeline) or 0
    if a.cmd == "rm":
        return cmd_rm(a.ws, a.doc) or 0
    if a.cmd == "list":
        return cmd_list(a.ws) or 0
    if a.cmd == "run":
        return cmd_run(a.ws, a.workers)
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
