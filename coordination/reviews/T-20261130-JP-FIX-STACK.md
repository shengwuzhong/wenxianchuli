# 评审：JP-FIX 窗口（WorkBuddy 分支 `agent/workbuddy/T-20261130-JP-FIX` @ `f4751d5`）

- 评审人：Integrator（DeepSeek）｜评审时间：2026-12-01 08:50（Asia/Shanghai）
- 范围：19 个提交、81 个文件（其中 70 个在 `coordination/`）
- 方法：隔离 `git archive` 快照跑 **386 单测 / 34 skip 全绿 + compileall 通过**；用**独立口径**复测全部头号指标；
  另跑其分支 `qc.py` 全量 1990 篇核 ABSENT 分布；逐提交读 diff；golden 3 篇按原文页眉核验。

## 一、结论一览

| 任务 | 结论 | 关键数字（前 → 后，同口径） |
|---|---|---|
| `JP-METRICS` | **approve** | 脚本+6 快照；386 单测全绿；指标可复现、可 diff |
| `JP-JSTAGE-CHK` | **approve** | 抽 60 篇 **55/60 = 91.7%**，错值 **0**，无法判定 5；5 级独立证据（含官方页 `citation_journal_title`） |
| `JP-VOL` | **approve** | 把期当卷 **132/1392 = 9.48% → 4/1392 = 0.29%**（达标 ≤0.4%）；卷 913→960、期 754→884 |
| `JP-AUDIT` | **changes_requested** | `volume_source` 覆盖 **196/1990 = 9.85%**；`2025_1` 被误标 `issue_fallback`；`volume_conflict` 全库恒 null |
| `JP-PAGES` | **blocked（评审确认成立）** | 24 篇 = **4 真页码 + 8 假区间 + 12 年号**；**原验收"1.21%→0"错误** |
| `JP-KW` | **changes_requested** | 代码已改但 **keywords 273/1990 = 13.72% 零变化**（未回刷）；2 个实质缺陷 |
| `JP-AUTHORS` | **changes_requested** | 机构标记 **67 → 6 篇**（它自述 39→0 为窄口径）；作者主目标 415 篇未动，77.49% 持平 |
| `JP-CITE` | **changes_requested** | 只交归因表，双空 **944/1990 = 47.44% 未动**；不应以 review 收口 |
| `QC-ABSENT` | **approve** | article 类判 ABSENT = **0**（符合纪律）；带反证 absent 约 65 篇；缺卷期 1391→**1258（63.22%）** |
| `NER-COVERAGE` | **approve** | 严格覆盖 **6.08% → 93.82%**（+1746 篇）；三键与记录 **1990/1990 一致**（1773==1773）；数据集 37→170、软件 224→358、基金 268→356 |

**总计：approve 4（METRICS / JSTAGE-CHK / VOL / QC-ABSENT）+ approve 1（NER-COVERAGE）＝5；
changes_requested 4（AUDIT / KW / AUTHORS / CITE）；blocked 1（PAGES，我的验收错）。**

> 注：`QC-ABSENT` 的 approve 同时是 `qc.py`（Integrator 负责文件）的复核凭据。

## 二、合并前必须改（2 项，都在 KW）

1. **删 `kw_loc.uid` 未同步 `viewer.py`**：`viewer.py` 用 `audit["issue"]["keywords"]["source"]["uid"]` 做
   "点击跳到原文关键词块"，uid 被删后退化为"只在第 1 页文本回找"，**第 2 页及以后的关键词失去锚点**。
   该改动提交说明未提，且 `viewer.py` 不在 KW 的 allowed_files。
2. **标记独占一行时无条件吞下一行**：`_kw_parse` 在 `acc == ""` 时直接吃下一行；`plines` 跨块后
   下一行常是正文（`本研究では…`、`【目的】…`），可整句入库为关键词；**缺反向测试**。

## 三、建议整改（合并前或紧跟 patch）

| # | 任务 | 问题 | 建议 |
|---|---|---|---|
| 3 | AUDIT | 通巻刊（如 `2025_1` 活断層研究 63号）被记 `issue_fallback`，而单测只有 1 页 → 假通过 | 改判据（`vol_w in vol_go and vol_w in vol_on_hdr and 支持页≥2` → `header_kugou`），单测改 9 页真实形态 |
| 4 | VOL | `_looks_like_hdr` 只挡长度不挡位置；`hdr_vol_seen` 无 130 字长度闸 | 加 `page<=1` 或页眉 y 带限制；补"短参考文献行"反例 |
| 5 | AUTHORS | "残留 0"是闭世界口径（`00766` 仍残留「学士」）；6 篇残留含简体「正会员」、学位括号、2 篇作者行误入 | 明确口径为"词表内残留"；作者行误入另立项 |
| 6 | QC-ABSENT | 11 篇 cover 判 UNKNOWN 但 `qc_of().label` 不提示；toc 18 篇仍 MISSING | label 增"待定"；toc 结构识别另立项 |

## 四、验收口径修正（我的错，须改）

| 项 | 原口径 | 改为 | 依据 |
|---|---|---|---|
| `pages` 指标 | "pages 形如年份 1.21% → 0" | "**假区间 8 + 年号 12 = 20 篇 → 0**；真页码 4 篇保留"，且指标需排除"原文可证为页码"的情形 | `2031—2036`、`pp. 2038 to 2043`、`第657号, 1991-1999` 是原文真实页码，归零会删正确值 |
| `volume_source` 覆盖 | "132 篇 100% 有 source" | 明确为"**定点 181 篇**内 100%"，或要求全库非空 volume 都回填 | 实测仅 196/1990=9.85% 有该键 |
| `journal_residue` 命名 | 全局口径 | 改名 `in_bug_block` 或补全库口径 | 它只在 132 篇块内统计；**全库 `journal` 尾部 `N 巻` 仍有 65 篇** |

## 五、流程问题（需人类裁定）

1. **`merge_check.py` 按任务过闸门当前走不通**：5 个提交都带 `coordination/audit|eval|backups`，
   这些既不在各任务 `allowed_files`，也不在 `merge_check` 的 `DIFF_IGNORE`（只忽略 tasks/reviews/merges）
   → 逐任务必报 `changes outside allowed_files`；且 18 个提交串在一条分支上，`main...HEAD` 无法按任务切分。
   建议：同 `T-20261130-AFFIL-INTEG` 先例，建**集成任务**用"并集白名单"过闸门。
2. **就地改写 `out/`**（AUDIT 181 篇 + AUTHORS 87 篇）：`out/` 在任务 `forbidden` 与 AGENTS §2 Generated 之列；
   备份 MANIFEST/RESTORE 与 sha256 都在（AUDIT 543/543、AUTHORS 390/390 通过），但备份实体被 `.gitignore`
   排除且只存在于 `.worktrees/workbuddy/`，主工作区没有 → **可回滚性依赖单台 worktree**。
3. **NER 1746 篇产物写在主工作区 `out_llm_trial/`（生成物，未入 git）**，覆盖率无法从提交复现；
   其 MANIFEST 只有总数、无逐文件 sha256。
4. **审计台账**：28 条（非 27），2 条空 `rollback` 仍在；"已补记"只写在追加事件 note 里且认错对象；
   `audit.py query` 缺 `--date 20261130` 时返回 0 条（日期陷阱）。

## 六、回滚可行性（实测）

| 目标 | 命令 | 结论 |
|---|---|---|
| 代码 `a2dd177` | `git revert a2dd177` | **会冲突**（`metapy/issue.py` 被后续 3 提交改到同函数；台账/报告 append-only）；且**不回退已落盘 181 篇数据** |
| 数据（AUDIT 定点回刷） | 按 `RESTORE.md` cp 回 543 文件 | **可恢复到 17:25 前**，但会连带抹掉 46 篇之后的 NER 实体新增 → 恢复后须重跑 `entity` 阶段 |

## 七、建议的下一步（按序）

1. 让 WorkBuddy 改 **KW 两项必须改**（uid + 吞行反向测试）→ 我复审 → approve；
2. 改 **AUDIT 通巻判据** + 单测改真实形态 → 复审；
3. **AUTHORS 拆分**：机构清洗子项收口 6 篇 → approve；作者抽取 415 篇另立项；
4. **CITE 状态改 blocked**，按归因表挑一类先做；
5. **PAGES 改口径重派**（20 篇假区间/年号 → 0，4 篇真页码保留）；
6. 建集成任务（并集白名单）→ `merge_check` → 合并；合并前把备份目录补到主工作区并纳入审计。
