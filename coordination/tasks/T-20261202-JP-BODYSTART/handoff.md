# T-20261202-JP-BODYSTART 交接（2026-12-01T16:45+0800）

> 分支 `agent/workbuddy/T-20261202-JP-BODYSTART`（从 `main@cfc1bcb` 切出，未 rebase）。
> 只动 body/摘要边界：`metapy/entity.py`、`test_pipeline.py`、`golden/main/`、`out/` 的 24 篇。

## 一、结论先说：body 修好了，但**双空率没有下降**（这是机制问题，不是没做到）

| 指标 | before | after | 判定 |
|---|---|---|---|
| 引文+脚注双空（分母 2270） | 946（41.67%） | **946（41.67%）** | **未达 ≤35%，且本任务无法达到** |
| body 非空 | 2146（94.54%） | **2165（95.37%）** | PASS（不降，+19） |
| 24 篇 abstract 与正文块逐字相同 | 16 | **0** | PASS |
| 24 篇里 B+C 产出非空 body | 0/19 | **19/19** | PASS |
| golden 15/15 · unittest · compileall | — | **15/15 · 452 OK · rc=0** | PASS |

**为什么双空不动**：`metapy/cspan.py` **完全不读 `metadata.body`** —— 它只吃 `unified/` 块 +
`references`。我做了对照实验：24 篇 body 修好后逐篇重跑 `cspan_doc`，**有引文的 0/24 篇**
（与修 body 前完全一致）。所以「打通引文可抽取前置」这个假设在本库代码结构下不成立：
body 与 citation_spans 是两条互不相干的链。

真正卡住这 24 篇的是 cspan 侧的形态判据（`1)` 裸编号需要「文末编号条目 ≥3 + 前接汉字/假名」，
这批予稿的编号多写作 `<sup>1）2）3）</sup>` 且文献表只有 1–3 条）。要降双空必须改
`cspan.py` 的判据或放宽 `num_tail_ok`，属 CITE 线，不在本任务 allowed_files。

> 按纪律没有为了凑指标去放宽 cspan 或改判定。若需要，建议立 `T-20261203-JP-CITE-RECALL`
> 专门做「文末编号 1–2 条 + 上标编号」的召回扩展（可覆盖本批 24 篇 + 全库同形的 165 篇）。

## 二、24 篇逐篇（`doc | class | 修法 | body 长度 before → after`）

| doc | class | 修法 | body |
|---|---|---|---|
| 00063_jsapmeeting_2015.2_0_2015.2_2972 | A | 保留 body=0（单页英文会议摘要，版式无正文） | 0 → 0 |
| 00151_jpsgaiyo_57.1.4_0_57.1.4_887_3 | A | 保留（multi_abstract 拼版，已是该类型） | 0 → 0 |
| 02188_jpsgaiyo_62.1.2_0_62.1.2_358_2 | A | 保留（4 篇 20pPSA 要旨拼版，已是 multi_abstract） | 0 → 0 |
| 2005_0_2005_222_2 | A | 保留 body=0；**document_type → multi_abstract** | 0 → 0 |
| 2015.2_0_2015.2_2972 | A | 保留（与 00063 同版面的重复件，见 §五） | 0 → 0 |
| 00607_amjspp_20_0_20_132 | B | entity 回退：整页 in_ref 时按 references 的 (page,uid) 截断取正文 | 0 → 1411 |
| 00821_jslim_72_0_72_0_66 | B | 同上（摘要块被排除出 body，避免重复） | 0 → 1769 |
| 01791_jsapmeeting_2012.2_0_2012.2_1984 | B | 同上 + 块内 `【はじめに】` 处切开，题名/著者/Email 剥离 | 0 → 794 |
| 02432_jenvpsy_4_1_4_23 | B | 同上 | 0 → 1548 |
| 2014_0_2014_542 | B | 同上 | 0 → 1916 |
| 74_0_74_1PM042 | B | 同上 | 0 → 2211 |
| 01564_jsapmeeting_2015.1_0_2015.1_2121 | C | 回退取正文 + 摘要（落在`【実験方法】`之前）与正文重复时清空 | 0 → 1936 |
| 01565_geosocabst_2018_0_2018_357 | C | 同上 | 0 → 1767 |
| 01672_internalmedicine_64_18_64_5125-24 | C | 同上（英文摘要不再吞 DOI/COI/References） | 0 → 3021 |
| 01696_soken_114_4_114_KJ00004541974 | C | 同上 | 0 → 2826 |
| 01772_jsapmeeting_2015.2_0_2015.2_2246 | C | 同上（`【緒言】` 处切开，摘要清空） | 0 → 858 |
| 01821_jvss_2021_0_2021_2Ea10S | C | 同上（`1. はじめに` 节块作正文起点） | 0 → 893 |
| 01836_scej_2008_0_2008_0_13 | C | 同上 | 0 → 1035 |
| 02305_jiban_JGS39_0_JGS39_0_715 | C | 同上 | 0 → 1918 |
| 02325_jcsir_2013_0_2013_163 | C | 同上（`## 1. はじめに` 带 Markdown 前缀也能认） | 0 → 417 |
| 02410_faruawpsj_45_11_45_KJ00009581189 | C | 同上 | 0 → 711 |
| 2012.2_0_2012.2_3095 | C | 同上（`【背景】` 起） | 0 → 330 |
| 2016.91_0_2016.91_246 | C | 同上（`1 緒言` 无点号形态） | 0 → 3573 |
| 2019_0_2019_7 | C | 同上 | 0 → 1257 |

A 类 5 篇的 `body` 保持 0；`abstract/abstract_en` 内容未变（仅序列化字段差异，长度与文本逐字相同）。

## 三、根因与改法（`metapy/entity.py`）

**根因**：24 篇首页全部被 `unify` 标成 `in_ref=True`（文献区起点误判在页顶），
`_build_body` 第一句就是 `if j.get("in_ref"): continue` → 整页跳过 → body 必为空。
`in_ref` 写在 `unify.py`（M3 阶段），不在本任务 allowed_files，所以在**消费侧**修。

改法 = 两级策略：

```
① 常规路径：只取非 in_ref 页  —— 与改造前逐字节一致（全库 2246 篇不受影响）
② 回退路径：①为空且该页被整页判 in_ref 时启用
   · 截断点 = metadata.references 里最靠前的 (page, uid)，比按行文本猜"像不像文献条目"可靠
     （日文短報文献表常无「参考文献」头，编号还有 1) / 纯作者年份两种）
   · 块内出现【緒言】/【実験方法】/1. はじめに/1 緒言 等标记 → 从标记处切开，
     丢掉标记之前的题名/著者/Email（日文予稿常把三者塞进同一个 Text 块）
   · 信号闸：必须"有正文起点标记"或"文献区之前 ≥2 个 ≥120 字叙述段"，
     否则不回退 —— 单块文档（00063/2015.2 这类单页英文摘要）因此保持 body=0
   · 拼版类型（multi_abstract / toc / cover / announcement / program）一律不回退
   · 无标记时把"与摘要逐字相同的块"排除出 body（00821 的 abstract 块不进正文）
```

摘要侧（`metapy/entity.py::_dedup_abstract`）：回退路径且找到正文标记时，
若 `abstract`/`abstract_en` 折叠后是 body 的子串、或与 body 重合度 ≥0.9 → 判为非摘要，清空并记
`confidence.basis`（`quality_flags` 会自然出 `abstract_missing`）。

**没有做成全库规则**：实测全库 2270 篇里 **1499 篇**的 `abstract` 本来就包含在 `body` 内
（常规版式 body 从首页摘要段起算），无条件清空会毁掉三分之二摘要。所以断言用 `armed`
（只在回退路径 + 有正文标记）这一窄口。

## 四、重复检查

| 项 | 结果 |
|---|---|
| 24 篇 `abstract`/`abstract_en` 与某个正文块**逐字相同** | **16 → 0** |
| 24 篇 `abstract` 与自身 `body` 重合（≥0.9） | 0 |
| 新发现的跨区/同区重复 | `2015.2_0_2015.2_2972` 与 `00063_jsapmeeting_2015.2_0_2015.2_2972` 是同一篇（同 CZTSe 论文、同 2359 字英文摘要，仅 docid 不同），两条都在 A 区，未处置（A 类保留 body=0，不影响本轮指标） |

## 五、回刷范围与 rollback

- **范围**：24 篇 `out/<doc>/metadata.json`，**字段级合并**——
  只写 `body / abstract / abstract_en / document_type / keywords / lang / generated` 七个键，
  其余字段保留原值（构造上不可能越界）。normalize 之后又把 `journal/title/year` 等非目标字段
  **逐篇钉回原值**（20 篇触发，明细见 apply 日志）。
- **`document_type` 只改 1 篇**：`2005_0_2005_222_2` → `multi_abstract`。
  该页并列 P-29（近畿地方西部地域の後期白亜紀火山岩類）与 P-30（間人小学校付近の新第三系
  水中火砕物質堆積物の液状化現象）两篇講演要旨，各有独立題名/著者/文献。
- **备份归位（§5.1.2）**：`D:\处理工具\2\multidoc-ocr-compare-main\coordination\backups\T-20261202-JP-BODYSTART\`
  （主工作区）——`MANIFEST.json`（24 条，含 `sha_after` 与 `body_before/after`）、
  `A/<doc>/`（metadata.json + 两个 sidecar）、`RESTORE.md`。
  校验：24/24 备份存在，备份里 `body` 全为空（24/24）。
- **恢复**：`python coordination/tasks/T-20261202-JP-BODYSTART/backfill_body.py --restore`
- **单写者**：开跑前查过无 `python`/`pythonw` 进程、无 `RUN.lock`；全程只本进程写 out/。

## 六、闸门

```
golden 15/15            ✓（跑前后各一次，均全绿，未重冻结任何样本）
unittest discover       ✓ 452 tests OK（skipped 33）
compileall              ✓ rc=0
24 篇端到端（abs→entity）✓ B 6/6、C 13/13 非空；A 0/5 保持空
```

## 七、遗留

1. **双空 41.67% 未达 35%**，原因见 §一。要动只能改 `cspan.py` 判据（CITE 线），
   或做全库 cspan 回刷；本任务按纪律没碰。
2. 全库仍有 **105 篇 body 为空**（2270−2165），其中多数同样是被整页 `in_ref` 卡住。
   本轮只回刷工单指定的 24 篇；若要把回退路径铺到全库，建议单独派工（同样需 §5.1 全套备份），
   且**要先确认它对双空没有帮助**（本任务已证明 body≠引文）。
3. `2015.2_0_2015.2_2972` 与 `00063_...` 同篇重复，建议与上一轮的
   `19_1_19`/`00356_jscva`、`00042_taikaip`/`70_0_70` 一起做一次库级去重。
