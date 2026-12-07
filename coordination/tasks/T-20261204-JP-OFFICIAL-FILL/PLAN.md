# T-20261204-JP-OFFICIAL-FILL — 官方回填实施方案（P1/P3）

- owner: workbuddy
- 前置：dry-run 已完成（120 篇，`p1_dryrun.json`）
- 依据：3846 篇元数据；1205 篇核心字段为空；93.5% 有 J-STAGE 文章页可定位
- 状态：**方案待批，未写任何 `out/` 产物**

---

## 0. 一句话方案

只做两件事：**给空着的作者/机构填官方值（P1）、修正页码（P3）**；刊名/卷/期/参考文献一律不碰。
写入点唯一是 `metadata.json`，证据落 `official_fill.json`，`compare.html` 完全不动。

---

## 1. 范围

### 1.1 字段级（白名单，越界即放弃整篇）

| 字段 | 动作 | 依据 |
|---|---|---|
| `authors[].name` | 填空 | `citation_author` 逐人 |
| `authors[].affiliation` | 填空（条数相等时） | `citation_author_institution` 同序 |
| `affiliations[]` | 填空 | 同上，去重保序 |
| `pages` | 填空或修正 | `citation_firstpage` + `citation_lastpage` |
| 其他全部字段 | **不动** | 尤其 journal/volume/issue/funding/software/datasets/references/abstract/keywords |

### 1.2 篇级

| 集合 | 篇数 | 处理 |
|---|---|---|
| 候选池（作者空 ∪ 机构空） | 1205 | P1 扫描 |
| ├ 归属不可证 | ≈ 261 | 放弃，写 sidecar 记原因 |
| ├ 作者不在首页（二次闸门） | ≈ 50 | 降级：只写 sidecar |
| └ 可填 | ≈ 900 | 写 metadata |
| 无 J-STAGE 刊代码 | 250 | **不在范围**，显式列出 |
| 页码可疑/为空 | 待统计（抽样 7/30 错） | P3 单独跑 |

---

## 2. 数据流与写入点

```
J-STAGE 文章页 citation_* meta
        │
        ├─→ official_fill.json      （证据层：URL/时间/官方原值/归属判据/diff）
        │
        └─→ metadata.json           （唯一写入点）
                    │
                    ├─→ normalize_doc(doc)  单篇重跑 → metadata_normalized.json
                    │
                    └─→ qc.clear_cache(doc) + GUI 刷新
```

**不写**：`viewer_compare.html`、`index.html`（每次 viewer/index 阶段重建，写了必丢）、`ner_lite.json`、`merged.json`、`unified/`。

写入顺序（每篇原子化）：
1. 读 metadata → 深拷贝 `before`
2. 断言「除白名单字段外无差异」（用 `_strip` 后序列化比对），违例整篇放弃
3. 写 `metadata.json`（临时文件 + `os.replace`）
4. 写 `official_fill.json`
5. 跑 `normalize_doc`（重算 `normalized` / `name_key`）
6. 清 qc 缓存

---

## 3. 写入格式（定死，避免下游不认）

### 3.1 authors 条目

```json
{
  "name": "桑田 亜希",
  "markers": [],
  "affiliation": "厚生連JA廣島総合病院外科",
  "role": null,
  "roman": null,
  "source": "jstage_article",
  "normalized": "桑田 亜希",
  "name_key": "桑田亜希"
}
```

- `name` / `affiliation` 保留官方原样（含空格），不擅自去空格；
- `normalized` / `name_key` 交给 `normalize_meta._norm_authors` 重算，脚本不手写；
- `source` 是新增键，用于逐人追溯（normalize 的 `raw_obj` 只挑 sup/roman/affil/role，会自然忽略它）。

### 3.2 affiliations

`["厚生連JA廣島総合病院外科", "広島大学大学院医歯薬保健学研究科"]` —— 去重、保首次出现顺序。

### 3.3 pages

`{"value": "725-728", "confidence": {"level": "high", "source": "jstage_article"}, "fallback": true}`

### 3.4 official_fill.json（每篇一份，放文档目录）

```json
{
  "doc": "...", "generated": "2026-12-04T05:00:00Z",
  "url": "https://www.jstage.jst.go.jp/article/jeam/30/5/30_5_725/_article/-char/ja",
  "http": 200, "model_source": "citation_meta",
  "official": {"title": "...", "journal": "...", "authors": ["..."],
               "institutions": ["..."], "volume": "30", "issue": "5",
               "firstpage": "725", "lastpage": "728", "doi": "..."},
  "anchor": {"method": "page0_text", "author_page_hit": 3, "author_total": 3},
  "applied": [{"field": "authors", "action": "fill", "before": null, "after": ["..."], "reason": "empty"}],
  "skipped": [{"field": "affiliations", "reason": "len_mismatch(4 authors vs 5 inst)"}]
}
```

`applied[].before` 必须留原值（哪怕是 null），这是回滚与复核的唯一依据。

---

## 4. 三期

### P1｜作者/机构仅填空（本期主体）

- 触发：`authors` 为空 或 `affiliations` 为空
- 判据：见 §5
- 预计：442 篇作者（1450 人）、402 篇机构（542 单位）
- 不接受：任何对已有值的覆盖。本地有值就跳过，哪怕本地值是错的（那是 P2 的活）

### P2｜可疑值替换（视 P1 结果再定，本期不实施）

- 触发（全部要命中才替换）：
  - 作者条目含机构词 / HTML 残片（`<td`、`tr>`）/ 单字 / 纯数字
  - 机构条目含 `<td` 等标签、含「著者連絡先」「別刷請求先」
- 额外约束：**机构粒度保护** —— 官方值 fold 后长度 < 本地 0.6 倍时不覆盖，只记 `skipped.granularity`
- 规模：抽检外推 300–500 篇，需先 dry-run 定准

### P3｜页码修正

- 触发：`pages` 为空，或与官方 `first-last` fold 后不等且官方两段都非空
- 规模：抽样 7/30 不符，全库待统计
- 风险低：页码是单一值，不存在粒度问题

---

## 5. 判据（写盘前必过，任一不过即跳过）

| # | 判据 | 实现 |
|---|---|---|
| 1 | 页面归属：metadata 题名匹配 **或** 官方题名出现在 `unified/page_0.json` 主文本 | `fold()` 用 `isalnum()` 过滤（不是标点白名单） |
| 2 | 二次闸门：官方作者名在首页文本命中率 ≥ 50% | 未过的只写 sidecar，不写 metadata |
| 3 | 机构等长：`len(institutions) == len(authors)` | 不等则跳过 author 级 affiliation |
| 4 | 白名单：除 authors/affiliations/pages 外零差异 | 整篇放弃 |
| 5 | 幂等：同一篇重复跑第二次 diff 必须为空 | 迭代到不动点 |

被丢弃的候选必须写进 `official_fill.json` 的 `skipped`，**不允许静默跳过**。

---

## 6. 回刷与回滚（§5.1 定点回刷）

沿用 `T-20261203-JP-REFRESH` 的成熟流程，只换任务名：

```bash
# 1) 写前备份（逐字节 + MANIFEST sha256 + RESTORE.md）
python coordination/tasks/T-20261204-JP-OFFICIAL-FILL/backup_meta.py --apply

# 2) 干跑：只算会改什么，不写
python coordination/tasks/T-20261204-JP-OFFICIAL-FILL/fill_p1.py

# 3) 试点 50 篇
python coordination/tasks/T-20261204-JP-OFFICIAL-FILL/fill_p1.py --apply --limit 50

# 4) 全量
python coordination/tasks/T-20261204-JP-OFFICIAL-FILL/fill_p1.py --apply

# 5) 复核 / 回滚
python coordination/tasks/T-20261204-JP-OFFICIAL-FILL/verify_p1.py
python coordination/tasks/T-20261204-JP-OFFICIAL-FILL/backup_meta.py --restore
```

硬性前提：**写盘前确认 GUI（当前 pid 45724）与任何 pipeline 已停**。`out/` 同一时刻只能一个写者。

---

## 7. 验收标准

| 项 | 门槛 | 方法 |
|---|---|---|
| 人工抽检 100 篇（分层：可填 / 降级 / 放弃） | 正确率 ≥ 95%，**错值 ≤ 2%** | 逐篇核对官方页面 |
| 作者值级准确率 | 61.1% → **≥ 72%** | eval16 口径重跑 |
| 机构值级准确率 | 41.4% → **≥ 55%** | 同上 |
| 机构平均字符长度 | 不回退 > 10% | 回填前后均值对比 |
| 幂等 | 第二次 `--apply` 改 0 篇 | 脚本自检 |
| golden | **15/15** | `python golden.py run --ws main` |
| unittest / compileall | 全绿 / 0 | 常规 |
| 可追溯 | 每改动篇均有 `official_fill.json`，含 URL + 官方原值 + 前后值 | 抽查 20 份 |
| 可回滚 | `--restore` 后字节级一致 | MANIFEST sha256 全量校验 |

---

## 8. 时间预期

| 阶段 | 机时 | 人工 |
|---|---|---|
| 写 `fill_p1.py` + `backup_meta.py` + `verify_p1.py` | — | 2.5 h |
| 备份 1205 篇 metadata | 5 min | — |
| 联网抓取（全量，0.35s 间隔 + curl） | 27 min | — |
| 试点 50 篇 + 人工核对 | 3 min | 40 min |
| 全量写盘 + normalize 单篇 | 25 min | 10 min |
| 抽检 100 篇 | — | 1.5 h |
| 校验（golden/unittest/幂等） | 5 min | 20 min |
| handoff + review 准备 | — | 30 min |
| **合计** | **≈ 1.1 h** | **≈ 5.5 h（1 个工作日）** |

P3 页码：脚本 0.5 h + 跑 10 min，可并入同期。
P2：开发 1 天 + 抽检 0.5 天 ≈ 2 个工作日（本期不做）。

---

## 9. 风险

| 风险 | 影响 | 处置 |
|---|---|---|
| GUI/批处理同时在写 `out/` | 产物互相覆盖 | 写盘前停 GUI，开工前后各查一次进程 |
| 官方 `citation_*` 本身有错 | 引入干净的错误值 | 抽检必须覆盖「官方与我方不一致」的篇，不能只抽一致的 |
| 机构粒度坍缩 | 信息量下降（東大大学院→東大） | P1 不覆盖已有值；P2 加 0.6 倍长度保护 |
| 28% 归属不可证 | 可填量低于预期 | 接受；不得为了压低放弃率放宽判据（会把邻篇作者填进来） |
| 网络通道不稳 | 抓取失败 | 用 `curl.exe`（python TLS 过沙箱代理会 EOF）；失败不写任何字段 |
| Paddle/服务端排队 | 与回填无关，但会拖慢对照验证 | 回填不依赖 OCR 服务，只需 J-STAGE 页面 |
| 额度/限流 | J-STAGE 429 | 单线程 + 0.35s 间隔 + 3 次退避重试 |

---

## 10. 任务卡与文件清单

**新增**（全部在 `coordination/tasks/T-20261204-JP-OFFICIAL-FILL/`）：

| 文件 | 作用 | 状态 |
|---|---|---|
| `dryrun_p1.py` | 影响预估（只读） | ✅ 已完成 |
| `p1_dryrun.json/.md` | dry-run 报告 | ✅ |
| `fill_p1.py` | 正式回填（默认 dry-run，`--apply` 才写） | 待写 |
| `backup_meta.py` | 写前备份 / `--restore`（改自 REFRESH 版） | 待写 |
| `verify_p1.py` | MANIFEST 复核 + 幂等自检 | 待写 |
| `PLAN.md`（本文件） | 方案 | ✅ |
| `handoff.md` | 交付说明 | ✅ |

**代码改动**：无。不碰 `metapy/**`、`pipeline.py`、`qc.py`、`channels*.json`。

**claim**：
```bash
python coordination/claim.py create T-20261204-JP-OFFICIAL-FILL --owner workbuddy \
  --title "官方回填 P1/P3: 作者/机构填空 + 页码修正" \
  --files coordination/tasks/T-20261204-JP-OFFICIAL-FILL/
```

---

## 11. 待人类拍板的三件事

1. **作者名格式**：官方给「桑田 亜希」（带半角空格），本地现有值两种混用。建议保留官方原样，`name_key` 归一化由 normalize 负责 —— 是否同意？
2. **`authors[].source` 新键**：为逐人追溯新增一个键，下游 `normalize` 会忽略它。接受吗？
3. **P2 是否同期做**：不做则机构值级大概到 55% 上下；做才可能摸到 60%。建议先看 P1 实测再定。
