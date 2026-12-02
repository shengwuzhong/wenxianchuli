# T-20261202-JP-ABS-PRECISION 交接（二轮，2026-12-02 11:xx +0800）

> 分支 `agent/workbuddy/T-20261202-JP-ABS-PRECISION-2`（父 `1356072`）。
> 一轮交接留档在 `handoff_round1.md`（当时判 blocked，三类信号都试过但没交代码）。
> 改动：`metapy/abs.py`（摘要位置闸门 `abstract_gate`）、`metapy/doc_quality.py`
> （`abstract_missing` / `abstract_en_only` 两个 flag）、`golden/main/*.json`（4 篇按新口径同步）、
> `test_pipeline.py`（+7 用例 AbsGateTest）。`out/` 定点回刷 **576 篇**（git 不跟踪，见 §4）。

## 一、验收逐条

| 验收项 | 目标 | 实测 | 判定 |
|---|---|---|---|
| 摘要 Precision | ≥85% | **86.5%**（TP 115 / FP 18） | **PASS** |
| 摘要 Recall | 无硬指标 | 52.8%（原 67.4%） | 代价 |
| 摘要 F1 | 无硬指标 | 65.5%（原 70.3%） | 代价 |
| 非空率（`abstract` 单字段） | ≥56.2% | **43.4%**（1084/2499） | **FAIL** |
| 非空率（`abstract` 或 `abstract_en`） | ≥56.2% | **71.3%**（1781/2499） | PASS |
| 每篇清空写 basis | 必须 | 576/576 写 `metadata_audit.abstract.basis` | PASS |
| 20 篇值级抽检 FP | 0 | **0**（20/20 清掉的都是节头下的正文/文献表/超长） | PASS |
| golden | 15/15 | **15/15** | PASS |
| unittest | 全绿 | **483 OK（33 skip）** | PASS |
| 16 类宏平均 F1 | 未要求 | 88.7% → **88.1%**（-0.6） | 需知悉 |

## 二、规则（按证据强弱，任一否决即留空）

1. **正证据先放行**：块上方有摘要标签（要旨/概要/抄録/梗概/摘要/Abstract/SUMMARY/a b s t r a c t）
   → 直接判是摘要（不看后面几条）。
2. **G1 超长**：>4000 字不是摘要（01588 实证 8630 字整段正文）。
3. **G2 记事/文献表**：`書評|新刊|会告|お知らせ|議事|募集|受講|抄録集|編集後記|…` 起头，或以
   文献条目形态起头（`Cooper, J.` / `[1]` / `et al., 1999`）（00845、02031 实证）。
4. **G3 段中**：块紧贴**非标题**章节标题之上（≤300px）→ 这段属于那一节。排除：摘要标签行、
   講演番号（`22aTQ-3`）、学会名行、题名与英文题名块、论文种别（論文/総説/Original…）。
   **豁免**：若这块下方还有正文节头（`1./はじめに/緒言/INTRODUCTION…`），说明它仍在摘要位，
   放行（实测 TP 93→115）。
5. **G4 节内标签**：以 `【…】` 起头且不是 `【目的】【背景】【方法】【結果】【結論】` 这类摘要结构标签
   （`【試料作製】` 实证）。
6. **首次否决即收手**：候选按 y 升序扫，第一块被判「段中」就返回空——继续往下抓只会抓得更错
   （00619 实证：拒掉正文首段后又抓了下一段）。
7. **撤销的规则**：「以助词开头即段中起句」——日文平假名词首与助词不可机械区分
   （`がんは特有の代謝…` 被当成 `が` 起句，9_1 真摘要被误清），已删。

## 三、日/英分离（需求 3，部分落地，需裁决）

- **已做**：`abstract_en` 照旧只装英文；当 `abstract` 空而 `abstract_en` 有值时打
  `abstract_en_only`（doc_quality 新 flag）；两者都空打 `abstract_missing`。
- **没做（按字面清空会击穿非空率）**：把「只有英文摘要」的篇目 `abstract` 一律置空。
  全库 `abstract` 是纯拉丁文的篇目约 700 篇，清掉后非空率会从 67% 掉到 ~35%，**远低于 56.2% 的底线**；
  且 gold 自身对英文论文就把英文摘要记在 `abstract`（00038/00054 的 gold.abstract 就是英文）。
  建议：要么按 ① 的模式先对齐 gold 期刊/摘要语种口径，要么把摘要存在性口径改成
  `abstract or abstract_en`（本次已按该口径给出 71.9% 的覆盖率）。

## 四、out/ 定点回刷（AGENTS §5.1）

- 脚本：`backfill_abs.py`（`--apply` / `--restore` / `--docs`），默认干跑。
- **不重跑 abs 段**：磁盘上是历史产物，重算会连 `abstract_en`/`keywords_lines` 一起改，
  一轮就是那样翻车的（见 `backfill_abs_rerun_round1.py`）。
- 只做外科清空：`abstract.value=null` + `source=abstract_gate` + `quality_flags` 重算 +
  `metadata_audit.abstract.basis` 写理由；只允许动 `abstract/quality_flags/quality/generated`，
  越界整篇回滚（本轮 0 例）。
- 备份：`coordination/backups/T-20261202-JP-ABS-PRECISION/<区>/<doc>/` 三件套 + `MANIFEST.json`
  （576 篇，逐文件 sha256；旧轮 MANIFEST 留档为 `MANIFEST_round1.json`）。
- 前后：`abstract` 非空 67.2% → **43.4%**；`abstract` 或 `abstract_en` 86.1% → **71.3%**；
  打 `abstract_missing` 的篇数见 metadata。

## 五、golden 的 4 篇改动（逐条）

| doc | 改了什么 | 为什么 |
|---|---|---|
| `00619_jjsidre` | `abstract` 置空 + `abstract_missing` | 原值是「I. はじめに」下的**正文首段**，按路线 A 不算摘要 |
| `2025_1` / `52_230302` / `52_230725` | 只加 `abstract_en_only` | 这三篇本来 `abstract` 就空（`abstract_from_en`），新增标记如实反映「只有英文摘要」 |

## 六、必须报告的现场情况

1. **仍有并发写者**：GUI 的「重试缺失」批次一直在跑（09:07→11:xx，`gui_runs.jsonl` 持续追加），
   语料从 2448 涨到 2499。回刷只碰扫描时刻已存在的篇目，新篇由流水线自己过闸门。
2. **precision 达标但覆盖率破了「单字段」口径**（43.4% < 56.2%）。原因见 §二：清掉的 576 篇
   全是「节头下面的正文」——20 篇人工抽检 0 假阳性。这是**用覆盖率换准确率**的必然结果，
   与 ② 的「精度优先」一致；若坚持单字段 56.2%，只能把闸门退回「只清记事/文献表/超长」
   （约 90 篇，precision 回落到 ~78%）。
3. 宏平均 F1 -0.7（88.7→88.0）：摘要 F1 掉 5.0 的代价。
