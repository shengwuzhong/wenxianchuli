# -*- coding: utf-8 -*-
"""T-20261203-JP-REFRESH 写前备份: 把每篇的 metadata*.json 逐字节复制到
coordination/backups/T-20261203-JP-REFRESH/{A,B}/<doc>/, 并落 MANIFEST(sha256)+RESTORE.md。

默认 dry-run; --apply 才写。
    python coordination/tasks/T-20261203-JP-REFRESH/backup_meta.py            # 干跑
    python coordination/tasks/T-20261203-JP-REFRESH/backup_meta.py --apply    # 落盘
    python coordination/tasks/T-20261203-JP-REFRESH/backup_meta.py --verify   # 复核 sha256
"""
import glob
import hashlib
import io
import json
import os
import shutil
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
TASK = 'T-20261203-JP-REFRESH'
BK = os.path.join(ROOT, 'coordination', 'backups', TASK)
if '--suffix' in sys.argv:
    # 第二轮(只重跑后处理)单独一套, 不覆盖刷新前的备份
    BK = BK + '_' + sys.argv[sys.argv.index('--suffix') + 1]
ZONES = (('A', os.path.join(ROOT, 'out')), ('B', os.path.join(ROOT, 'zones', 'zone_b', 'out')))


def sha256(fp):
    h = hashlib.sha256()
    with open(fp, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def docs():
    for z, base in ZONES:
        if not os.path.isdir(base):
            continue
        for doc in sorted(os.listdir(base)):
            d = os.path.join(base, doc)
            if os.path.isdir(d) and os.path.isfile(os.path.join(d, 'metadata.json')):
                yield z, doc, d


def main(argv):
    apply_ = '--apply' in argv
    verify = '--verify' in argv
    manifest_fp = os.path.join(BK, 'MANIFEST.json')
    manifest = {'task': TASK, 'created': time.strftime('%Y-%m-%dT%H:%M:%S%z'),
                'zones': {}, 'files': {}, 'docs': 0, 'bytes': 0}

    if verify:
        m = json.load(io.open(manifest_fp, encoding='utf-8'))
        bad = 0
        for z, doc, d in docs():
            for name, rec in (m['files'].get(z, {}).get(doc) or {}).items():
                dst = os.path.join(BK, z, doc, name)
                if not os.path.isfile(dst) or sha256(dst) != rec['sha256']:
                    bad += 1
                    print('MISMATCH', z, doc, name)
        print('verify: docs=%d bad=%d' % (m['docs'], bad))
        return 1 if bad else 0

    n = nf = size = 0
    for z, doc, d in docs():
        srcs = sorted(glob.glob(os.path.join(d, 'metadata*.json')))
        if not srcs:
            continue
        n += 1
        entry = {}
        for src in srcs:
            name = os.path.basename(src)
            dst_dir = os.path.join(BK, z, doc)
            dst = os.path.join(dst_dir, name)
            st = os.stat(src)
            entry[name] = {'sha256': sha256(src), 'size': st.st_size,
                           'mtime': time.strftime('%Y-%m-%dT%H:%M:%S', time.localtime(st.st_mtime))}
            size += st.st_size
            nf += 1
            if apply_:
                os.makedirs(dst_dir, exist_ok=True)
                if not (os.path.isfile(dst) and sha256(dst) == entry[name]['sha256']):
                    shutil.copy2(src, dst)
        manifest['files'].setdefault(z, {})[doc] = entry
    manifest['docs'] = n
    manifest['bytes'] = size
    print('%s: docs=%d files=%d bytes=%.1fMB -> %s' % (
        'APPLIED' if apply_ else 'DRY-RUN', n, nf, size / 1048576.0, BK))
    if not apply_:
        return 0

    os.makedirs(BK, exist_ok=True)
    with io.open(manifest_fp, 'w', encoding='utf-8', newline='\n') as f:
        f.write(json.dumps(manifest, ensure_ascii=False, indent=1))
    with io.open(os.path.join(BK, 'RESTORE.md'), 'w', encoding='utf-8', newline='\n') as f:
        f.write(u'''# T-20261203-JP-REFRESH 回滚说明

## 备份是什么

%ss 逐字节复制了 `out/` 与 `zones/zone_b/out/` 下**全部有 metadata 的文档**的 `metadata*.json`
（`metadata.json` / `metadata_normalized.json` / `metadata_audit.json` / `metadata_translated.json`）。
共 **%d 篇 / %d 个文件 / %.1f MB**，逐文件 sha256 在 `MANIFEST.json`。

目录结构：

```
coordination/backups/T-20261203-JP-REFRESH/
├── MANIFEST.json          # {zones:{A,B 根路径}} + {files:{A|B:{<doc>:{<name>:{sha256,size,mtime}}}}}
├── RESTORE.md             # 本文件
├── A/<doc>/metadata*.json # 主库 1545 篇里有 metadata 的部分
└── B/<doc>/metadata*.json # B 区
```

## 怎么回滚

单篇：

```
copy /Y coordination\\backups\\T-20261203-JP-REFRESH\\A\\<doc>\\metadata.json out\\<doc>\\metadata.json
```

整区（PowerShell，逐字节覆盖，不删除多余文件）：

```powershell
$bk='D:\\处理工具\\2\\multidoc-ocr-compare-main\\coordination\\backups\\T-20261203-JP-REFRESH'
Copy-Item -Path "$bk\\A\\*" -Destination 'D:\\处理工具\\2\\multidoc-ocr-compare-main\\out' -Recurse -Force
Copy-Item -Path "$bk\\B\\*" -Destination 'D:\\处理工具\\2\\multidoc-ocr-compare-main\\zones\\zone_b\\out' -Recurse -Force
```

回滚后跑 `python coordination/eval/eval_16class.py` 复核（应回到刷新前的
`coordination/tasks/T-20261203-JP-REFRESH/eval_before.json` 数字）。

## 复核备份本身

```
python coordination/tasks/T-20261203-JP-REFRESH/backup_meta.py --verify
```

## 注意

- 回滚**只恢复 metadata 三件套**，不动 `pages/`、`raw/`、`unified/`（本卡本来就没改它们）。
- `_metadata_pre_golden.json`（golden 自带快照）不在本备份口径内，它是 golden.py 每次跑的副产物。
''' % (time.strftime('%Y-%m-%d %H:%M'), n, nf, size / 1048576.0))
    print('written:', manifest_fp, '|', os.path.join(BK, 'RESTORE.md'))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
