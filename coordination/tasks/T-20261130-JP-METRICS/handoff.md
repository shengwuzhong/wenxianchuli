# T-20261130-JP-METRICS 交付说明

- owner: workbuddy ｜ 分支 `agent/workbuddy/T-20261130-JP-FIX`（base `06ababc`，自 main 切出）
- 交付物：
  - `coordination/eval/jp_metrics_snapshot.py` — 指标快照（16 类非空率 + 12 项 bug 指标）
  - `coordination/eval/jp_metrics_before-metrics.json` — 本次基线（可 git diff）
  - `test_jp_metrics.py` — 26 例（含真实语料防退化区间断言）
  - `coordination/audit/audit.py` — 审计台账（工单 §3 要求开工即建，见下方「越界声明」）

## 一、改了什么

口径全部照 `PLAN-20261130-JP-FIX.md` §0/§0.1，未自创新定义。分母现算，不写死：

```
python coordination/eval/jp_metrics_snapshot.py --label before-<任务短名> \
       --json coordination/eval/jp_metrics_before-<任务短名>.json
```

产物除 `--label` 外不含时间戳与机器路径，因此**同语料两次运行的 JSON 字节相同**（实测 sha256 均为
`05a58cd5…`），可直接 `git diff` 判定某任务是否真的改变了指标。

判定细节（写进代码注释与单测，防以后被"顺手放宽"）：

| 项 | 口径 |
|---|---|
| 文档目录解析 | `^(\d+)_([A-Za-z][A-Za-z0-9.\-]{2,})_(\d+)_(\d+)_`，第三段=卷、第四段=期 |
| 把期当卷 | `volume == 目录名期号` **且** `volume != 目录名卷号`；空卷不计入（归「缺卷」） |
| 通巻刊 | 目录名 `_6_6_` 且值=6 时不计「把期当卷」（`test_tongkan_issue_equals_volume_not_counted` 钉住） |
| journal 残留 | 记两个口径：`journal_residue`＝刊名任意位置出现 `N巻/卷`；`journal_residue_tail`＝只认行尾 |
| 原文可证 | 严格三条字面：`N巻` / `N 巻` / `Vol. N`（**不加** `Vol.N` 变体，加了基线从 73 变 74） |
| pages 年份 | `^(19\|20)\d{2}\s*[-–]\s*(19|20)\d{2}$`，比较前去掉空格 |
| 作者空 | `authors` 为空 **且** `body.strip()` 非空 |
| 引文/脚注双空 | `citation_spans` 与 `footnote_refs` 同时为空 |
| keywords 空但 auto 有 | `keywords` 空且 `keywords_auto` 非空（qc 只看前者，二者不可混算） |

## 二、验证命令与输出

### 1. 连跑两次完全一致（验收第 1 条）

```
python coordination/eval/jp_metrics_snapshot.py --label before-metrics --json /tmp/m1.json
python coordination/eval/jp_metrics_snapshot.py --label before-metrics --json /tmp/m2.json
diff /tmp/m1.json /tmp/m2.json
```
→ `diff` 无输出；`sha256` 两次均为 `05a58cd5b08e146fdc54bc9b58f655cbde9f86fcb670f87833a75f644433dcd4`

### 2. 与工单基线对齐（n=1990，16:5x 实测）

| 工单 §0 值 | 本次实测 | 结论 |
|---|---|---|
| 期刊非空 1856（93.3%） | 1856 / 1990 = 93.27% | ✅ |
| 卷非空 913（45.9%） | 913 / 1990 = 45.88% | ✅ |
| 期非空 754（37.9%） | 754 / 1990 = 37.89% | ✅ |
| 缺卷或缺期 1391（69.9%） | 1391 = 69.90% | ✅ |
| 把期当卷 132/1392（9.5%） | 132 / 1392 = 9.48% | ✅ |
| pages 年份 24（1.2%） | 24 = 1.21% | ✅ |
| 作者空 415（20.9%） | 415 = 20.85% | ✅ |
| 引文+脚注双空 944（47.4%） | 944 = 47.44% | ✅ |
| keywords 空但 auto 有 1360（68.3%） | 1360 = 68.34% | ✅ |
| 机构空 680（34.2%） | 680 = 34.18% | ✅ |
| 数据集 37（1.9%） | 37 = 1.86% | ✅ |
| 原文可证 73 | **73** | ✅ |
| journal 残留 65 | **67**（任意位置口径）/ 52（行尾口径） | ⚠️ 差 2 篇，见下 |

**唯一偏差**：journal 残留工单写 65，本次任意位置口径 67、行尾口径 52，两种写法都拿不到 65。
差 2 篇在 132 的分母上（1.5pp），且此项是**诊断子项**、不参与任何验收阈值（VOL 的验收是
`把期当卷` 比例与「73 篇原文可证抽样 20 错 0」）。两个口径都写进 JSON，后续 diff 用同一口径即可。

### 3. 闸门

```
python -m unittest discover          → Ran 350 tests, OK (skipped=33)
python -m unittest test_jp_metrics   → Ran 26 tests, OK
python golden.py run --ws main       → ✓15 ≠0 ✗0
python -m compileall -q .            → OK
```

`test_jp_metrics.py` 里的 `CorpusRegressionTest` 在真实语料上跑**上限**断言（不是验收口径）：
`volume_is_issue ≤ 15%`、`pages_year_span ≤ 5%`、`cite_foot_both_empty ≤ 65%`、标题/期刊/页码 > 50%。
阈值比基线宽一倍以上，只拦"规则改坏了"这个量级；锁死具体数字会在分母增长时天天红。

### 4. 审计台账可用

```
python coordination/audit/audit.py query --task T-20261130-JP-METRICS
python coordination/audit/audit.py report
```

## 三、遗留与风险

1. **越界声明（需 Integrator 认可）**：`coordination/audit/audit.py` 不在 METRICS 的
   `allowed_files`（只列 `coordination/eval/*`、`test_jp_metrics.py`），但工单 §3.1 要求"开工即建"。
   已随本任务一并提交；若判越界，可单独拆出或由 Integrator 追加白名单。
   （注：16:41 被 revert 的 `4de29a1` 同样是 metrics + audit 一起提交，判断与此一致。）
2. **未挂 `test_pipeline.py`**：工单把"6 个 bug 指标区间断言"写成**可选**且属 `test_pipeline.py`（DeepSeek owner、
   不在 allowed_files）。改为放在 `test_jp_metrics.py` 的 `CorpusRegressionTest`，效果相同且不越界。
3. **分母仍在增长**：本任务开工时 1990 篇，与工单一致。后续任务务必自己先跑 before 快照，
   不要引用本文的绝对数当指标。

## 四、下一步

- 后续每个 JP 任务开工/收尾各跑一次 `jp_metrics_snapshot.py`，用同分母比例对比。
- `T-20261130-JP-JSTAGE-CHK` 可立刻开工（无依赖）；`T-20261130-JP-VOL` 依赖本任务，已解锁。
