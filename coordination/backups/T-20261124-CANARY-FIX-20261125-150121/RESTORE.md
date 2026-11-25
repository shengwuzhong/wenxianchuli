# 回退说明 — T-20261124-CHANNEL-CANARY 复审修复

这是**改动前**的工作区副本(2026-11-25 15:01 之前的状态), 用于在不依赖 git 的情况下回退。

## 内容

- 11 个文件的逐字节副本(`原名中的 / 换成 __`), sha256 记在 `MANIFEST.json`;
- 该批文件里唯一的删除项 `coordination/patches/T-20261124-CHANNEL-CANARY-webapp-rescue.patch`
  无可复制内容(已随 webapp.py 直接改造而作废), 需要时用 git 取回:
  `git show f16544d:coordination/patches/T-20261124-CHANNEL-CANARY-webapp-rescue.patch`

备份目录在 `.gitattributes` 里标了 `-text`, 入库不做换行归一 —— 所以 `git cat-file -p :<path>`
的 sha256 与 MANIFEST 完全一致(已逐个复验 11/11 MATCH), 检出即原件。

## 两种回退方式

1. 按提交回退(推荐, 改动是一个独立 commit):
   `git revert <本修复的 commit>` — 只撤这一批, 不动工作区其他改动。
2. 按文件回退:
   `cp coordination/backups/T-20261124-CANARY-FIX-20261125-150121/<name> <原名>`
   注意同名文件里 `coordination__tasks__T-20261124-CHANNEL-CANARY.json` 对应
   `coordination/tasks/T-20261124-CHANNEL-CANARY.json`。

## 这批改动本身

F1 配置注入 / F2 acquire 轮数默认 1 / F3 未跑 acquire 不判缺渠道 / F4 名额数同源 /
F5 webapp rescue 走 channel_status。逐条说明见 `coordination/reviews/T-20261124-CHANNEL-CANARY.json`
的 `fixes_applied`。
