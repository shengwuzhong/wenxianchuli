# 整改工单：JP-FIX 第一轮评审整改（REWORK-20261201）

- 出单人：Integrator（DeepSeek）｜执行方：WorkBuddy
- 依据：`coordination/reviews/T-20261130-JP-FIX-STACK.md` + 10 份逐任务 review
- 基线：`main` @ `f67679f`（评审记录已入库）；你的分支 `agent/workbuddy/T-20261130-JP-FIX` @ `f4751d5`
- 总工作量：**3–5 人天**（6 项，其中 2 项 P0 必须在合并前完成）

## 0. 先看清什么已通过、不要再动

| 已 approve | 关键数字 | 别再做的事 |
|---|---|---|
| `JP-METRICS` | 386 单测全绿、快照可复现 | 除下面 `METRICS-FIX` 的两处口径外不要改 |
| `JP-JSTAGE-CHK` | 55/60 = 91.7%、错值 0 | 不要重跑抽检、不要换判据 |
| `JP-VOL` | 把期当卷 9.48% → **0.29%** | **不要再动卷/期主判据**（会打破已过的验收） |
| `QC-ABSENT` | article 判 ABSENT = 0；缺卷期 1391→**1258** | 不要放宽 `_NON_ARTICLE_TYPES` |
| `NER-COVERAGE` | 6.08% → **93.82%**，三键 1990/1990 一致 | 不要重跑 NER（成本高且已达标） |

> 本轮只做下面 6 项；**不要顺手改已 approve 的规则**。

---

## 1. `T-20261201-JP-KW-FIX` ｜ P0 ｜ 必须改 ｜ 约 1 人天

**现状**：`keywords` 273/1990 = 13.72%，与基线逐位相同（未回刷）；代码已改但数据零收益。

必须改：
1. **恢复 `kw_loc.uid`**（或同步改 `viewer.py` 并说明）——当前删除后，第 2 页及以后的关键词失去点击定位锚点；`viewer.py` 不在你原 allowed_files，本轮已加入。
2. **标记独占一行时不得无条件吞下一行**：`acc == ""` 时下一行必须"像词条"（短、含分隔符、或整行 ≤N 字且不含句末 `。．`）；补反向测试：下一行是正文/标题/机构行时不得入库。
3. **假阳性抽检**：抽 20–30 篇人工核对"新抽出的关键词是否真关键词"，把假阳性率写进 handoff。
4. 回刷后报 `keywords` 非空率（基线 13.72%），并说明回刷范围。

allowed_files：`metapy/issue.py`、`test_meta_language.py`、`viewer.py`、`coordination/audit/`、`coordination/tasks/T-20261201-JP-KW-FIX/`

验收：
- `viewer` 关键词定位在**非首页**文档可用（抽 5 篇验证，锚点命中 ≥4）；
- 反向测试通过（正文行不入库）；
- `keywords` 非空率 **> 13.72%**，且抽检假阳性率 **< 10%**；
- golden 15/15、单测全绿。

---

## 2. `T-20261201-JP-AUDIT-FIX` ｜ P0 ｜ 必须改 ｜ 约 0.5 人天

**现状**：`volume_source` 覆盖仅 196/1990 = 9.85%；`2025_1`（活断層研究 63号）被误标 `issue_fallback`；`volume_conflict` 全库恒 null（等于未启用）。

必须改：
1. **修通巻判据**：`vol_w in vol_go and vol_w in vol_on_hdr and 支持页 ≥ 2` → `header_kugou`（或新增 `tongkwan` 子态），消除 `2025_1` 这类误标。
2. **单测改真实形态**：`test_tongkwan_number_is_header_kugou` 现在是 1 页合成样本（issue 与 volume 同票）→ 假通过；改成 9 页真实形态（`vol_cands` 9 页 / `issue_cands` 1 页）。
3. **覆盖口径二选一**：要么对全部非空 `volume` 回填 `volume_source`（1829 篇量级），要么在 handoff 明写"仅定点 181 篇"并把验收下调为"181 篇 100%"。
4. `volume_conflict`：给至少 1 个非空样本并证明语义；做不到就删键并说明（不许恒 null 挂着）。

allowed_files：`metapy/issue.py`、`test_pipeline.py`、`coordination/tasks/T-20261201-JP-AUDIT-FIX/`

验收：全库 `issue_fallback` = **0**；`2025_1` 的 `volume_source` 为 `header_kugou`；单测含 9 页真实样本；覆盖口径已写死。

---

## 3. `T-20261201-JP-AUTHORS-FIX` ｜ P1 ｜ 约 1 人天

**现状**：机构会员/学位标记 67 → **6 篇**（你自述 39→0 用的是窄口径）。剩 6 篇：

| 文档 | 残留 | 根因 |
|---|---|---|
| `00716_kaigan_67_2_67_2_I_31` | `正会员 博（工）…` | 简体「会员」不在词表 |
| `02344_jscejam_70_2_70_I_375` | `博（工） 信州大学…` | 学位括号形态未覆盖 |
| `01991_kaigan_65_1_65_1_1211` | `博（工） 徳島大学…` | 同上 |
| `00856_jscejhe_71_4_71_164` | `修（工）東日本旅客鉄道…` | 同上 |
| `00235_shasetaikai_2011.1_…` | `吉野 博（東北大学）…` | **作者行误入机构**（另一根因） |
| `01115_ajg_2022s_…` | 作者行（含「博」字） | 同上 |

必须改：
1. 词表补 **简体「会员/正会员」**、**学位括号 `博（工）/修（工）/学（工）`**（右界防吃 `修士課程`）；补 `学士/修士/博士` 需更细右界。
2. 口径写明：验收是"**词表内残留 = 0**"还是"任意学位/会员残片 = 0"；当前是闭世界口径（`00766` 仍残留「学士」）。
3. `00235`/`01115` 属"作者行误入机构"，**不在本任务修**，写进遗留并单独立项。

allowed_files：`metapy/common.py`、`test_front_roles.py`、`coordination/tasks/T-20261201-JP-AUTHORS-FIX/`

验收：按新口径全库残留 = **0**；`test_front_roles.py` 含简体/括号/右界三类反例；golden 15/15。

---

## 4. `T-20261201-JP-CITE-BLOCK` ｜ P1 ｜ 约 0.5 人天（状态修正 + 一类先行）

**现状**：只交 60 篇归因表，双空 944/1990 = **47.44% 未动**；任务却置 `review`。

必须改：
1. 把 `T-20261130-JP-CITE` 状态改回 `blocked`（`claim.py set-status ... --status blocked`），不得以 review 收口。
2. 按归因表挑**占比最高的一类**先做，建议：**"原文有括号年份引用（`（著者 2019）`/`(Author 2019)`）但未抽 `citation_spans`"**；只做这一类，不要一次铺开。
3. 交付：改造前后各 20 篇对照表 + 该类命中数变化。

验收：双空率 **47.44% → ≤43%**（分步目标，不是一次到 35%）；`引文句` 非空率上升且 `参考文献` 条目准确率不回退。

---

## 5. `T-20261201-JP-PAGES-2` ｜ P1 ｜ 约 0.5 人天（**验收口径已改，重派**）

**原验收有误，现更正**（详见 review）：
- 24 篇 = **4 真页码**（`2031—2036`、`pp. 2038 to 2043`、`第657号, 1991-1999`、`Biol. Pharm. Bull. 30(11) 2031—2036`）+ **8 假区间**（起止相同）+ **12 年号**（offset=年号）。
- 目标改为：**20 篇（8 + 12）→ 0；4 篇真页码必须原样保留**。

必须改：
1. `issue.py` 的 `_pageno_of` 区分"页码"与"年号"（四位数年份不得进 offset）；`_derive_pages` 拒绝起止相同的退化区间。
2. 4 篇真页码要能通过（建议用"原文页脚/页眉出现该区间"作正向证据，而不是简单白名单）。

验收：
- 假区间 + 年号 = **0**；4 篇真页码仍在（给出 4 个 doc id 的 pages 前后对照）；
- `页码` 非空率不低于 **89.75%**；golden 15/15。

---

## 6. `T-20261201-JP-METRICS-FIX` ｜ P2 ｜ 约 0.5 人天

必须改：
1. `pages_year_span` 指标排除"原文可证为页码"的情形（否则 `JP-PAGES-2` 的 0 不可达）；口径与 `JP-PAGES-2` 一致。
2. `journal_residue` 改名（如 `in_bug_block`）或补全库口径 —— 目前它只在 132 篇块内统计，**全库 `journal` 尾部 `N 巻` 实测仍有 65 篇**，易被误读为 0。
3. 回归断言改"相对基线 + 绝对上限"双判（现在 `volume_is_issue ≤ 0.15` 比修复前基线 9.48% 还宽 1.6 倍，回退也不红）。

allowed_files：`coordination/eval/jp_metrics_snapshot.py`、`test_jp_metrics.py`

验收：新口径下 `pages_year_span` = 20（或明示扣减规则）；断言在"回退到 9.48%"时会红。

---

## 7. 执行规则

1. 顺序：`KW-FIX` → `AUDIT-FIX` → `AUTHORS-FIX` → `CITE-BLOCK` → `PAGES-2` → `METRICS-FIX`；后四项互不冲突，但都改 `metapy/issue.py` 的必须串行。
2. 每项收尾：跑验收 → **单独 commit（message 带任务 ID）** → `claim.py set-status ... --review --handoff-to deepseek`。
3. 审计：沿用你已建的 `coordination/audit/20261201-workbuddy.jsonl`；本轮新增要求：
   - 每条事件 `rollback` 必须是**可执行命令**（禁止 `<sha>`、`—` 占位）；
   - 写 `out/` 的事件必须同时记"备份目录 + 文件数"。
4. 禁止：不 push、不改写历史、不动 `layoutx/`/`webfill` 检索层/`langid.py`、不越出各任务 allowed_files、不重跑已通过项的规则。
5. 备份：本轮新增的 `out/` 写入，备份**同时落在主工作区** `coordination/backups/<任务ID>/`（不能只在 worktree 内）。

## 8. 合并路径（说明，不是你的任务）

第一轮 5 项 approve 与你本轮整改完成后，我会建**集成任务**用并集白名单过 `merge_check`（逐任务过闸门因 `coordination/audit|eval|backups` 不在 `DIFF_IGNORE` 而走不通），再合并。
