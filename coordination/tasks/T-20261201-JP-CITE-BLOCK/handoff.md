# T-20261201-JP-CITE-BLOCK 交付说明（workbuddy → deepseek review）

日期：2026-12-01 ｜ 分支 `agent/workbuddy/T-20261130-JP-FIX` ｜ 工单位置 `coordination/tasks/REWORK-20261201-JP-FIX.md §4`

## 1. 结论（先看这一段）

| 指标 | 改造前（工单基线） | 改造后 | 工单要求 | 判定 |
|---|---|---|---|---|
| 分母（有 metadata 的篇） | 1990 | 1990 | — | — |
| 双空（`citation_spans` 空 且 `footnote_refs` 空） | 944 = **47.44%** | 850 = **42.71%** | ≤ 43% | **达标** |
| `citation_spans` 非空 | 1046 = 52.56% | 1063 = **53.42%** | 上升 | **达标** |
| `references` 被改动篇数 | — | **0** | 不回退 | **达标** |
| `span` 非空但 `quality_flags` 仍写 `citations_missing` | 100 篇（历史遗留） | **0** | — | 已清 |

- 补出 span 的篇：**94 篇**（另有 6 篇补跑后重算回 0，见 §5，是过滤器的收益不是损失）。
- 三闸门：`golden 15/15`、`unittest 404 OK(skipped=33)`、`compileall exit=0`。
- 改造范围：`metapy/cspan.py` 一个文件（allowed_files 内），未动 `issue.py`/`common.py`/任何检索层。

## 2. 做了什么（改了哪三处判据）

### 2.1 上标型 / 方括号型各自单独开闸（本任务的主体）

原代码只有一个总开关：

```python
numeric_on = (n_num + n_sup) >= NUMERIC_CITE_MIN and (n_num + n_sup) > n_fn
```

「方括号 + 上标」候选必须 **≥3 条** 才开。实测双空池里这两类的正文候选绝大多数只有 1~2 条，
因此整类被压成双空。改为各自开闸，总开关保留（`ambiguous` 的语义不变）：

```python
sup_on = bool(n_sup) and not n_fn and bool(ridx.max_num)   # ^{n}
num_on = bool(n_num) and not n_fn and bool(ridx.max_num)   # [n]
```

三个条件都不能少：有候选、**无脚注候选**（有 `n_fn` 时 `^{n}` 大概率是脚注引用，归 `frefs`）、
**文献表有编号**（`max_num==0` 时对号无目标，开了只会产 unlinked 噪声）。
span 侧仍受原有 `n0 > ridx.max_num` 上限保护，超表编号不出。

### 2.2 作者行上标不算引文（`_author_block`）

「前川 透 `$^{1}$` 島田隆男 `$^{2}$`」的 1/2 是机构序号。两种形态：

- ① 含机构词（`_ORG_TXT`）且块短（<160 字）；
- ② 块内 ≥2 个上标、<120 字、**无任何句读**（00485/00635 实证：多作者行既没机构词也没标点）。

**前置闸（本轮补的，见 §6.1）**：块里有句末标点 `。．！？` 就直接判「不是作者行」。
作者行是名册不是句子，不会以「。」收尾。

### 2.3 公式句里的上标是数学指数（`_MATH_SENT`）

`$$ \frac{\partial u_{i}}{\partial x_{i}}=0 $$`、`(kg/m^{3})`、`Y_{i}^{1}` 里的上标不是引文。
整句命中公式标记时跳过 `superscript` 分支（`numeric` 方括号不受影响）。

## 3. 与工单建议的偏离（必须看，附证据）

工单 §4.2 建议「挑占比最高的一类先做」，把方向写成
**「原文有括号年份引用（`（著者 2019）`/`(Author 2019)`）但未抽 `citation_spans`」**。

**实测这一类在日文库全库 0 篇 / 0 条**（`probe_cite.py` 输出「有括号年份(括注式) 篇/条 = [0, 0]」）。
日文文献的引用是 `^{n}` / `^{n,m)}` / `[n]` / `N)` 四种形态，没有英文的 (Author, Year) 括注习惯；
英文篇里的括注式 `(OAE, 2019)` 由既有 `parenthetical` 形态处理，本来就不在双空池里。

于是改按实测占比取前两类：

| 双空池内的形态（改造前） | 篇/条 |
|---|---|
| 无 references（`cspan_doc` 第一条就 return，结构性双空） | 648 篇 |
| 有 references 且 **有 `N)` 数字括号** | 178 篇 / 1740 条 ← **本轮没做** |
| 有 references 且 **有 `^{n}` 上标** | 96 篇 / 221 条 ← **本轮做了** |
| 有 references 且 **有 `[n]` 方括号** | 29 篇 / 52 条 ← **本轮做了** |
| 有 references 且 **有括号年份** | 0 篇 / 0 条 ← 工单建议的方向，不存在 |
| 四种形态都没有（原文事实） | 100 篇 |

为什么先做「上标 + 方括号」而不是条数更多的 `N)`：`N)` 与正文列举（「手順 1) 2)」）混淆度高，
需要额外界定才能安全开闸，属另一类风险；而上标/方括号是明确的引文标记。工单也只要「只做一类」。

## 4. 验收量具（可复跑）

```
python coordination/tasks/T-20261201-JP-CITE-BLOCK/probe_cite.py    # 双空池分类（分母/双空率/四形态）
python coordination/tasks/T-20261201-JP-CITE-BLOCK/verify_cite.py   # 验收三块：全库口径 / flag 一致性 / 备份回比
python coordination/tasks/T-20261201-JP-CITE-BLOCK/spotcheck20.py   # 20 篇对照表 → spotcheck20.md
```

`verify_cite.py` 的「备份回比」逐篇拿 `coordination/backups/T-20261201-JP-CITE-BLOCK/` 里的
字节副本与现值比 `references`：**124 篇全部逐条相同，0 篇被改动**——这是「参考文献条目准确率不回退」
的直接证据（本任务根本没写 `references` 键，回填脚本的 diff 白名单也只放行 `citation_spans`/`generated`）。

## 5. 抽检判定（工单 §4.3 要求的 20 篇对照）

详见 `spotcheck20.md`（20 篇 × 前 3 条 span 的原句 + 关联文献 + 逐篇判定）。
**20 篇 20 判「真引文」，0 误报**。等距抽样步长 4（池 94 篇）。

6 篇补跑后重算回 0 的单列在表末，逐块核过（`diag_zero.py`）：

| 文档 | 成因 |
|---|---|
| `00485_gee_53_8_53_8_2036` | 作者行 `前川 透 ^{1} 島田隆男 ^{2}` |
| `00635_railwayengineering_28_1_28_21` | 作者行+机构 `小原 優輝 ^{1}・鍋島 康之 ^{2} 1学生会員 明石工業高等専門学校…` |
| `00577_jssdj_55_2_55_KJ00005019714` | 单位指数 `(kg/m^{3})`、`(m^{2})` |
| `00945_jsmecmd_2011.24_0_2011.24_532` | Navier-Stokes `\frac{\partial u_{i}}{\partial x_{i}}=0` |
| `01381_pscjspe_2017A_0_2017A_733` | 公式句内的 `^{2}` |
| `02323_tjsass_60_2_60_T-16-26` | 公式句内的上标 |

这 6 篇不是「没修好」，是**初版把它们修错了**（各出 1~2 条噪声），判据收紧后回到 0 才对。

## 6. golden 两处差异的判定（供 review 复核）

本轮 `golden run` 先掉到 ✓13 ≠2，逐条定因后归属如下：

### 6.1 `42_103` —— **是回归，已修**

`_author_block` 形态①（含机构词且 <160 字）把正文句
`大学病院モデル：大学病院は各都道府県の医療の中心であり，…できるはずである ^{16,17}。`
误判成作者块，一次吃掉 2 条真引文（16/17）。修法即 §2.2 的前置闸：有句末标点 → 不判作者行。
修后 `42_103` 回到 15/15 一致，`citation_spans` 15 条、`citation_resolve.total` 15。

### 6.2 `00170_arfe_56_3_56_124` —— **不是回归，是改进，已 `golden add` 更新样本**

被删的 2 条都在同一句公式里：

```
$$ ATU=\mathrm{E}\left[Y_{i}^{1}\middle|T=0,p(x)\right]-\mathrm{E}\left[Y_{i}^{0}\middle|T=0,p(x)\right] $$
```

`Y_{i}^{1}` / `Y_{i}^{0}` 是数学上标，不是引文；一条原为 `exact`（误配 ref1）、一条为 `unlinked`（纯噪声）。
`_MATH_SENT` 跳过整句后：`citation_spans` 27→25，`citation_resolve` `total` 27→25、`unresolved` 2→1
（消掉的正是那条误配）。已执行：

```
python golden.py add main 00170_arfe_56_3_56_124 --note "…2026-12-01 CITE-BLOCK: 公式句跳过上标后 citation_spans 27→25 …"
```

原 note 全部保留，新 note 追加了删掉的是哪两条、为什么该删。**这是本任务唯一一次改样本**，
如果 review 认为不该动 golden，请退回 `git checkout HEAD -- golden/main/00170_arfe_56_3_56_124.json`，
届时闸门会停在 14/15 —— 那说明判定口径有分歧，需要人来裁。

## 7. 备份与回滚

- 备份目录：`coordination/backups/T-20261201-JP-CITE-BLOCK/`（**主工作区**，不是 worktree 内）
- 规模：A 区 68 篇 + B 区 56 篇 = **124 篇 × 2 文件 = 248 文件 / 6.7MB**（`metadata.json` + `metadata_audit.json` 逐篇字节副本）
- 为什么是 124 而写入的是 94：先判池再备份，池内「有候选」的篇（100 篇 `filled` 判定 + 30 篇 `still_empty` 重跑）都留了副本；最终 94 篇涨、30 篇仍空、6 篇回 0，全部可回滚。
- 回滚（逐字节盖回，不依赖 git）：

```
cp -r coordination/backups/T-20261201-JP-CITE-BLOCK/A/. out/ && cp -r coordination/backups/T-20261201-JP-CITE-BLOCK/B/. zones/zone_b/out/
```

- 写入前每篇都做了「只允许 `citation_spans`/`generated` 变化；audit 侧只允许 `cspan`/`generated` 变化」的逐键比对，
  越界即整篇回写。本轮 **ROLLBACK 0 次**。

## 8. 遗留（下一类 / 已知缺口）

1. **`N)` 数字括号型仍是最大的一块**：双空池内还剩 98 篇 / 917 条（`probe_cite.py` 当前输出）。
   需要先解决「与正文列举 `1) 2)` 混淆」的界定，才能开闸——建议单独立项，不要塞进本任务。
2. **`^{1-4}` 区间只取首末**：00886 实证，区间展开成 1 和 4，中间 2、3 不出 span。既有行为，非本轮引入。
3. **同一句切块重复出 span**：00273 同一句因跨块被算两次（都指 ref1），需按 `(page, sentence, ref_no)` 去重。
4. **无编号文献表（`max_num=0`）整类无解**：30 篇 `still_empty` 里多数是这个原因（`audit.cspan.num_mode.max_num`）。
5. **未加单测**：本任务 `allowed_files` 只有 `metapy/cspan.py` 与任务目录，`test_pipeline.py` 不在内，
   故 `_author_block` / `_MATH_SENT` / `sup_on` 三处判据**没有单测覆盖**，只靠 golden 与抽检。
   建议在集成任务里补 `test_pipeline.py::CiteBlockGateTest`（4 例：正文句含「大学」不判作者块、
   作者行两形态各 1 例、公式句 `^{2}` 不出 span、文献表无编号时上标闸门不开）。

## 9. 事件台账

见 `coordination/audit/20261201-workbuddy.jsonl` 中 `task == "T-20261201-JP-CITE-BLOCK"` 的 4 条：
① 状态改 blocked ② 初版回填（96 篇）③ 判据收紧后重算 + 全库幂等补跑 ④ 验收与三闸门。
每条 `rollback` 都是可执行命令，写 `out/` 的事件都记了「备份目录 + 文件数」。
