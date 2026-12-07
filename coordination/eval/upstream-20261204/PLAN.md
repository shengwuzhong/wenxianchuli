# 上游改动方案清单（2026-12-04）

- 上游仓库：https://github.com/KieranFinn/multidoc-ocr-compare
- 上游 HEAD：`bbddb3e`
- 对比基点：`9ddc5cd`（2026-12-02 上次评估）
- 增量：3 个提交，202 文件，+6835 / −18844 行
- 本次只做调研、对比与方案列举，**未改任何代码**

---

## 一、结论摘要

1. **没有「可直接采用」的条目。** 3 个提交里没有一项在本地日文语料上测出正收益；已实测的两项（masthead、citations）都是**日文上为 0**。
2. **需改造后采用 7 条，全部标「待验证」**：同刊异名机制、摘要尾页两条规则、GUI 三处小修、多区 NER 根。
3. **仅借鉴机制 5 条**：灰度切换 + 旧结果留存、信号池（已落地）、publish/baseline 双写、tests 重组、外部权威库比对框架。
4. **不适用 13 条**，逐条保留原因：韩文词表/刊名/版面语法/KCI 数据，以及上游已删除而本地仍在用的功能。
5. **GUI 确有改动**：`e02bc54`（gui.py 57+/68−）与 `bbddb3e`（gui.py 23+/10−）；`viewer.py` 被删掉「双渠道人工选择」面板；`app.js`/`dashboard.css` 只是搬家（0 内容变化）；**上游不存在 `compare.html`**，对应物是 `viewer.py` 生成的 `viewer_compare.html`。

---

## 二、GUI / compare.html 专项核查

| 提交 | 文件 | 改动点 | 对本地 GUI 是否适用 |
| --- | --- | --- | --- |
| `e02bc54` | `gui.py` | 移除「layoutx 抽取」独立按钮（`btn_layoutx`） | ❌ 本地从来没有这个按钮（`grep btn_layoutx` = 0） |
| `e02bc54` | `gui.py` | 状态筛选「非正规」→「特殊」，标签 `qc_nonregular`/`qc_novol` → `doc_special`，备注列前缀「特殊 · type」 | ❌ 本地 qc 没有 `special_type` 字段（`grep special_type` = 0），且本地把「免卷期刊」单列为紫色 `qc_novol`；改造需重做 qc 语义，收益不抵成本 |
| `e02bc54` | `gui.py` | 渠道列宽 58 → 92（三个徽标 `✔ ✔ —` 不再截断） | ✅ 本地仍是 58（`gui.py:748`），**适用且零风险** |
| `e02bc54` | `gui.py` | 重启传 `--workspace-root`（`App(workspace=...)`） | ⚠️ 本地无该参数（`grep workspace-root` = 0）；需先有 workspace 抽象，列为 P3 |
| `e02bc54` | `gui.py` | NER 根 `NER_ROOT` 常量 → `workspaces.entity_root(out_dir)` | ⚠️ 本地仍是常量（`gui.py` `NER_ROOT = ...`）；A/B 双区时会读错 NER 目录，需改造 |
| `e02bc54` | `gui.py` | 阶段集合 `stages.workbench_ids(out)` → `stages.ORDER`/`META_IDS` | ❌ 依赖上游「layoutx 成为 ACTIVE_METADATA_ID」的 stages 重构，本地无此结构 |
| `bbddb3e` | `gui.py` | `keep_run_log()` 日志降噪（过滤 `[pipeline]`、`ner_lite 共 `、`batch n/m 已返回`） | ✅ 本地无该过滤（`grep keep_run_log` = 0），全库刷新时日志会爆量 |
| `bbddb3e` | `gui.py` | `destroy()` 里 `after("cancel", "all")` | ✅ 本地无（防关闭窗口后挂起回调报 TclError），适用 |
| `bbddb3e` | `gui.py` | `qc_of(d, out_dir=..., ner_root=...)` 显式传工作区 | ⚠️ 需配合多区改造 |
| `e02bc54` | `viewer.py` | **删除** metadata 面板的「双渠道人工选择」（`choices` / `_choice.json`，32 行） | ❌ **本地仍在使用**（`viewer.py:1777`、`:2502`），此改动对本地是功能倒退，不得采用 |
| `e02bc54` | `app.js` → `web/static/app.js` | 仅移动，0 内容变化 | — 无 UI 改动 |
| `e02bc54` | `dashboard.css` → `web/static/dashboard.css` | 仅移动，0 内容变化 | — 无 UI 改动 |
| `e02bc54` | `examples/*/viewer_compare.html` 等 5 个文件 | 删除示例产物（−1801 行） | — 非代码，无影响 |
| `e02bc54` | `odps/report.html`（新增 683 行） | KCI ODPS 报告页 | ❌ 与本地语料无关 |

**compare.html 结论：上游没有 `compare.html` 这个文件。** 与本地 `viewer_compare.html` 对应的生成器是 `viewer.py`；本次区间内它唯一的 UI 变更是**删除**双渠道选择面板，没有任何新增或改进。因此「上游改进了对照查看器 UI」这一假设不成立。

---

## 三、完整方案表

### 3.1 可直接采用

**无。** 理由：判定标准要求「通用改进必须用本地日文语料实测并优于现有方法」。本次 3 个提交里：

- 实测过的两项都更差（masthead 0/19 vs 本地 9/19；citations 0/8 vs 本地 1–49）；
- 其余通用候选（日志降噪、列宽、`after cancel`）属**本地缺失的健壮性修补**，不算「规则改进」，归入 3.2。

### 3.2 需改造后采用（7 条，均标待验证）

| # | 上游提交 | 文件:位置 | 对日文处理的收益 | 本地受影响文件 | 风险 | 优先级 | 建议动作 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| B1 | `bbddb3e` | `metapy/journals.py:214-380`（`JOURNAL_ALIASES`） | 归一同一刊的多种写法。实测本地 **104 个 DOI 前缀组中 9 组存在刊名变体，涉及 40 篇**（如 `Internal Medicine` / `Intern Med` / `Inter Med`） | `metapy/journals.py`（WorkBuddy）+ 新增日文别名表 | 误归一（同前缀不同刊）；年份区间写错会跨年误配 | **P1** | 用本地语料按 DOI 前缀/ISSN 反查生成日文别名表，先 dry-run 统计可归一 40 篇中的几篇，再决定回刷；**收益待验证** |
| B2 | `bbddb3e` | `metapy/abs.py:26-38`（`_TAIL_DECL_HEAD`） | 英文摘要尾部的「利益冲突/资助/致谢/数据可用性」短标题不再被并入摘要正文 | `metapy/abs.py` | 误把正文小节标题当边界 | P2 | 交 WorkBuddy 打补丁；用「有英文 Abstract 标题的 48 篇」验证；**待验证** |
| B3 | `bbddb3e` | `metapy/abs.py:166-190`（`_english_lead_line`） | 英文摘要前的「姓名｜机构」「Surname, Given」「罗马名+星标」短行不再被当摘要首句 | `metapy/abs.py` | 长人名或机构名误判 | P2 | 与 B2 同批；**待验证** |
| B4 | `e02bc54` | `gui.py:748`（渠道列宽） | 三渠道徽标 `✔ ✔ —` 不再被截断 | `gui.py` | 无 | P2 | 直接改 58 → 92（本地当前 58） |
| B5 | `bbddb3e` | `gui.py`（`keep_run_log`） | 全库刷新时 GUI 日志不再被 `[pipeline]` 行刷屏 | `gui.py` | 过滤过严会丢有用行（可用 `KCI_VERBOSE_LOG=1` 兜底） | P2 | 移植该函数并接到 Runner 日志钩子 |
| B6 | `bbddb3e` | `gui.py:1775`（`after("cancel","all")`） | 关闭主窗口时取消挂起回调，避免退出期 TclError | `gui.py` | 无 | P2 | 一行修改 |
| B7 | `e02bc54` | `gui.py`（`NER_ROOT` → `workspaces.entity_root`） | A/B 双区时 NER 产物根目录跟随工作区，避免读错区 | `gui.py` | 需先有 `workspaces.entity_root` 等价抽象 | P3 | 先做抽象再多区验证；**待验证** |

### 3.3 仅借鉴机制（5 条）

| # | 上游提交 | 文件:位置 | 借鉴点 | 本地受影响文件 | 风险 | 优先级 | 建议动作 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| C1 | `9ddc5cd` | `.layoutx-active` + `stages.py`/`pipeline.py` | 标记文件灰度：新抽取器上线时可切回旧链，无需改代码 | `pipeline.py`、`stages.py` | 架构改动大；本地无 layoutx 主链路 | P3 | 仅在新抽取器替换时参考，不现在做 |
| C2 | `9ddc5cd` | `layoutx/adaptation_signals.py` | 版面适配信号池：可疑结构落盘、下次消失即核销 | `coordination/eval/affiliation_signals/` | 无 | — | **已落地**（2026-12-02，机构台账；实测信号 1195 → 661） |
| C3 | `9ddc5cd` | `layoutx/extended.py`（`publish_active`/`read_baseline`） | 新结果先写独立工作区，人工确认后发布并留基线 | `pipeline.py` | 双写增加复杂度 | P3 | 机构/刊名清洗上线时参考 |
| C4 | `e02bc54` | `tests/` 目录重组 | 测试按任务分文件，替代单一巨型测试 | `test_pipeline.py`（本地 3000+ 行）、根目录 35 个 `test_*.py` | 迁移期引用路径变动 | P3 | 后续按模块拆分，不阻塞当前任务 |
| C5 | `e02bc54` | `odps/build_report.py`、`odps/report.html` | 外部权威库 vs 本地字段的比对与报告框架 | 无 | 无 | P3 | 若将来引入日文权威库（J-STAGE/Crossref）可复用该框架 |

### 3.4 不适用（13 条）

| # | 上游提交 | 文件:位置 | 不适用原因（代码/数据证据） |
| --- | --- | --- | --- |
| D1 | `bbddb3e` | `metapy/journals.py` 新增 KCI 刊名/DOI 表 | 韩国数据：Hangul 564 次、假名 0；条目为 `10.20926/etpiyc → 영유아교육` 等 |
| D2 | `bbddb3e` | `metapy/issue.py` +340 行 | 韩文卷期标识（`권/호/집`、`학회지`）与韩文投稿/录用日期；Hangul 1822、假名 0；本地 `issue.py` 已有日文规则 |
| D3 | `bbddb3e` | `metapy/front.py` `_korean_byline_with_affil` | 正则 `^([가-힣]{2,4})\s+`，只认 2–4 字韩名 |
| D4 | `bbddb3e` | `metapy/common.py` `ABS_TAIL_STOP` / `_ABS_DATE_LABEL` | 韩文「투고일자/게재확정일」与 `kci.go.kr` 页脚，日文无对应形态 |
| D5 | `bbddb3e` | `metapy/common.py` `KW_LINE` 装饰符扩展（`●○▪※**`） | 本地实测 **2/1127** 条关键词行带此前缀，收益可忽略 |
| D6 | `bbddb3e` | `layoutx/masthead.py` +430 行 | **实测 0/19**（本地现有 9/19，19 篇日文刊名金标），韩式刊头语法不触发 |
| D7 | `bbddb3e` | `layoutx/abstracts.py` +251 行 | Hangul 84、假名 0；摘要头判定绑定韩文标记 |
| D8 | `bbddb3e` | `layoutx/extract.py` +438、`signature.py` +99、`references.py` +6 | Hangul 2486 / 343 / 101，假名 0；字符类绑定 `[가-힣]` |
| D9 | `9ddc5cd` | `layoutx/citations.py` | **实测 0/8**（本地同批 1–49 条） |
| D10 | `bbddb3e`/`9ddc5cd` | `layoutx/references.py` 规则 | 韩文文献区标记；本地参考文献召回在金标上已为 1.0，无提升空间 |
| D11 | `165a941` | `odps/build_report.py` openpyxl 按需导入 | 本地无 `odps/` 模块，一行依赖修正 |
| D12 | `e02bc54` | 删除 `examples/*` 示例、`docs/REVIEW*`、重写 README | 文档与示例产物，无功能价值 |
| D13 | `e02bc54` | `gui.py` 移除 layoutx 按钮 / 「非正规」→「特殊」/ `stages.ORDER` 化 | 本地无 layoutx 按钮；本地 qc 无 `special_type`；`stages` 无 `ORDER` 结构（见第二节逐条） |
| D14 | `e02bc54` | `viewer.py` 删除 `choices` 双渠道选择 | 本地 `viewer.py:1777`、`:2502` 仍在用，属**反向改动**，不得采用 |

> 注：D13/D14 同时属于第二节 GUI 专项，此处保留以便「不适用」清单完整。

---

## 四、建议实施顺序

### 第 1 项：B1 同刊异名（P1）

**理由**：唯一有明确本地证据、且能直接改善字段准确率的候选——**9/104 个 DOI 前缀组有刊名变体，涉及 40 篇**；本地刊名金标命中目前只有 9/19。别名表是纯数据 + 小函数，可 dry-run、可回滚，不与任何韩文规则耦合。
**先决条件**：先产出一份「可归一清单」（40 篇里哪些能被唯一主名覆盖），确认收益后再改 `journals.py`。

### 第 2 项：B4 + B5 + B6 GUI 三小修（P2，可合并一次提交）

**理由**：三处都是本地确认缺失、上游已验证的健壮性修补（列宽 58→92、日志降噪、`after cancel`），改动总计约 20 行，零业务风险，且立即改善当前全库刷新时 GUI 的可用性。

**暂不做**：B2/B3（需 WorkBuddy 改 `metapy/abs.py` 且收益上限仅 48 篇）、B7（多区抽象未就绪）、C1/C3/C4/C5（架构级，等有明确触发场景）。

---

## 五、实测数据附录（本地 1538 篇语料）

| 指标 | 数值 | 用途 |
| --- | --- | --- |
| 刊名金标（19 篇）本地命中 | 9/19 | 基准 |
| 同批上游 masthead 命中 | **0/19** | D6 依据 |
| 引文 8 篇：本地 / 上游 | 1–49 / **0** | D9 依据 |
| 空摘要文档数 | 1036 | B2/B3 分母 |
| 其中含英文 `Abstract` 标题 | **48**（4.6%） | B2/B3 收益上限 |
| DOI 前缀组 / 有变体组 / 涉及篇数 | 104 / **9** / **40** | B1 依据 |
| 关键词行 / 带装饰前缀 | 1127 / **2** | D5 依据 |
| 上游改动文件韩文/假名计数 | abs 308/0、common 587/1、issue 1822/0、front 3068/0、journals 564/0、layoutx/extract 2486/0、signature 343/0、masthead 161/0、abstracts 84/0、references 101/0 | D1–D8 依据 |
| 上游增量规模 | 202 文件，+6835/−18844 | 概览 |
