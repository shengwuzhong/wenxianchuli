# 工单：日文文献处理修复包（JP-FIX-20261130）

- 出单人：Integrator（DeepSeek）｜执行方：WorkBuddy
- 基线：`main` @ `5beeb7b`（ahead 99，未 push）；计划首版基于 `130d847`
- 口径分母：**1990 篇**（`out/` + `zones/zone_b/out/` 下有 `metadata.json` 者），测量时间 2026-11-30 16:32
- 总工作量估计：**11–14 人天**（8 个任务，见下表）
- 硬约束：`out/` 同一时刻只允许一个写者；每任务独立 commit；`metapy/m3.py`、`unify.py` 冻结；不改 `channels.local.json`

> **⚠️ 分母会漂移**：13:45=1915 篇 → 14:20=1952 → **16:32=1990**（执行方仍在产出新文档）。
> 但三个时点的**比例几乎不变**（±0.5pp），说明新文档只是分母增长，问题未变。
> 因此**所有验收以"比例"为主**，每个任务开工前先跑一次 `T-JP-METRICS` 快照，
> 用**同一分母的前后对比**判定，不要拿本文的绝对数当硬指标。

> **✅ 开工窗口**：16:32 实测工作树**完全干净**、无 `T-JP-*` 任务被领取、无进行中的批量写 `out/`。
> 这是最适合派发本工单的时刻。

---

## 0. 现状数字（所有验收都以这张表为准）

| 指标 | 当前值（16:32 复测，n=1990） | 占比 | 13:45 基线（n=1915） |
|---|---|---|---|
| 期刊非空 | 1856 / 1990 | **93.3%**（缺 134） | 93.0% |
| 卷非空 | 913 / 1990 | 45.9%（缺 1077） | 46.4% |
| 期非空 | 754 / 1990 | 37.9%（缺 1236） | 38.1% |
| **缺卷或缺期** | **1391** | **69.9%** | 69.5% |
| **把期当卷**（`volume==doc-id.issue` 且 `!=doc-id.vol`） | **132 / 1392 可解析** | **9.5%** | 126 / 1333（9.5%） |
| ├ journal 仍残留 `N 巻/卷`（诊断可见） | 65 | — | 52 |
| └ 首页原文可证（含 `N巻`/`Vol. N`） | **73** | 占 132 的 55% | 71 |
| pages 形如年份区间（如 `2015-2016`） | 24 | 1.2% | 22（1.1%） |
| 作者空且正文非空 | 415 | 20.9% | 399（20.8%） |
| 引文句与脚注**同时**为空（qc 要求二存一） | 944 | **47.4%** | 893（46.6%） |
| 关键词空但 `keywords_auto` 非空 | 1360 | 68.3% | 1308 |
| 机构空 | 680 | 34.2% | 657（34.3%） |
| 科学数据集非空 | 37 | 1.9% | 37 |

> **所有比例 3 次测量（13:45 / 14:20 / 16:32）基本不变**（±0.5pp 内），说明分母增长只是新文档产出，
> 工单里的 8 个问题**一个都没被解决**。比例口径可直接沿用。

### 0.1 复现命令（验收与自测都用这段，勿自创口径）

```python
# 保存为 coordination/eval/jp_metrics_snapshot.py 由 T-JP-METRICS 交付；临时复现用下面片段
import io, json, os, re
roots = [("A","out"), ("B", os.path.join("zones","zone_b","out"))]
def val(m,k):
    v = m.get(k); return v.get("value") if isinstance(v,dict) else v
pid = re.compile(r"^(\d+)_([A-Za-z][A-Za-z0-9\.\-]{2,})_(\d+)_(\d+)_")
VOLINJ = re.compile(u"(\\d{1,3})\\s*[巻卷]\\s*$")
YEARSPAN = re.compile(r"^(19|20)\d{2}\s*[-–]\s*(19|20)\d{2}$")
docs = []
for z, root in roots:
    if not os.path.isdir(root): continue
    for d in sorted(os.listdir(root)):
        fp = os.path.join(root, d, "metadata.json")
        if os.path.isfile(fp):
            docs.append((d, json.load(io.open(fp, encoding="utf-8"))))
bad = prov = 0
for d, m in docs:
    v, i = str(val(m,"volume") or ""), str(val(m,"issue") or "")
    pm = pid.match(d)
    if pm and v != pm.group(3) and v == pm.group(4):
        bad += 1
        p0 = os.path.join((os.path.join("out", d) if os.path.isdir(os.path.join("out", d))
                           else os.path.join("zones","zone_b","out",d)), "unified","page_0.json")
        t = io.open(p0, encoding="utf-8").read() if os.path.isfile(p0) else ""
        if ("%s巻" % pm.group(3)) in t or ("%s 巻" % pm.group(3)) in t or ("Vol. %s" % pm.group(3)) in t:
            prov += 1
print("把期当卷:", bad, " 其中原文可证:", prov)
```

---

## 1. 任务清单（按建议执行顺序）

### T-JP-METRICS ｜ P0 ｜ 1 人天 ｜ 无依赖（**先做**）

- **目标**：把上表做成可一键重跑的快照脚本，供后续每个任务做前后对比，并防止二次退化。
- **allowed_files**：`coordination/eval/jp_metrics_snapshot.py`、`coordination/eval/jp_metrics_*.json`、`test_jp_metrics.py`
- **交付**：`python coordination/eval/jp_metrics_snapshot.py [--json out.json]` → 打印并落盘上表 14 个指标；可选：把 6 个 bug 指标写成断言，挂进 `test_pipeline.py`（数值区间断言，防退化）
- **验收**：同一时刻连续跑两次，14 个数字完全一致；`--json` 产物可被 diff。

### T-JP-JSTAGE-CHK ｜ P0 ｜ 1 人天 ｜ 无依赖

- **背景**：`JSTAGE-FILL` 把期刊非空率从 62.3% → **93.0%**（+约 590 篇），但**只有非空率，没有正确率**。填充错了比留空更糟。
- **目标**：抽样验证已填 journal 的正确率，错的必须回退。
- **做法**：从「本次新填的 journal」里随机抽 **60 篇**（固定随机种子写进 handoff），逐篇对照 PDF 首页；判定"正确 / 错值 / 无法判定"。
- **allowed_files**：`metapy/doc_quality.py`、`tools/jstage_backfill.py`、`test_jstage_fallback.py`、`coordination/tasks/T-20261130-JP-JSTAGE-CHK/`
- **验收**：正确率 **≥90%**（≥54/60）；若不达标，回退错误项并把失败模式写进 handoff；同时给出"无法判定"比例。

### T-JP-VOL ｜ P0 ｜ 1.5–2 人天 ｜ 依赖 T-JP-METRICS

- **根因**：卷号没从 `N 巻` / `第N巻` 里取，而是取了括号或页脚里的**期号**；`journal` 里残留 `N 巻` 时尤其明显。
- **规模**：**126 篇**（可解析 1333 篇的 9.5%），其中 **71 篇首页原文可证**（`42巻`、`Vol. 126` 等），**52 篇** journal 仍带残留，**74 篇** journal 已被清洗所以只剩"值错"。
- **目标**：`volume` 取首页/刊头的 `N 巻`；`issue` 取 `N 号`；两者都找不到时留空并写审计，**不要用期号顶替卷号**。
- **allowed_files**：`metapy/issue.py`、`metapy/front.py`、`test_issue_header_year.py`、`golden/main/`
- **验收**：
  - `把期当卷` 比例 **9.5% → ≤0.4%**（同分母前后对比；按 1952 篇折算约 ≤8 篇，按 1915 篇约 ≤8 篇）；
  - 71 篇原文可证者全部取到正确卷号（抽样 20 篇人工核对，错 0）；
  - `卷` 非空率不得从 46.4% 下降（允许上升）；
  - golden **15/15**、单测全绿。
- **注意**：`第N巻`/`第N号` 只能在**刊头行**投票（已有守卫，别放宽）；日文期刊存在 `通巻 N 号`（连续号）与 `第 N 巻 N 号` 两套体系，`通巻` 不得写进 `volume`。

### T-JP-AUDIT ｜ P0 ｜ 0.5 人天 ｜ 依赖 T-JP-VOL

- **目标**：为 74 篇「journal 已净、值仍错」的文档补回可追溯性，避免以后再出现"证据被清洗、值还错"的静默状态。
- **做法**：`metadata_audit.json` 增加 `volume_source`（`header_kugou` / `doi` / `sibling` / `issue_fallback` / `none`）与 `volume_conflict`（原文卷号与写出值不一致时记原文值）。
- **allowed_files**：`metapy/issue.py`、`metapy/common.py`
- **验收**：126 篇目标文档 100% 有 `volume_source`；`issue_fallback` 归类数 = 0（即不再用期号顶替）。

### T-JP-PAGES ｜ P1 ｜ 0.5 人天 ｜ 依赖 T-JP-METRICS

- **现状**：**22 篇** `pages` 被抽成年份区间（如 `2015-2016`）。
- **目标**：`pages` 只接受 `start-end` 且两端为页码量级；命中 `(19|20)xx-(19|20)xx` 时拒绝并回退到其他来源。
- **allowed_files**：`metapy/issue.py`、`test_issue_header_year.py`
- **验收**：`pages 形如年份` 比例 **1.1% → 0**（同分母 ≤2 篇）；`页码` 非空率不降（当前 89.9%）。

### T-JP-AUTHORS ｜ P1 ｜ 先定性 1.5 人天 + 修 1–2 人天 ｜ 依赖 T-JP-METRICS

- **现状**：**399 篇（20.8%）** 作者为空但正文非空。
- **第 1 步（定性，必须先做）**：分层抽 **60 篇**（按刊名族 + 页数分层），逐篇判定四类：①原文确无作者区（封面/目次/要旨页）②OCR 未读到 ③规则漏抽 ④标注歧义。
- **第 2 步（修复）**：只针对③（规则漏抽）出补丁；补丁必须附实证文档号。
- **allowed_files**：`metapy/front.py`、`metapy/doc_quality.py`、`test_front_roles.py`、`golden/main/`
- **验收**：定性表出齐（60 篇四类计数）；若③占比 ≥30%，修复后该类抽样复查下降 ≥50%；`作者` 非空率不得下降。

### T-JP-CITE ｜ P1 ｜ 先定性 1.5 人天 + 修 2–3 人天 ｜ 依赖 T-JP-METRICS

- **现状**：**944 篇（47.4%，n=1990）** 引文句与脚注**同时**为空，而 qc 要求二者二存一。
  （16:32 实测：引文句非空 969/1990=48.7%，脚注非空 178/1990=8.9%）
- **第 1 步**：抽 **60 篇**（优先 `references` 非空者），判定：①原文用括号年份引用（应能抽 `citation_spans`）②纯编号脚注（应抽 `footnote_refs`）③原文无引证 ④规则漏抽。
- **第 2 步**：按占比最高的两类补规则。
- **allowed_files**：`metapy/cspan.py`、`metapy/refs.py`、`test_pipeline.py`、`golden/main/`
- **验收**：定性表出齐；修复后双空率 **47.4% → ≤35%**（同分母，约消掉 250 篇）；`引文句` 非空率上升且 `参考文献` 条目准确率不回退。
- **注意**：`coordination/eval/colleague-share-20261130/report.md` 已实测「本次 `ja_tokenize` 合并对引文 **0 变化**」，因此本任务**不能指望分词器修复带来收益**，必须自己补规则。

### T-JP-KW ｜ P2 ｜ 1 人天定性 + 1 人天修 ｜ 依赖 T-JP-METRICS

- **现状**：`keywords` 仅 **13.7%（273 / 1990）**，但 `keywords_auto` 非空 **1360 篇**。
- **范围收紧（重要）**：`T-20261130-JATOKENIZE-*` 三个任务已合并，只改 `keywords_auto`（自动抽取词），
  官方实测结论是「正常路径 92.8% 完全一致、4.4% 尾部换词、**收益在边缘情形（不再崩溃/不再整句伪关键词）而非准确率**」。
  → 本任务只管**原文关键词行**（`キーワード`/`Key words`/`KEYWORDS`）是否被抽出，**不得把 `keywords_auto` 的变化当作本任务的成绩**。
- **第 1 步**：抽 **60 篇**判定原文是否印有关键词行，四分类：①原文有且已抽 ②原文有但未抽 ③原文无 ④歧义。
- **第 2 步**：只针对②修 `_kw_parse`/`keywords_lines`；若③为主，则不改规则，把结论写进 `docs/features.md`。
- **allowed_files**：`metapy/issue.py`、`docs/features.md`
- **验收**：定性表出齐；若改规则，`keywords` 非空率上升，且**必须复跑 30 篇端到端样本**
  （`coordination/eval/colleague-share-20261130/report.md` 同口径）声明 `keywords_auto` 差异，不能悄悄改变自动词。
- **注意**：`keywords` 与 `keywords_auto` 是两个字段，qc 只看前者；不要把自动词写进主项（既有契约 `test_meta_language.py`）。

### 已由他人完成、**勿重复** 的两项

| 项 | 证据 | 说明 |
|---|---|---|
| `ner_lite.py` CLI 的 `NameError: ROOT` | `ea52e30` + `T-20261130-NER-CLI`（done） | 已改为 `HERE`；本工单不再包含 |
| `ja_tokenize` 零宽 token 导致整进程降级 | `6d1a72e` + 3 个 JATOKENIZE 任务（done） | 已改熔断；仅影响 `keywords_auto` 的边缘情形 |

---

## 2. 执行顺序与依赖

```
T-JP-METRICS ─┬─ T-JP-PAGES
              ├─ T-JP-VOL ── T-JP-AUDIT
              ├─ T-JP-AUTHORS（先定性）
              ├─ T-JP-CITE（先定性）
              └─ T-JP-KW（先定性）
T-JP-JSTAGE-CHK（独立，可并行）
```

建议窗口：**METRICS → JSTAGE-CHK → VOL → AUDIT → PAGES → AUTHORS → CITE → KW**。

## 3. 禁止事项（供执行方遵守）

1. `out/` 独占：跑批量重跑/回填前先确认没有别的进程在写；实验用 `--out out_agent/<tool>/<doc>`。
2. 不改 `metapy/m3.py`、`unify.py`（冻结）；不改 `channels.local.json`；不提交 `channels.local.json`、`out/`、`__pycache__`。
3. **不许用"字段非空率"当验收**：填充类任务（JSTAGE/DOI）一律用「抽 60 篇正确率 ≥90%」。
4. 不要把上游非日文功能引入：`layoutx/`、`webfill` 检索层（naver/bing/KCI）、`langid.py`、`journal_toc_fill.py` 已判定**不接**（理由：J-STAGE/CiNii 在上游代码中命中 0 次；`langid` 无 `ja`；`layoutx` 语料 953+826 篇全韩文）。
5. 每个任务单独 commit，message 带 `Task: <id>` / `Tool: workbuddy` / `Tests:`；交付 `coordination/tasks/<id>/handoff.md`。

## 4. 我（Integrator）并行做、请勿重复

| 我负责 | 说明 |
|---|---|
| 3 份 review（`TITLE-CONTACT`/`RERUN-META`/`NERP2-TESTS`） | 补审查凭据，`merge_check` 才能过 |
| `merge_check` 多任务判定改造 | 改为「分支内全部任务白名单并集」 |
| DOI-CSL 回填（`metapy/webfill_jp.py`） | 首页 DOI → CSL，只填空；上限 105 篇，需 **105 次请求 / 0 token** |
| 评估抽样与逐类 P/R/F1 | 522 篇 + datasets 专项，约 13.6 人天 |
| `golden.py run` 首次实跑 | 需独占 `out/`，会与执行方协调 |

## 5. 验收总表（合并前必须全绿）

| 门 | 条件 |
|---|---|
| G1 | `golden 15/15`、单测全绿、`python -m compileall -q .` 通过 |
| G2 | `把期当卷` 比例 **9.5% → ≤0.4%**（同分母），其中 71 篇原文可证者错 0 |
| G3 | `pages 年份` 比例 **1.1% → 0**（同分母 ≤2 篇） |
| G4 | `JSTAGE 抽检正确率 ≥90%`（或完成回退） |
| G5 | 每任务 `handoff.md` 含：改了什么、验证命令与输出、遗留、下一步 |
| G6 | `T-JP-METRICS` 前后快照可 diff，6 个 bug 指标无反向漂移 |

---

## 6. 17:20 补入的两条任务（不在原 8 条顺序内，按下面位置插入）

| 任务 | 位置 | 优先级 | 验收要点 | 与已有任务的关系 |
|---|---|---|---|---|
| `T-20261130-NER-COVERAGE` | **最先做**（只读+补跑，可排在 METRICS 之后） | P1 | 解释 **614/1990（30.9%）** 无 `ner_lite.json` 的原因并分类；有 key 补跑（基线覆盖 **1376/1990=69.1%**），无 key 则三类标"未检测"；不改抽取规则 | 不与任何 JP 任务同文件；**会占 LLM 名额（2 路），必须串行** |
| `T-20261130-QC-ABSENT` | **排在 `T-20261130-JP-AUDIT` 之后** | P1 | 非 article 类（`multi_abstract 68`/`toc 18`/`cover 11`/`announcement 8`/`magazine 6`，约 **112 篇**）的卷/期缺失改判 `absent_in_source` 且必须带结构反证；article 类缺失率不变（基线 1391/1990=**69.9%**）；只有 MISSING 进准确率分母 | `qc.py` 属 Integrator 文件，交付后由 Integrator review；**早于 JP-AUDIT 会打乱"缺失率"口径** |

**范围变更（17:20）**：`T-20261130-JP-AUTHORS` 的 `allowed_files` 增加 `metapy/common.py`
（`ROLE_WORDS` 目前只有韩文正则，日文 `正会員/学生会員/工修/工博` 未剥），并追加验收：
**机构串残留日文会员/学位标记 67 篇/3.4% → 0**，日英双写同一机构按折叠去重。

> 冻结纪律：17:30–20:30 期间 `coordination/tasks/` **不再变更**，执行方按本工单 + 任务记录交付。
