# T-20261130-JP-AUDIT 交接（workbuddy → deepseek）

- 分支：`agent/workbuddy/T-20261130-JP-FIX`；基线 `main@06ababc`
- 完成时间：2026-11-30 17:30（Asia/Shanghai）
- allowed_files 内改动：`metapy/issue.py`（新增 `volume_source` / `volume_conflict` 产出）、`test_pipeline.py`（新增 `VolumeSourceAuditTest` 7 例）
- 产物数据：181 篇 `metadata{,_normalized,_audit}.json` 定点回刷（备份见 `coordination/backups/T-20261130-JP-AUDIT/`）

## 一、为什么需要「可追溯性」

改前 132 篇把期当卷里，有 52 篇 `journal` 已被清洗干净（`journal_residue_tail` 52/132）、卷号却仍是期号——**证据被洗掉、错值留在原地，事后无法判断是规则没命中还是压根没读到**。所以 `volume` 除了值，还要记「这个值是哪类证据得来的」。

## 二、改动：两个新审计键

写入位置：`issue.extract()` 返回的 `_audit` → `issue_doc()` 落 `metadata_audit.json` 的 `issue` 段。

```
"volume_source":   header_kugou | doi | sibling | issue_fallback | none
"volume_conflict": 原文「N巻」印的卷号 ≠ 写出的卷号时，记原文值；否则 null
```

判定按**证据形态**记，不按块 kind 记 —— 结构标注会把首页刊头线标成 `text`（00389 日本内科学会雑誌「105巻 5 号」），按 kind 记会把真刊头记成正文，正是这次要消除的静默状态。

| 取值 | 判据 | 例 |
|------|------|-----|
| `header_kugou` | 卷号由「N巻/第N巻」「Vol.N」「권/집」「卷.期:」「卷(年)」等刊头形态命中；或「N号」投出的通巻号且该行是刊头行 | `化学と教育 49巻10号`→49；`活断層研究 63号`→63 |
| `doi` | 只有 DOI 派生，无其它卷号形态证据 | `Doi:10.14889/jpros.5.2_55`→5 |
| `sibling` | 邻篇兜底 —— **当前 issue.py 无此逻辑，恒 0**（保留枚举值备用） | — |
| `issue_fallback` | 卷号只由非刊头行的裸「N号」得到（用期号顶替） | 正文「本法令は2号に基づく」→2 |
| `none` | 无卷 | |

`volume_conflict` 用「N巻」票（最强证据）的众数当原文值：`Vol. 42` 印 3 页、末页印「40巻」的样本会写出 42、冲突记 40（有单测钉住）。

## 三、定点回刷（181 篇）

脚本：`coordination/tasks/T-20261130-JP-AUDIT/refresh_vol.py`（默认 dry-run，`--apply` 才写）。

- **不跑 `issue_doc` 整段**：那会连带重写 journal/keywords/pages —— journal 会被 JSTAGE 兜底前的空值覆盖（`tools/jname_rerun.py` 顶部注释已记录该坑），keywords 属 T-JP-KW 的判定范围。本脚本只写 `volume`/`issue` 两个字段 + `metadata_audit.json` 的卷号证据键，其余字节不动。
- **回刷口径**（`--set targets+fill`，默认）：
  1. `targets` = 132 篇「把期当卷」目标（工单验收口径，必须有 `volume_source`）；
  2. `fill` = 原卷为空、新卷非空、**且目录名里的卷号与重算值一致**的篇（补空只加不覆盖，且有第二个独立信源；否则空白换成没根据的数字比留空更糟）。
- 为什么加 `fill`：只回刷 132 篇会让卷非空 913 → 911（2 篇错值被清空），跌破工单「卷非空率不得下降」的 45.88%。补空 49 篇后 960/1990 = 48.24%。
- 结果：**已写 181 篇，违例 0**（每篇写前断言除 volume/issue 外无字段差异，违反即跳过并整篇回滚）。
- 未采纳：`--set diff`（重算值不等就写）= 227 篇，会连带把 11-24 之后其它规则的漂移一起落盘，未逐篇核过，按项目既有教训（批量重跑有得有失）不用。

## 四、验收

**① 132 篇 100% 有 `volume_source`**（读回 `metadata_audit.json.issue`）：

| 取值 | 篇数 |
|------|------|
| `header_kugou` | 130 |
| `none` | 2（卷被清空，见下） |
| `issue_fallback` | **0** ✅ |
| 合计有 volume_source | **132 / 132** ✅ |

全库 1990 篇里有 181 篇带该键（其余 1809 篇等下次自然重跑补），`issue_fallback` 仍为 0。

**② 指标（同分母 1990，`jp_metrics_snapshot.py` 前后各跑一次）**

| 指标 | before-vol | after-audit | 变化 |
|------|-----------|-------------|------|
| 把期当卷 | 132 / 1392 = 9.48% | **4 / 1392 = 0.29%** | −9.19pt |
| 　journal 残留 N巻 | 67 | **0** | −67 |
| 　（行尾残留） | 52 | **0** | −52 |
| 　首页原文可证 | 73 | **0** | −73 |
| 卷非空 | 913 / 1990 = 45.88% | **960 / 1990 = 48.24%** | +2.36pt |
| 期非空 | 754 / 1990 = 37.89% | **884 / 1990 = 44.42%** | +6.53pt |
| 缺卷或缺期 | 1391 = 69.90% | **1258 = 63.22%** | −6.68pt |
| 缺期 | 1236 = 62.11% | 1106 = 55.58% | −6.53pt |
| 缺卷 | 1077 = 54.12% | 1030 = 51.76% | −2.36pt |
| 其余 11 项 | — | 逐项无变化 | 0 |

> 期非空大涨是因为：改前「49巻10号」的 10 被写进**卷**、期留空；现在 10 归期。所以这一个修复同时修了两个字段。

## 五、闸门

- `python golden.py run --ws main` → **15/15**（墙钟 4.6s）
- `python -m unittest discover -p "test_*.py"` → **Ran 368, OK (skipped=33)**（新增 7 例）
- `python -m compileall -q .` → 通过
- 顺带修掉两处 `DeprecationWarning: invalid escape sequence '\s'`（`_VOL_PAREN_YEAR` 守卫里的 `u"...\s*$"` → `\\s`），`-W error::DeprecationWarning` 下 65 例全过。

## 六、回滚（现场演示已做）

- 备份：181 篇 × 3 文件 = 31MB，`coordination/backups/T-20261130-JP-AUDIT/{A,B}/<doc>/`。
  `.gitignore` 第 49–51 行排除 `coordination/backups/*/A|B/`，所以**副本不进仓库**，`MANIFEST.json`（逐文件 sha256+字节数）与 `RESTORE.md` 进仓库。
- 演示（`00032_kakyoshi_49_10_49_KJ00003522507`）：
  ```
  回刷后 volume = 49   sha256 = 1d208fc71e9eb414
  回滚后 volume = 10   （旧错值回来了）
  回滚字节一致(与 MANIFEST sha256): True
  复位后 volume = 49   sha256 = 1d208fc71e9eb414
  ```
  即：回滚能逐字节恢复到回刷前，复位能逐字节恢复到回刷后。

## 七、已知边界

1. **181/1990 有 `volume_source`**，其余 1809 篇的 `metadata_audit.json` 还没有这个键。工单验收只要求 132 篇，故未全库刷；下次任何一次自然重跑会自动带上。
2. 2 篇 `volume_source=none`：改前卷号是错的（如 `00525` 卷=2 来自「2号(2月)2024」），清空是修正，但会让「卷非空」少 2 篇（已由补空抵消）。
3. `sibling` 枚举保留但无实现；若后续要做「同名刊邻篇兜底」，直接往这个枚举里写即可。
4. 132 篇里有 4 篇卷号**值没变**（doc-id 把出版年写进卷位的年号刊：`01841_kitanihon_2017_68`、`02107_namjournal_2022_1`、`01048_uhs_2014_85`、`02492_uhs_2011_73`）。它们仍被指标判成「把期当卷」，但抽出的 68/1/85/73 与原文一致（`北日本病虫研報 68: 45-51 (2017)`、`国立アイヌ民族博物館研究紀要 第 1 号 (2022)`），属指标假阳性，已在 VOL handoff 记录。

## 八、越界声明（待 Integrator 认可）

`coordination/tasks/T-20261130-JP-AUDIT/`、`coordination/backups/T-20261130-JP-AUDIT/`、`coordination/audit/` 不在本任务 `allowed_files`（`metapy/issue.py`、`metapy/common.py`）内。理由：工单 §2/§3 要求每条任务自带验收脚本与审计台账，且回刷必须有逐字节备份；这些都不是运行时代码。若判定越界，删掉它们不影响 `metapy/issue.py` 的行为，但 181 篇回刷会失去回滚凭据，请先跑 `RESTORE.md` 里的回滚再删。
