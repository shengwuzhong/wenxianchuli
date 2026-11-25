# 改动清单 · T-20261125-NDLADAPT

**目标**：把本地 NDLOCR-Lite 接成第 4 渠道，使 `out/<doc>/` 的产物树与截图一致（多出 `raw/ndl/`、
`viewer_ndl.html`、对照页多一栏），**同时不改动冻结文件 `unify.py`、不重算已有 502 篇 `unified/`**。

**存档/回退**：`RESTORE.md`（同目录），备份 id `T-20261125-NDLADAPT-20261125-140024`。

---

## 一、改动逐处

### 1. `merge_out.py`（DeepSeek owner）

| 位置 | 改动 | 理由 |
| --- | --- | --- |
| 顶部 `CH` 之后 | 新增 `NDL = "ndl"` 与 `render_channels(doc_dir)` | 只在 `raw/ndl` 有产物时才把 ndl 追加到渲染序列；老文档返回原三元组，行为不变。`KCI_NDL=0` 可全局关闭 |
| `adapt_channel()` | 加 `ndl` 显式分支；未知渠道不再兜底成 paddle | 旧代码 `return pipeline.adapt_paddle(...)` 是兜底，**拼错渠道名会被静默解析成 paddle 并产出"看起来正常"的错结果**。现在未知渠道走 stderr 提示并返回 None |
| `merge_doc()` 渠道遍历 | `for ch in CH` → `for ch in render_chs` | 让 ndl 参与适配与渲染 |
| `merge_doc()` 作证范围 | `mark_crosspage_merge(core, sizes)`、`backfill_empty_blocks(core, CH)`，`core` 只含 `CH` | 这两个函数会遍历传入的全部渠道互相作证；让 ndl 参与可能新增 `xmerge` 标记，而 unify 会读这些标记 |
| `merged/page_N.json` 的 `"merged"` 字段 | 只写 `CH` 三家，且**独立再排一次序** | `unify.py:508` 用 `merged` 全部块算行高（P20），行级窄框会把行高拉小、改变段落切分；`order_blocks` 的栏聚类也会被 ndl 的 x 分布带偏。实测未隔离时 unified 块数 11→13 |
| `merged/page_N.json` 的 `"channels"` 字段 | 含 ndl（用 `render_chs`） | 渲染/查看器读这里，ndl 必须可见 |
| `merged.md` 渲染 | `for ch in render_chs` | 多出 ndl 一章 |

### 2. `pipeline.py`（DeepSeek owner）

| 位置 | 改动 | 理由 |
| --- | --- | --- |
| `fetch_channels()` | `chans.setdefault("ndl", None)` | 让 ndl 进入渠道字典，否则 `chans.get("ndl")` 永远 None |
| `fetch_channels()` 缓存预检后 | 探测 `out/raw/ndl`，有 `page_N.json` 就复用 | NDLOCR 是本地引擎，产物落 `out/raw/ndl`，不占 API 名额、不联网 |
| `fetch_channels()` 汇总日志 | 渠道来源汇总加 `ndl` | 便于核对实际用了哪一路 |
| `jobs` 表 | 追加 `("ndl", "NDLOCR-Lite（本地）", lambda s: adapt_page_jsons(s, sizes, "ndl"))` | 生成 `viewer_ndl.html` 与 report 行 |
| 对照查看器标题 | `1:3` → 按实际渠道数 `1:N` | 4 渠道时显示 1:4 |
| `index.html` 文案 | "三渠道" → "多渠道"；"1:3 对照" → "渠道对照" | 避免文案与渠道数不符 |

### 3. `pipeline_io.py`（WorkBuddy owner）

| 位置 | 改动 | 理由 |
| --- | --- | --- |
| `scan_inbox()` | 加 `elif "__ndl" in nl: ch = "ndl"` | 否则 `inbox/<doc>__ndl` 投放式接入认不出 |
| `preserve_raw()` | 加 `src == rawd` 短路 | ndl 的源就在归档位 `out/raw/ndl`，`copytree(same→same)` 会抛错 |

### 4. `viewer.py`（Trae CN owner）

| 位置 | 改动 | 理由 |
| --- | --- | --- |
| `_CMP_DOT` / `_CMP_CN` | 加 `ndl` 的标记与中文名 | 与现有三渠道同构 |
| CSS `.dot.n` | 紫色 `#a78bfa` | 与 m 蓝 / d 黄 / p 绿区分 |
| `chs` 白名单 | 加 `"ndl"` | 对照页才会出第 4 栏 |
| 网格列数 | 写死 `1.15fr 1fr 1fr 1fr` → 按 `len(chs)` 生成 | 否则 4 渠道会错位 |

### 5. `unify.py`（**冻结，未改动**）

这是"不重算"的关键：`unify.py` 只按自己的 `CH` 三元组取块（`unify.py:207`、`516`），
`merged` 里即使出现 `"ch": "ndl"` 也会被忽略；加上上面把 ndl 排除在行高统计之外，输出完全不变。

---

## 二、验证证据

### 证据 1：A/B 实验（唯一变量 = `raw/ndl` 是否存在）

隔离目录 `out_agent/deepseek/ndl_verify/52_230725`，同一份 `pages/`、`raw/{mineru_api,dots_api,paddle_api}`，
只切换 `raw/ndl` 有/无，各跑一遍 `merge_out.py` + `unify.py`：

```
文件集合一致: True | 8 vs 8
差异文件数: 1   →  _unified_summary.json
    .generated: '2026-11-25 14:05' -> '2026-11-25 14:04'
```

**7 个 `page_N.json` 逐字节 sha256 相同**，摘要文件仅"生成时间"相差 1 分钟。
即：加 ndl 对 `unified/` 的内容影响为零。

### 证据 2：三方块数不变

| 文档 | mineru | dots | paddle | ndl |
| --- | --- | --- | --- | --- |
| 52_230725 加 ndl | 91 | 75 | 114 | **396** |
| 52_230725 不加 ndl | 91 | 75 | 114 | — |

三家块数逐项相等，说明 ndl 没有触发新的跨页标记或空块回填。

### 证据 3：产物与查看器

```
ndl 适配      7 页 / 396 块
viewer_ndl.html      133,849 B
viewer_compare.html  539,827 B / 676 块
网格: grid-template-columns:1.15fr 1fr 1fr 1fr 1fr   ← 左原图 + 4 渠道
NDLOCR-Lite 出现 139 次；MinerU 267 / dots.ocr 160 / PaddleOCR 140
```

### 证据 4：回归

```
python -m compileall -q merge_out.py pipeline.py pipeline_io.py viewer.py   → OK
python -c "import ner_lite; assert ner_lite.selfcheck()==0"                 → OK
.venv/Scripts/python.exe -m unittest test_pipeline.py                      → Ran 105 tests, OK (skipped=30)
```

---

## 三、怎么用

**单篇**（产物已就位时，只重算合并层）：

```bash
# 1) 把 NDLOCR 输出的 page_N.json 放进 out/<doc>/raw/ndl/（归一化 0-1 坐标即可，免标定）
# 2) 重跑合并与归一化
python merge_out.py --out out
python unify.py <doc> --out out
```

**整条流水线**：`out/<doc>/raw/ndl/` 已存在时，`pipeline.py` 会自动把它当一个渠道，
`index.html` 的 report 会多一行，`viewer_ndl.html` 与 `viewer_compare.html` 自动带第 4 栏。

**关掉**：`KCI_NDL=0`，`merge_out` 立刻退回三渠道行为（不动已生成产物）。

**inbox 投放**：目录名带 `__ndl`，如 `inbox/52_230725__ndl/`。

---

## 四、边界与未做的事

1. **没有改 `unify.py`**，所以 `unified/` 的合并决策仍只由三家产生。ndl 目前是"可见但不投票"的
   第 4 栏。若将来要让 ndl 参与裁决，必须改 `unify.py` 的 `CH`（需 `--allow-frozen`），
   且 502 篇 `unified/` 全部重算、平手结果可能改变。
2. **`channels.json` 未加 `ndl` 段**。`adapt_page_jsons` 对归一化坐标走免标定分支，用不到；
   若将来 NDLOCR 产物改成像素坐标，需要加 `"ndl": {"src_w":..., "src_h":...}`。
3. **本次验证只覆盖 1 篇**（`52_230725`，横向排版）。竖排场景没验，选它是因为它是既有抽检件、
   三渠道产物齐全。
4. **`_layout_ja.json` / `_m3_xpage.json` 是上游阶段产物**，只跑 `merge_out + unify` 不会重建，
   所以拿隔离目录的 unified 与历史 `out/` 的 unified 比会看到跨页标记差异——那是缺上游产物，
   不是这次改动引起的（A/B 实验已隔离掉这个变量）。
5. `out_agent/deepseek/ndl_verify/` 是验证目录，可直接删除；`raw/` 那份 14MB 是多渠道副本。
