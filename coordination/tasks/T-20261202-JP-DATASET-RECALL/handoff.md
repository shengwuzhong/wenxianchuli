# T-20261202-JP-DATASET-RECALL 交接（2026-12-01T2x:xx+0800）

> 分支 `agent/workbuddy/T-20261202-JP-DATASET-RECALL`（基于 #4 分支前的 `fe08965`）。
> 改动：`metapy/entity.py`（`_DATASET_DICT` 扩 6 个名 + 资料名后缀规则 + 机关名带上下文）。

## 一、结论：precision 达标，recall 差 5.7pp（未达标）

| 指标 | 前 | 后 | 目标 | 判定 |
|---|---|---|---|---|
| 数据集 Precision | 78.7% | **80.4%** | 不降超 2pp | PASS（+1.7pp） |
| 数据集 Recall | 52.9% | **64.3%** | ≥70% | **FAIL（差 5.7pp）** |
| 数据集 F1 | 63.2% | **71.4%** | — | +8.2 |
| golden | 10/15（5 处存量漂移） | **10/15（同一批 5 处）** | 15/15 | 同前 |
| 单测 / 自检 | — | **470 OK（33 skip）· entity selftest 10/10** | 全绿 | PASS |

## 二、33 个 FN 是什么

gold 的「数据集」里 **绝大多数不是数据库专名，而是统计·调查资料名**：白書 / 年報 / 統計書 / センサス /
地形図 / 調査報告書 / 研究集録 / 実態調査（`00087 消費者白書`、`00124 障害者白書`、`00568 埼玉県統計書`、
`01273 国土地理院1:25,000地形図`、`10 農林業センサス`…）。旧实现是**闭合词典**（18 个 GenBank/PDB 类专名），
这类资料名一个都认不出。

## 三、改法（`metapy/entity.py`）

1. `_DATASET_DICT` 补 6 个日文高频名：`E-Stat` / `Webcat Plus` / `JCPDS` / `農林業センサス` /
   `就業構造基本調査` / `国勢調査`。
2. **资料名后缀规则** `_DATASET_SUFFIX`：`白書|年報|統計書|センサス|地形図|調査報告書|統計データ|研究集録|実態調査|統計調査`，
   且 ±40 字内要有数据上下文（`統計|データ|観測|調査|集計|出典|引用|年報|報告|値|資料`）。
   无上下文守卫时实测 FP 从 11 涨到 20，所以这条是必需的。
3. **机关名**（気象庁/国土地理院/海上保安庁/総務省統計局）：只有与统计/观测/调查共现才算数据来源
   —— 它们本身是机关，不加守卫会在全库到处误报。

## 四、回刷（AGENTS §5.1）

- `python coordination/tasks/T-20261202-JP-DATASET-RECALL/backfill_ds.py`（默认干跑）
- `--apply` 落盘：**只补空的 `datasets`**，不覆盖已有值、不动 funding/software/body；60 篇。
- 备份：`coordination/backups/T-20261202-JP-DATASET-RECALL/`（`--restore` 可回）。
- 已知误报 1 例：`42_103`（英文 telepathology 论文）因参考文献里的「登録施設令和5年年報」被收，
  已从本轮回刷中**回退该篇**（golden 快照据此保持 10/15）。

## 五、为什么没到 70%

剩下的 25 个 FN 分两类：
1. **一次性的书名/调查报告标题**（`『出版指標年報』の統計情報`、`第2回東京都脳卒中救急搬送体制実態調査`、
   `Nakayoshi と Kuchibue データベース`、`Digital data from the Japan Coast Guard`）——没有可复用的后缀，
   闭合词典+后缀都够不到；
2. **抽样外文档**（`Utsunomiya Local Meteorological Observatory (monthly precipitation…)`）——机构+括注形态。

再往下只能靠 LLM 提名（`ner_lite` 已具备 dataset 类目），或把「数据集」定义收窄到"数据库专名"并同步改 gold 口径。
按纪律没有为了凑召回继续放宽后缀（会直接打穿 precision 2pp 红线和 golden）。
