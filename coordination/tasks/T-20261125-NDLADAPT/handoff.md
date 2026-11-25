# Handoff · T-20261125-NDLADAPT

**Owner 执行方**：deepseek（本次）
**涉及其他 owner 的文件**：`pipeline_io.py`（workbuddy）、`viewer.py`（trae）
→ 这两处改动**需要对应 owner 复审**后再合并；本会话按用户明确要求直接落地，已加锁并留档。

## 改了什么

把本地 NDLOCR-Lite 接成**渲染侧第 4 渠道**（`raw/ndl/` → `merged/channels` → `viewer_ndl.html`
→ 对照页第 4 栏），**不改冻结文件 `unify.py`**，因此已有 502 篇 `unified/` 不需要重算。

逐处改动与依据见 `coordination/backups/T-20261125-NDLADAPT-20261125-140024/CHANGES.md`。

| 文件 | 改动量 | 关键点 |
| --- | --- | --- |
| `merge_out.py` | 新增 `render_channels()`；`adapt_channel` 加 ndl 分支并去掉静默兜底；`merged` 数组只写三家并独立排序 | 这是"unified 零影响"的核心 |
| `pipeline.py` | `fetch_channels` 认 ndl；`jobs` 加 ndl；标题/文案按渠道数自适应 | |
| `pipeline_io.py` | `scan_inbox` 认 `__ndl`；`preserve_raw` 同路径短路 | 跨 owner |
| `viewer.py` | 渠道标记/中文名/配色/白名单/网格列数 | 跨 owner |

## 验证

- **A/B 实验**（唯一变量 `raw/ndl` 有无）：`unified/` 的 7 个 `page_N.json` **逐字节 sha256 相同**，
  `_unified_summary.json` 仅 `generated` 时间戳差 1 分钟。
- 三家块数逐项相等（91/75/114），ndl 396 块。
- `viewer_compare.html` 网格为 `1.15fr 1fr 1fr 1fr 1fr`，NDLOCR-Lite 栏在位。
- `Ran 105 tests, OK (skipped=30)`；`compileall` OK；`ner_lite.selfcheck` OK。

## 遗留 / 下一步

1. **跨 owner 复审**：`pipeline_io.py`、`viewer.py` 需 workbuddy / trae 确认后合并。
2. **竖排未验证**：本次只跑 `52_230725`（横向排版）。若要从 `_layout_ja.json` 筛 `ncols=1` 且行框高>宽
   的真竖排文档补 3–5 篇，可另开 task。
3. **ndl 未参与 unify 裁决**：它现在"可见但不投票"。要让它投票须改 `unify.py` 的 `CH`
   （`--allow-frozen`）+ 502 篇重算，属独立决策。
4. **`channels.json` 未加 `ndl` 段**：归一化坐标走免标定分支，用不到；若改为像素坐标需补 `src_w/src_h`。

## 回退

`coordination/backups/T-20261125-NDLADAPT-20261125-140024/RESTORE.md`
（用副本覆盖，**不要 `git checkout`**——工作区本来就有他人未提交改动）。
