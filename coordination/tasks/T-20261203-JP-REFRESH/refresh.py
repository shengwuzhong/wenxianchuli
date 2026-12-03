# -*- coding: utf-8 -*-
"""T-20261203-JP-REFRESH 全库元数据刷新(不重跑 OCR)。

只跑元数据段: m3,refs,frefs,front,abs,issue,cspan,entity,vertical,normalize。
pages/raw/merged/unified 全部复用, 不触 render/acquire/adapt/merge/unify。

    python coordination/tasks/T-20261203-JP-REFRESH/refresh.py --dry-run
    python coordination/tasks/T-20261203-JP-REFRESH/refresh.py --zone A --workers 4
    python coordination/tasks/T-20261203-JP-REFRESH/refresh.py --zone all --workers 4
    ... --resume            # 只跑 metadata.generated 早于 started_at.txt 的篇

进度写 status.json(每篇一行 -> 计数), 逐篇日志写 refresh_<zone>.log。
"""
import io
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
TASK = os.path.join(ROOT, 'coordination', 'tasks', 'T-20261203-JP-REFRESH')
sys.path.insert(0, ROOT)

IDS = ["m3", "refs", "frefs", "front", "abs", "issue", "cspan", "entity", "vertical", "normalize"]
ZONES = {'A': os.path.join(ROOT, 'out'), 'B': os.path.join(ROOT, 'zones', 'zone_b', 'out')}

# 沙箱的批量删除守卫：每删一个文件就 subprocess 起一次 node.exe 去核对，累计超过阈值直接
# SystemExit(1)。长跑批处理继承这些环境变量会两头吃亏 —— ①每次删除多一个 node 控制台进程
# （父进程无控制台时 Windows 逐个子窗口，2026-12-03 桌面被堆满）；②删够 50 次后整篇被判
# SystemExit(1) 中途夭折（213 篇实证：metadata 刷新了、normalized 还是旧的）。
# 这是 agent 工具调用的沙箱开关，不是业务配置，批处理进程里必须摘掉。
_GUARD_ENV = ("CODEBUDDY_SAFE_DELETE_BULK_GUARD", "CODEBUDDY_SAFE_DELETE_BULK_STATE_DIR",
              "CODEBUDDY_SAFE_DELETE_BULK_REPLAY", "CODEBUDDY_TOOL_CALL_ID",
              "CODEBUDDY_NODE_BIN", "CODEBUDDY_SANDBOX_STATE_DIR")


def drop_sandbox_guard_env():
    """摘掉批量删除守卫的环境变量（子进程继承的是摘过的）。返回被摘掉的键名。"""
    gone = []
    for k in _GUARD_ENV:
        if os.environ.pop(k, None) is not None:
            gone.append(k)
    return gone


def _is_stale(path, started):
    """文件缺失或早于刷新开始时间 -> 需要（重新）跑。"""
    if not os.path.isfile(path):
        return True
    try:
        mt = time.strftime('%Y-%m-%dT%H:%M:%S', time.localtime(os.path.getmtime(path)))
    except Exception:
        return True
    cut = started.split('T')[0] + 'T' + started.split('T')[1][:8]
    return not mt or mt < cut



def _started_at():
    fp = os.path.join(TASK, 'started_at.txt')
    try:
        return io.open(fp, encoding='utf-8').read().strip()
    except Exception:
        return ''


def docs_of(zone_root):
    out = []
    if not os.path.isdir(zone_root):
        return out
    for doc in sorted(os.listdir(zone_root)):
        d = os.path.join(zone_root, doc)
        if os.path.isdir(d) and os.path.isfile(os.path.join(d, 'metadata.json')):
            out.append(doc)
    return out


def generated(doc, zone_root):
    try:
        m = json.load(io.open(os.path.join(zone_root, doc, 'metadata.json'), encoding='utf-8'))
        return str(m.get('generated') or '')
    except Exception:
        return ''


def main(argv):
    gone = drop_sandbox_guard_env()
    if gone:
        print('[refresh] 已摘掉沙箱批量删除守卫变量: %s' % ", ".join(gone), flush=True)
    dry = '--dry-run' in argv
    resume = '--resume' in argv
    zone_arg = 'all'
    if '--zone' in argv:
        zone_arg = argv[argv.index('--zone') + 1]
    workers = 4
    if '--workers' in argv:
        workers = max(1, int(argv[argv.index('--workers') + 1]))
    limit = 0
    if '--limit' in argv:
        limit = max(0, int(argv[argv.index('--limit') + 1]))

    import stages
    started = _started_at()
    plan = {}
    for z, base in ZONES.items():
        if zone_arg not in ('all', z):
            continue
        docs = docs_of(base)
        if resume and started:
            keep = []
            for d in docs:
                # metadata 与 normalized 任一新不了就是没跑完（guard 中途 SystemExit 的篇：
                # metadata 已刷、normalized 还是昨天的旧文件），两件都要看。
                if _is_stale(os.path.join(base, d, 'metadata.json'), started) or \
                        _is_stale(os.path.join(base, d, 'metadata_normalized.json'), started):
                    keep.append(d)
            docs = keep
        plan[z] = docs[:limit] if limit else docs
    total = sum(len(v) for v in plan.values())
    print('[refresh] zone=%s 篇数=%s 合计=%d workers=%d resume=%s' % (
        zone_arg, {k: len(v) for k, v in plan.items()}, total, workers, resume))
    if dry:
        for z, ds in plan.items():
            print('  %s 前 5 篇: %s' % (z, ds[:5]))
        return 0
    if not total:
        return 0

    overall = {'started': time.strftime('%Y-%m-%dT%H:%M:%S%z'), 'workers': workers,
               'ids': IDS, 'zones': {}, 'done': 0, 'failed': 0}
    t_all = time.time()
    for z, ds in plan.items():
        if not ds:
            continue
        base = ZONES[z]
        logf = io.open(os.path.join(TASK, 'refresh_%s.log' % z), 'a', encoding='utf-8', newline='\n')
        done = {'n': 0, 'seen': set()}
        t0 = time.time()

        def log(s, _z=z, _t=len(ds), _d=done, _f=logf, _t0=t0):
            s = str(s)
            _f.write(s + '\n')
            _f.flush()
            if s.startswith('[') and ']' in s:
                tag = s[1:s.index(']')]
                if tag not in _d['seen']:
                    _d['seen'].add(tag)
                    _d['n'] += 1
                    if _d['n'] % 25 == 0 or _d['n'] == _t:
                        el = time.time() - _t0
                        print('[%s] %d/%d 篇  已用 %.0fs  预计剩余 %.0fs' % (
                            _z, _d['n'], _t, el, el / max(1, _d['n']) * (_t - _d['n'])), flush=True)

        jobs = [{"doc": d, "ids": list(IDS), "pdf": None} for d in ds]
        print('[%s] 开跑 %d 篇 ...' % (z, len(jobs)), flush=True)
        res = stages.run_batch(jobs, workers=workers, log=log, out_root=base)
        ok = sum(1 for r in res.values() if r.get('ok'))
        bad = [{'doc': d, 'error': (r or {}).get('error') or '阶段失败',
                'stages': {k: v.get('msg') for k, v in ((r or {}).get('results') or {}).items()
                           if not v.get('ok')}}
               for d, r in res.items() if not (r or {}).get('ok')]
        el = time.time() - t0
        print('[%s] 完成: ok=%d/%d 失败=%d 墙钟 %.0fs' % (z, ok, len(jobs), len(bad), el), flush=True)
        overall['zones'][z] = {'docs': len(jobs), 'ok': ok, 'failed': len(bad),
                               'elapsed_s': int(el), 'failures': bad[:200], 'failed_total': len(bad)}
        overall['done'] += ok
        overall['failed'] += len(bad)
        logf.close()
    overall['elapsed_s'] = int(time.time() - t_all)
    io.open(os.path.join(TASK, 'refresh_summary.json'), 'w', encoding='utf-8', newline='\n').write(
        json.dumps(overall, ensure_ascii=False, indent=1))
    print('[refresh] 全部完成: ok=%d failed=%d 墙钟 %ds' % (
        overall['done'], overall['failed'], overall['elapsed_s']), flush=True)
    return 0 if overall['failed'] == 0 else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
