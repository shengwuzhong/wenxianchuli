# T-20261201-JP-EVAL-GOLD 交接（整改版，冻结于 2026-12-01T15:06:16+0800）

## 一句话结论

Integrator review 的 6 条必改 + 复审新增的 1 条（P0-5 字段扁平化）全部落地，**验收 6/6 全绿**：
规范升 v2 补齐四类归属规则、双标按新规则归一后重算（状态 95.00% / 严格 81.46%）、
239 条差异逐条裁决（178 条入队全裁完，0 条升级）、verify 的 git 调用加了 GIT_EXE→_util→which
三级兜底与指纹降级、标注源已入库、4 篇 document_type 按证据改正、
**109 处 dict 型字段已扁平化为 str/list/int 且类型断言 0 例外**。

## 二、P0-1~P1-6 逐条处理与结果

### P0-1 规范：ANNOTATION.md v1 → v2 ✅

| 改动 | 位置 | 内容 |
|---|---|---|
| 版本号 | 头部 | v1 → **v2（2026-12-01，整改 P0-1）**，并写明「重算不许重标，只许按 §4 归一后重比」 |
| 长列表 | §4.1（新增） | 逐条拆禁止连写；**上限 40 条**，超出记哨兵 `"…(+M 条)"`；哨兵不计数不校验不比对；不影响 presence |
| 截断文本 | §4.2（新增） | 统一**前 600 字** + `truncated: true`；必须从字段真实起点起（正文首字符，不是「1. はじめに」节标题） |
| 上标归一 | §4.3（新增） | `^{1)}` / `¹）` / `1)` / `<sup>1</sup>` / `<sub>₁</sub>` 同一形态；给归一表（NFKC + 上标数字→普通数字 + 去 `^_{}` + 全角括号→半角 + 剥行内标签） |
| absent vs unknown | §4.4（新增，替 v1 §2） | 三条反证（类型/版面/篇幅）→ `absent_in_source`；三条都不成立 → `unknown`；**判 absent 必须写出 page+uid**，写不出就是 unknown；并写死「本页没印卷期」的分界（有固定位置→absent，无固定位置→unknown） |

### P0-2 双标复算（不重标，按 §4 归一后重算）✅

`dual_sample.py` 新增 `norm_sup / norm_list / norm_text / norm_field / prefix_eq`，`compare` 改双口径：

| 口径 | 结果 | 说明 |
|---|---|---|
| **状态一致率**（v2 主口径，闸门 ≥90%） | **95.00%**（912/960） | presence 归一后相同即一致；值差只记「值有差」，不扣状态分 |
| **严格值级一致率**（供人裁） | **81.46%**（782/960） | 从 v1 的 75.21% 提升 6.25 个点，全部来自归一（**未重标任何一条**） |

归一消解 **61 条**（上标形态 60 + 行内标签 1）；归一后仍值不同 **130 条**；状态不同 **48 条**；合计 **239 条**入仲裁队列。

### P0-3 仲裁：239 条逐条重判 ✅

- 239 条 = 61 条「归一已消解」（判 present，保留 A 值，不改 gold）+ 178 条真差异
- 178 条按 **56 篇聚类分 8 组**，8 名第三方仲裁员（既非 A 也非 B）逐条读 blind 原文裁定
- 裁定分布：**present 142 / absent_in_source 9 / unknown 27 / null 0**
- **escalation 0 条** —— 178 条全部有原文判据（引原文片段或 page+uid），无一条需要升级人裁
- 回写：`adjudication.jsonl` 239 条全部带 verdict + arbiter_note；`annot/` 回写 150 条（值 + presence + 证据跟着采纳方走）；`escalation.jsonl` 为空文件（0 条）

仲裁中被纠正的典型错误（说明这一步不是走过场）：
- **伪造引文**：`01978` 的 B 标「（久保田ら，2018）」全文 0 次命中 → 取 A 的 13 条
- **串篇**：`02549` 一页 4 篇予稿，B 在 7 个字段上混入同页他篇 → 全取 A（尾码 `_4`=27aZE-1）
- **改字**：`02225` A 把 OCR 原样的「ボート」改成「ポート」、`02163` A 改了印刷体「上海侍好味之素食品」→ 取原文形态
- **起点错**：`00506`/`00328` A 取了节标题或摘要中段 → 按 §4.2 改从真实起点起
- **OCR 误字**：`00629` 「愛知学院大学歯学部」被 OCR 成「菌学部」→ 取正字
- **连写违规**：`00536`/`02236`/`01978`/`02064`/`02046`/`01447`/`01275`/`01588`/`55_1`/`00328`/`01597`/`00129`/`01404` 的关键词 → 一律取拆分方
- **超上限截断**：`00536` 文献 63 条→40+`…(+23 条)`；`01978` 50 条→40+`…(+10 条)`；`01584` 48 条→40+`…(+8 条)`；`00129` 引文 58 个→40+`…(+18 条)`；`02236` 摘要 962 字→600+truncated

### P0-4 verify_gold.py 修 git 兜底 ✅

- 新增 `_git_exe()`：`GIT_EXE` 环境变量 → `coordination/_util.get_git()`（本机 PortableGit）→ `shutil.which("git")` → `"git"`
- 新增 `_run_git()`：git 不存在/不可执行返回 `None` 而非抛异常
- `c6` 改写：检查范围从「仅工作区 diff」扩到「**BASE(bb8b2a7)..HEAD 的提交 + 暂存 + 工作区 + 未跟踪**」（提交后仍能检出）
- **降级路径**：git 完全不可用时改比 `codefingerprint.json`（38 个抽取代码文件的 sha256 基线），不崩、给告警
- 实测两条路径：正常 → `改动 26 个文件, 触及抽取代码 0 个`；强制 `_run_git` 返回 None → `git 不可用，改指纹比对 38 个文件：不符 0 个（降级告警）`

### P1-5 标注源入库 ✅

`annot/`（295 篇）与 `annot_dual/`（60 篇 B 标）已入库，`blind/`（49 MB）仍由任务目录 `.gitignore` 排除。

### P1-6 ground truth 修正 ✅

| doc | 原 dt | 改后 | 证据 |
|---|---|---|---|
| `02284_eaef_9_3_9_201` | toc | **article** | 7 页全文：Abstract / 1.Introduction–4.Conclusions / 30 条 References |
| `01681_jsmemsd_2011_0_2011_35` | program | **article** | 2 页講演論文（生産システム部門研究発表講演会 2011, pp.35-36） |
| `01233_worksrev_4_3_4_1` | toc | **article** | 14 页全文（Works Review Vol.4 (2009) 34-47），有卷期页/正文/注 1~9 |
| `54_2_54_JJID.2001.47` | toc | **article** | 8 页完整 Review（SUMMARY + 正文 + 56 条 REFERENCES） |

- 这 4 篇的 `absent_in_source` 依据都是**实质扫描证据**（「全 8 页 130 余块扫描：无…」），不是「因为是 toc 所以没有」的类型反证，**改 dt 不影响 presence**，无需重判
- 改正后 gold 内 dt 分布：`article 276 / multi_abstract 11 / toc 4 / cover 2 / magazine 1 / announcement 1`（article 由 272 增至 276）
- `00057_jjca1963_43_2_43_2_AP3` 已标 `anomaly: "filename_mismatch"`（文件名指向地図学会誌论文，实际内容为国土地理院中越地震灾害图），presence 仍按图面实际内容判
- `00207_jfsc_130_0_130_628` 整页纯白，16 类**全 unknown**，未洗成 absent，已在 `untagged.txt` 与 notes 说明

### P0-5（复审新增）字段扁平化 + 类型断言 ✅

**问题**：仲裁回写路径未经字段扁平化，gold 里 12 类共 **109 处**字段是 dict 而非 str/list/int
（例 `00125` 的 `journal` 成了 `{"journal": null, "journal_en": "The Physical Society of Japan (JPS)"}`）。

**修复**：`gold_build.py` 新增 `flatten_doc(a)` 与 `assert_types(doc) / EXPECT_TYPES`，
**正常标注与仲裁回写走同一个 flatten**（不再有第二条组装路径）。

解包裹规则（循环至稳定，支持自包裹与跨字段包裹）：

| 形态 | 例子 | 处理 |
|---|---|---|
| 自包裹 | `{"citation_spans": [...]}` | 取内层 `[...]` |
| 跨字段包裹 | `{"journal": null, "journal_en": "…"}` | 拆成 `journal` + `journal_en` 两个 str |
| 跨字段包裹 | `{"abstract": null, "abstract_en": "…"}` | 拆成 `abstract` + `abstract_en` |

按类强转：`journal` 拆 ja/en；`body_excerpt`/`abstract` 取字符串；
`references`/`keywords`/`citation_spans`/`authors`/`affiliations`/`funding`/`software`/`datasets` 取列表；
`year` 取 int；`volume`/`issue`/`pages_range` 取字符串。

**109 处修复清单（逐类计数，与复审报告完全一致）**：

| 字段 | 处数 | 字段 | 处数 |
|---|---|---|---|
| citation_spans | 24 | datasets | 6 |
| keywords | 16 | software | 5 |
| abstract | 14 | affiliations | 5 |
| references | 13 | funding | 3 |
| journal | 10 | authors | 3 |
| body_excerpt | 8 | pages_range | 2 |

**类型断言输出**（`gold_build.py` 落盘前，任一例外即 `return 2` 拒绝写文件）：

```
字段扁平化修复 109 处: citation_spans 24, keywords 16, abstract 14, references 13, journal 10,
                      body_excerpt 8, datasets 6, software 5, affiliations 5, funding 3, authors 3, pages_range 2
类型断言: 0 例外（295 篇 × 19 字段）
可收 295 篇 / 拒收 0 篇
```

落盘后复扫：`gold 内仍为 dict 的字段: 无（0 处）`。16 类 counts 与修复前**完全一致**（只改类型、不改判定）。

## 三、冻结指纹（整改后）

```
eval16_gold.json        295 篇 / 5.03 MB
  sha256 = 78a24f2d22e2cacf15a460ef92035a2d74e098e343f895be0b493764d2b3de64
eval16_gold_counts.json
  sha256 = f3cd3198ef6a49821d5744a7d56894db3153ec4e39a74957b5d3ace3df7644f1
冻结时间                2026-12-01T15:06:16+0800
拒收                    0；证据 6596 条；short_of_60 全 0；dict 字段 0 处
```

> 上一版（未扁平化）：gold sha256 `a25d415e…`，冻结 2026-12-01T14:59:48+0800。本版取代之。

| 类 | present | absent | missing | unknown |
|---|---|---|---|---|
| 标题 | 286 | 7 | 0 | 2 |
| 作者 | 276 | 16 | 0 | 3 |
| 机构 | 269 | 23 | 0 | 3 |
| 期刊 | 255 | 23 | 0 | 17 |
| 出版年 | 241 | 31 | 0 | 23 |
| 卷 | 189 | 80 | 0 | 26 |
| 期 | 176 | 87 | 0 | 32 |
| 页码 | 267 | 22 | 0 | 6 |
| 关键词 | 187 | 106 | 1 | 1 |
| 摘要 | 218 | 76 | 0 | 1 |
| 正文 | 277 | 17 | 0 | 1 |
| 引文句 | 238 | 56 | 0 | 1 |
| 参考文献 | 234 | 60 | 0 | 1 |
| 基金 | 74 | 220 | 0 | 1 |
| 软件 | 89 | 205 | 0 | 1 |
| 数据集 | 70 | 224 | 0 | 1 |

## 四、验收逐条（verify_gold.py，**6/6**）

```
PASS 1 抽样可复现          sha256 一致, 重跑 一致
PASS 2 16 类正例 >=60      16 类全部 >=60（最低 数据集 70）
PASS 3 双标一致率 >=90%     状态一致 95.00% (912/960), 严格值级 81.46%（归一消解 61）, 仲裁 239 条
PASS 4 presence 四态/反证   四态齐全, 问题 0 条
PASS 5 证据 page+uid       6596 条, 缺 page/uid 0 条
PASS 6 未改抽取代码         改动 26 个文件（含提交与工作区）, 触及抽取代码 0 个
```

## 五、进度与遗留

| 项 | 数 |
|---|---|
| 抽样 | 703 |
| 已标（单标） | 295（A 235 + B 60） |
| 未标 | 408（`untagged.txt`，留作后续增量，本轮不标） |
| 双标 | 60/60 |
| 仲裁 | 178 条全裁完，escalation 0 |

遗留（不影响本轮验收）：

1. **严格值级 81.46% 仍低于 90%**，缺口全在「两方都是原文真子串、但一方更全/起点不同」的 130 条里。
   仲裁已逐条定谳并回写，但**回写后的 A 标不再独立**，所以不能用回写后的数据刷一致率——
   要拿到真实的严格口径数字，需另抽新 60 篇独立双标（未做）。
2. **408 篇未标**。
3. `escalation.jsonl` 为空文件（0 条升级）。若评审认为某些 unknown 应当升级，可从
   `adjudication.jsonl` 里筛 `verdict=unknown` 的 27 条复核。

## 六、复现命令

```bash
PY="C:/Users/zj/AppData/Local/Programs/Python/Python311/python.exe"
"$PY" coordination/tasks/T-20261201-JP-EVAL-GOLD/gold_build.py            # 合并 + anchor 校验 + counts
"$PY" coordination/tasks/T-20261201-JP-EVAL-GOLD/dual_sample.py --compare # 双口径一致率
"$PY" coordination/tasks/T-20261201-JP-EVAL-GOLD/verify_gold.py           # 6 条验收
```

## 七、回滚

```bash
git checkout HEAD -- coordination/eval/eval16_gold.json coordination/eval/eval16_gold_counts.json
git checkout HEAD -- coordination/tasks/T-20261201-JP-EVAL-GOLD/annot
git checkout HEAD -- coordination/tasks/T-20261201-JP-EVAL-GOLD/annot_dual
git checkout HEAD -- coordination/tasks/T-20261201-JP-EVAL-GOLD/adjudication.jsonl
```
回到整改前状态：`git reset --soft 77b8e32`（整改前最后一个提交）。
