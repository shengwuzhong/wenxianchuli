# T-20261202-JP-ENT-FP 交接（第二轮：缩范围后可判定误报已收敛，达标）

> 结论：**四类可判定误报已按守卫收敛，三项 precision 全部达标且召回未降**。
> 基金 P 77.6→**85.7**（R 89.2→89.2）、软件 79.8→**85.9**（R 88.8→88.8）、
> 数据集 82.8→**89.8**（R 75.7→75.7）。golden 15/15、unittest 511 OK(33 skip)、compileall 0。
> 回刷 295 篇（§5.1 备份 `coordination/backups/T-20261202-JP-ENT-FP/r2/`，109 篇字段有变化）。

## 0. 数字（同一 gold、同一脚本 `coordination/eval/eval_16class.py`）

| 类 | gold正例 | pred | TP | FP | FN | P | R | 变化 |
|---|---|---|---|---|---|---|---|---|
| 基金 | 74 | 77 | 66 | 11 | 8 | **85.7%** | **89.2%** | P +8.1pp / R ±0 |
| 软件 | 89 | 92 | 79 | 13 | 10 | **85.9%** | **88.8%** | P +6.1pp / R ±0 |
| 数据集 | 70 | 59 | 53 | 6 | 17 | **89.8%** | **75.7%** | P +7.0pp / R ±0 |
| 宏平均 | — | — | — | — | — | 95.0%（+1.4） | 85.5%（±0） | F1 89.6%（+0.7） |

验收：三项 P≥85 ✔；三项 R 降幅 ≤2pp（均为 0）✔；20 篇抽检 0 误删 ✔。

## 1. 只做四类，做法与证据

守卫统一落在**合并之后**（`metapy/entity.py::_prune_false_positives`），规则记录与 LLM 记录同一把尺；
`metadata_audit.entity.dropped_reasons` 记每次丢弃的理由计数。

| 桶 | 守卫 | 判据 | 实证 |
|---|---|---|---|
| ① 裸年份/括号残片 | `_form_drop` + 抽号阶段 | 名字本身只是年份；`(Fig.2)`/`(CAD)` 这类在抽号阶段就被挡（图表引用前缀 + 纯年份排除） | 01511 的 `(2004)/(2010)/(2012)/(2013)`、00106/01304 的年份 |
| ② 只在参考文献条目里 | 命中 (page,uid) ∈ `metadata.references[]` | **软件/数据集生效**；基金不做（见 §2） | 00660 `(Tables)`、00864 `標本資料データベース` |
| ③ 名称碰撞 | `_collision_drop` | `Gaussian`+noise/distribution…；`Ena/VASP`；量表展开 `…Scale (SPSS)`；`ABI PRISM 7900` 仪器；单字母 `R` 需软件语境且排除 `R = 0`/`Ra`/`Stotler, R.`；邮箱/URL 内命中；短缩写小写化（`ena`/`excel`/`spss`）；`ImageNet … Challenge` 赛事名 | 00473/01568 `Gaussian noise`、00179 `Ena/VASP`、02240 `Stroke Scale (SPSS)`、00011 `R = 0`、01770 `Stotler, R.`、00847 `supERC…→erc`（机构名 ASCII 词边界 `_standalone`）、01171 `admin@spss.or.jp`、01259 梵文 `ena` |
| ④ 非致谢语境 | `_funding_ctx_drop` | 讲演番号（`21aYK-9`，仅短名）、会议程序块（`会場`+程序标记共现）、叙述性提及（`を振り返/と呼ばれ/の後半/に着手`）、工具名带链接（`(MANDARA) http://…`）、括号缩写按句内资助词判 | 00481 `CREST`（讲演头）、00578 `科研費制度を知る`（日程）、00138 `特定領域「分子プログラミング」`（著者は…の後半）、01061 `情報大航海`（を振り返り）、00506 `(MANDARA)`、01076 `(CAD)`、01907 `(RPDR)` |

关键归纳：**同一串在不同语境是不同东西**，所以判据一律取「紧邻 2 字 + 所在句 + 所在块」，不做词表级删除。
`(NRCT)`/`(Cfa)`/`(SI-CAT)` 与 `(CAD)`/`(RPDR)` 形态相同，只能靠句内有无 `助成/研究費/grant/supported` 分开
（前者的句子有 supported，后者没有）——这是本轮唯一必须靠语境的判定。

## 2. 被否掉的三种做法（都实测过，别再走）

| 做法 | 结果 | 原因 |
|---|---|---|
| 「句内必须有资助词」一刀切 | 基金 P 81.2 / **R 75.7** | 日语致谢常把编号单独成行，句子里没有 `助成` 字样；LLM 记录的 slice 还常指向同名偶现处 |
| 基金也做「只在文献条目里」 | 基金 P 83.1 / **R 86.5**（-4 TP） | 01827/00930/01433/02046 的唯一证据就是文献条目，删了直接 FN |
| 「括号里的 ASCII 词一律删」 | 基金 P 90.0 / **R 85.1**（-2 TP） | `(NRCT)`/`(Cfa)`/`(SI-CAT)` 是真资助方的常见写法 |

## 3. 抽检（20 篇，`spotcheck20.json`）

20 篇的**删除项**全部正确（0 误删）：`Gaussian`（白噪声）/ `R`（相关系数 R=0.999、表面粗さ Ra）/
`Excel`（投稿要領）/ `SPSS`（Stroke Scale）/ `特定領域「分子プログラミング」`（叙述）/
`標準レジストリ`（泛称）/ `(MANDARA)`（工具名带链接）。

唯一**新增**项：00930 多出 `Grant - in - Aid for Scientific Research`（文献条目里的项目名）。
这是「基金不做文献条目守卫」的副作用，属噪声但不影响判定（该篇已有 3 个课题号），记入 §4。

## 4. 遗留

1. **语义类误报（本卡范围外）**：`00461 QAKE`、`00481 WIEN2k`、`00492 PRISM 7900`、`00621 OpenNR-IF`、
   `01197 UMAP`、`01584 JMA/MRI-CGCM`、`02184 Excel`、`00256 MALT`、`01061 socio-sense` —— 正文明确
   「用了」，但 gold 判 absent（多为他人论文的工具/模式名）。需要段落级 use-vs-mention 与 LLM 准入，另开卡。
2. **桶②对基金的成本**：4 篇 TP 的唯一证据在文献条目（见 §2），删了超 2pp 预算 → 本卡只对软件/数据集生效。
3. **未回刷全库**：本轮只回刷 eval16 的 295 篇（与上轮同口径）。全库其余篇仍带旧记录，
   建议随下次全量重跑一起清（守卫已在代码里，重跑即生效）。

## 5. 复盘：产物污染（第二次踩）

`entity_doc` 每跑一次都会用「本轮规则结果 + 产物里的 llm 记录」重写 `out_llm_trial/.../ner_lite.json`。
一旦某条 llm 记录被守卫误删（哪怕后来改对了规则），它就从产物里**永久消失**，重跑也回不来
（01510 丢 2 条数据集、02133 丢 1 条基金、00881 丢 2 条基金实证）。
本轮加了 `restore_products.py`：以 §5.1 备份 metadata 为准把 llm 记录补回产物，再重跑让守卫重新判。
**下次任何改 entity 的任务，收尾必须先跑 `restore_products.py` 再评估**，否则指标会被"越跑越低"干扰。

## 6. 复现

```bash
PY="C:/Users/zj/AppData/Local/Programs/Python/Python311/python.exe"
$PY coordination/tasks/T-20261202-JP-ENT-FP/rerun_entity.py --gold-only --apply --suffix r2
$PY coordination/tasks/T-20261202-JP-ENT-FP/restore_products.py     # 需要时把 llm 记录补回产物
KCI_NER_LLM_FALLBACK=0 $PY golden.py run --ws main
$PY coordination/eval/eval_16class.py --out coordination/tasks/T-20261202-JP-ENT-FP/eval16_after.json \
   --md coordination/tasks/T-20261202-JP-ENT-FP/eval16_after.md
$PY coordination/tasks/T-20261202-JP-ENT-FP/rerun_entity.py --restore --suffix r2   # 回滚
```

---

## 附：第一轮（已归档，被本轮取代）

第一轮在「不动抽取层、不缩词典、R≤2pp」约束下判为不可达，四组实验与 19/20/11 篇误报归因见同目录
`eval16_try*.json` 与 commit `9be88b7`。核心发现仍有效：**基金 pred 的 FP 主源是 `entity_doc`
「只回用 LLM 证据」分支全量并入，不是规则**；本轮的守卫正是加在这条路径之后。
