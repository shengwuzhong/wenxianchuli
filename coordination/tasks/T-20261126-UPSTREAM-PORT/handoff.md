# T-20261126-UPSTREAM-PORT — 交接说明

**Tool**: workbuddy · **Branch**: `agent/workbuddy/T-20261126-UPSTREAM-PORT` · **Base**: `31f80b7` · **Commit**: `fa04403`
**上游**: `upstream/main` = `3e63a3b`（fetch 于 2026-11-26 09:06），合并基线 `1393d42`，上游领先 10 个提交。

## 做了什么

从上游 10 个提交里筛出**与语言无关、与本地日文链路不冲突**的六件工具并入，其余整块放弃（理由见下）。

| 新增/改动 | 作用 | 相对上游的本地适配 |
| --- | --- | --- |
| `guardmap.py` | 改守卫前查影响面：`python guardmap.py <名>` 列全库引用点；`--top N` 给共享守卫排行 | 扫描范围加 `tools/`（评测脚本大量复用 metapy 守卫） |
| `golden.py` | 黄金样本回归集：`add` 冻结 metadata、`run` 重跑元数据段逐字段 diff、`list`/`rm` | 阶段集合取 `stages.ORDER ∩ (META_IDS ∪ {vertical, normalize})`，不手抄；跑前把 metadata 备份成 `out/<doc>/_metadata_pre_golden.json`，回归可逆 |
| `meta_diff.py` | 题录回归闸门：`snapshot` 全库 zip、`diff` 逐字段 + QC 恶化表 + 字段组统计 | `--tag` 与工作区前缀两侧口径统一（上游 `--ws X --tag t` 打完快照立刻找不到）；FIELDS 补 `document_type` |
| `refill.py` | 二次收敛·只填空回刷：重跑 front/abs/issue，只把**空**字段写上，已有值与结构性豁免强制盖回 | 阶段抛异常时把旧 metadata 原样盖回（上游只在正常路径保证）；新增 `--ws`，保留 `--root` |
| `failures.py` | 失败档案 + 轮次台账（`_rounds.jsonl`）+ HTML 进度报告（`_rounds_report.html`） | 聚类键改为 **metadata 刊名 → 退化到 doc id 里的 J-STAGE 刊键**（本库红单主因就是刊名抽不出，按刊名聚类无意义）；日期/关键词线索同时认日文（受付日/受理日/キーワード）；去掉 `--rebuild-registry`；未写原因的组只打印前 8 组 |
| `why.py` | 单篇口径聚合：红绿/字段来源/历史档案/展示备注/守卫实证 + 冲突检测；`--audit` 全库扫冲突 | 去掉"刊例族表 + DOI 注册表"一节（本库 DOI→刊名在 `metapy/issue._DOI_JOURNAL`，族表未登记）；备注词表映射到本库 QC 中文标签 |
| `workspaces.py` | 新增 `resolve_ws_root()`：`--ws` > `KCI_WS_ROOT` > `.gui_prefs.json` 当前工作区 > 主库 | 直取上游实现；三个 CLI 共用同一口径并在开跑前打印解析结果 |
| `.gitignore` | 忽略 `_meta_snapshot_*.zip` / `_meta_diff_*.json` / `_failures*.json` / `_rounds*.{jsonl,html}` | 同上 |

## 为什么放弃其余上游改动

| 上游内容 | 决定 | 理由 |
| --- | --- | --- |
| `metapy/webfill.py`(667 行)、`journal_toc_fill.py`、`odps_cmp.py`、`bench_docs*`、`golden/KCI11_17/*` | 不并入 | KCI(韩国)专用：抓 KCI 著录页、ODPS 导出表、국방과 보안 整刊目录。本库语料是 J-STAGE 日文，无对接面；上游自己也已把 webfill 移出链路 |
| `metapy/journals.py` | 不并入 | 族表 11 条全是韩文刊例；通用部分（DOI 注册表 + 卷期账本）与本地 `issue._DOI_JOURNAL`、`qc` 的 `volume_only` 豁免职责重叠，硬接会出现两套口径 |
| `metapy/langid.py` + `qc._body_stats` 俄葡法改造 | 不并入 | 本地 `qc.py` 已有仮名判据的日文识别（T-20261125-JP-LANG，含 GUI 语言筛选与回归）；照搬等于把已验收逻辑替换成不认日文的版本 |
| `metapy/front.py`(+3233)、`issue.py`(+723)、`abs.py`、`common.py`、`cspan.py`、`refs.py`、`m3.py` | 不并入 | 双方在基线上各自重写了同一批函数：上游走韩文守卫 + 俄葡法适配，本地走日文/竖排重写。三路合并会直接冲掉日文抽取与竖排链路，违反"不破坏现有功能" |
| `gui.py`、`viewer.py` | **已并入**（第二轮，`e222727`） | 原判"整体重写、会冲突"是误判：`git diff` 的 3530/240 行里绝大部分是 CRLF↔LF 噪声。忽略空白后仅 174 / 214 行，逐条按本地结构适配后可安全落地。详见下节 |
| `140cee8` 去占有量词（py3.10 CI 崩） | 不适用 | 已核查：本地 `metapy/`、根目录无 `++/*+/?+` 占有量词，本机 Python 3.11 |
| `db1b1ce` 取消免卷第三档豁免、`83e31fb` why 去白名单口径 | 不动 | 本地 `qc._NO_VOL_JOURNALS` 只有韩文「국방과 보안」，对日文语料不命中；删它属另一件事，不在本次范围 |
| `3e63a3b` 删 `start.bat` 收口到 `启动GUI.bat` | 不动 | 本地 `start.bat`/`start.sh` 是自建入口包装，与上游同名不同内容 |

## 验证

- `python -m unittest discover -p "test_*.py"` → **168 tests OK（skip 30）**
- `python -c "import ner_lite; ner_lite.selfcheck()"` → OK；`python -m compileall -q .` → 0
- 隔离工作区 `/d/tmp_golden`（复制真实文档 `00005_jjsrt_46_4_46_400` 22MB）：
  - `golden.py add` + `run --workers 1` → 9 段元数据链 1.4s 跑完，**0 差异**（重跑幂等），备份文件生成
  - `meta_diff.py snapshot` + `diff` → 0 变更，QC 恶化 0 篇
  - `refill.py --root` → 0 篇被补（该篇已无空字段），diff 复验仍 0 变更 → 证明"只填空 + 盖回旧值"纪律成立
  - `why.py` → 正确聚合（该篇 QC 判缺「卷/期」，字段来源 regex/header 逐项列出）
  - `failures.py` → 0 篇（隔离库无 uploads）；`--round` 台账与 HTML 报告生成路径验证
- 真实主库（只读 + 一次 `--round` 建基线）：`failures.py` → 775/877 未通过（11.6%），聚类可读（如「刊键 pscjspe 缺 期刊/卷/期/引文句」「日消誌 缺 期」「脳卒中 缺 期」）；`_rounds.jsonl`/`_rounds_report.html` 均按 `.gitignore` 不入库

## 遗留 / 下一步

1. 合并由 Integrator/人类决定（本分支未动 `main`）。`agent/workbuddy/main` 仍停在 `f334c3c`，落后本分支 5 个提交，需要一次快进。
2. `golden/` 目录目前为空：建议先对 `eval/`、`coordination/eval/` 里已人工确认的日文样本 `golden add`，把"已修好的别再改坏"变成秒级闸门。
3. `failures.py` 的聚类粒度目前是「刊 × 缺项全集」，单篇组较多；若觉得吵，可加 `--by-journal` 只按刊聚类。
4. `why.py` 的 `_parse_note` 只认「已回填:…; 原文仍缺:…」定稿格式；GUI 里自由文本备注不参与对账（设计如此）。
5. 卷期账本（`journals.issue_ledger`/`fit_issue`，同刊页码区间推断卷期）本地尚未落地——若「缺卷/期」长期占红单大头，可作为下一个任务评估。

---

# 第二轮: GUI / 查看器实质改动（commit `e222727`，6 文件 +408/−104）

## 先纠正一个口径错误

第一轮把 `gui.py` / `viewer.py` 判为"整体重写、合并会冲突"，依据是 `git diff --stat` 的 3530 / 240 行。
实际是 **CRLF ↔ LF 换行差异**：

```
git diff --stat                      gui.py 3530 | viewer.py 240
git diff -w --stat                   gui.py  174 | viewer.py 214
git diff --ignore-cr-at-eol --stat   gui.py  174 | viewer.py 240
```

忽略空白后只剩 174 / 214 行，都是可在本地结构上逐条落地的小改动。第一轮的排除结论作废。

## 改了什么

| 文件 | 内容 |
| --- | --- |
| `viewer.py` | ① `_meta_evidence_finder`：字段没 uid 时按文本在 unified 反查块（NFKD fold + 12 字滑窗 85% 命中 + `pages` 走 `span` 区间）；② `data-bx` 字段级定位：作者一人一行、机构一条一行，各带自己的 box，悬停/点击只框那一行，优先于整块；③ JS 新增 `imgwSvg()`/`citePop()`，悬停面从 `.refs .mf` 扩到全部 `.mf[data-u],.mf[data-bx]` |
| `gui.py` | 横向滚动条 + 列宽不再硬挤；实体视图按钮（更新实体/导出Excel）随视图挂出收起；「快速重跑(跳NER)」→「快速重跑(收敛链)」；时间分析列改累计口径；搜索框 18→12；归档原因对话框（与备注分离落库） |
| `stages.py` | `LEAN_IDS = META_IDS + [vreorder, vertical, normalize, viewer, index]` + 「收敛链」预设 |
| `entview.py` | `export_xlsx()`（openpyxl 惰性导入，缺包抛 `pip install openpyxl`） |
| `archive.py` | 快照补 `language`；`archive_docs(reason=, meta_reason=)`；搜索含 reason；md/csv 导出补「归档原因」列；CLI `--reason`；自检补「原因落库/语言落库」 |
| `test_pipeline.py` | `test_citation_hover_target_covers_nonreview_block` 的断言跟着选择器口径更新（旧字面量 `.refs .mf[data-u]` 已不存在），并补 `imgwSvg` 断言 |

### 与上游的差异（刻意保留本地口径）

- **总览带第 1 页约束**：上游 `_uid` 对跨页字段也回找；本地保留 `_p1_uid` 语义——跨页字段不给锚（首页 section 里没有它的眼/共识框），只对第 1 页字段补文本回找。
- **LEAN_IDS 含竖排三步**：上游是 `META_IDS + viewer/index`；本地 viewer 的竖排题名与规范化字段取自 `vreorder/vertical/normalize`，不进链会退回旧值。
- **不移植 webfill 相关**：`load_webfill_flags`、`state_special` 青蓝标签、「特殊」筛选档、备注列 🌐 前缀。本库无 webfill 阶段，标签永远不会命中。
- **作者行的 box 精度**：本地抽取器给的是作者合并块 box（4 人同一框），不是逐人行框。字段级定位仍生效（框住作者块），但"只框自己那行"要等抽取器输出逐行 box。

## 验证

- `unittest discover` → **168 通过（skip 30）**；`compileall` 0；`ner_lite.selfcheck` OK；`archive.py --selftest` **32/32**（含新增两项）
- 隔离工作区 `/d/tmp_view`（复制真实文档 36MB）：`stages.run(doc, LEAN_IDS)` → **13 段 0.8s 全通过**，无 OCR、无 LLM 调用
- 产物核对：`viewer_compare.html` 有 9 处 `data-bx`（作者 4 行 × 总览/页带）；期刊/年/页码由原先无锚 → 锚到页眉块 `u0_0`（该块正文正是「日緑工誌, J. Jpn. Soc. Reveget. Tech., 46(4), 400-404, (2021)」）
- 时间列：`[{ocr 30, llm 12}, {ocr 8, llm 0}]` → `38s : 12s`（原口径只取末次 `8s : 0s`）

## 新增遗留

1. `导出Excel` 依赖 `openpyxl`，本机 Python311 **未安装**：点按钮会弹「需要 openpyxl: pip install openpyxl」。要么装包，要么这键先留着不点。
2. `archive.py` 导出的 md/csv 多了一列「归档原因」（位置在备注前），若外部脚本按列序解析需同步调整。
3. 老归档索引无 `reason`/`language` 字段：清单里原因列回退显示备注，语言列空着；新归档才有值。

---

# 第三轮: 快进 / 黄金样本闸门 / 归档列序 / 作者回归修复

## 1. 分支快进（`agent/workbuddy/main`）

`f334c3c` → `e222727`，`git branch -f`（该分支未在任何工作树检出，无冲突风险）。
主工作区仍在 `agent/workbuddy/T-20261125-NDL-UNINSTALL` @ `31f80b7`，未动。

## 2. 黄金样本集已建（`golden/main/`，11 篇）

样本取自 `eval/ja_gold.json` 里已人工核对的 11 篇（3 篇 tier-A、8 篇 tier-B），`golden add` 冻结。

**闸门首跑就抓到真实回归** —— 重跑后作者字段被追加非人名：

| 文档 | 跑前 | 跑后 | 多出来的 |
| --- | --- | --- | --- |
| `40_10569` | 12 人 | 15 人 | 山鹿眞紀夫、短縮、入力率 |
| `40_10588` | 10 人 | 11 人 | 場合 |
| `43_10814` | 7 人 | 10 人 | 各群間、重症群、軽症群 |

根因（`metapy/doc_quality.py: raw_author_names`）：H1 之后取 6 行当"作者行窗口"，日文论文第 3 行就是「要旨：…」，其末尾汉字串（「…認めた場合」→「場合」）通过 `is_person_name`（2 个汉字的都算人名），再经 `single and len(raw_names) > len(new_authors)` 分支并入作者。原截断词表只有 `Abstract|Received|Key words|DOI|Vol.|No.|CONTENTS`，没有日文的「要旨/概要/抄録/キーワード」。

修复：
- 截断词表补 `要旨|概要|抄録|摘要|要約|キーワード|J-STAGE|JOI`；
- `_NON_NAME` 补通用词（場合/以上/以下/今回/近年/検討/解析/分析/評価/調査/増加/減少/傾向/特徴/必要/可能/重要/実際/一部/多数/少数/短縮/入力/各群/重症/軽症/症例/入院/退院/既往/主訴）作第二道闸。

修复后：8 篇（含三篇回归）复跑 `normalize` 全部 `SAME`，无一人被误删；`golden run` **11/11 ✓ 0 差异，墙钟 6.6s**；GT 四字段准确率 **77/77**（修复前 74/77，2025_1 的 川嶋渉造→川嶋涉造 归一后与 GT 一致）。

## 3. 库内清污（19 篇）

存量 metadata 里已有 19 篇作者混入同类通用词（「近年」「以上」「今回」「分析」等），逐字节备份到
`coordination/backups/T-20261126-AUTHOR-CLEAN/<doc>/metadata.json` + `manifest.json`（含每篇删了谁），
然后只摘掉这些条目，不重跑、不动其它字段。

- 17 篇各减 1 人；`00610_jsei_29_5_29_313`（コラム「生存時間解析…」）与 `01517_jajls_5_2_5_KJ…`（訂正告知）归零——原文确无作者行，之前那条是正文误抽。
- QC 复核：红单 802 不变；作者缺 228→230（上述两篇归零所致）；机构 295→294。

## 4. 归档导出列序（兼容外部按列解析）

「归档原因」从「备注」前移到**末列**：csv 第 14 列、md 最后一列。前 13 列（csv）/前 9 列（md）与原顺序一致，
按列序号解析的外部脚本不会错位。自检补 4 项列序契约（`archive selftest: 36/36 PASS`）。

## 5. `导出Excel` 可用

Python311 已装 `openpyxl 3.1.5`（+`et-xmlfile`）。实测 3 篇 → 4 行 × 19 列、表头加粗冻结 `B2`、中文表头、非法控制字符已清。

## 6. 三条"按你的建议"落定

- **`failures.py` 聚类粒度**：按上游口径保留「刊 × 缺项全集」，不加 `--by-journal`（上游同款）。
- **`why.py` 备注解析**：仍只认「已回填:…; 原文仍缺:…」定稿格式，GUI 自由文本备注只作展示、不参与对账（设计如此，未改）。
- **卷期账本**：先量化，不贸然落地。全库 877 篇里 缺「期」559、缺「卷」475、缺「期刊」482；**仅缺卷/期 62 篇（占库 7.1%、占红单 7.7%）**，其中 doc id 本身带「卷_期」的只有 16 篇。结论：卷期账本能救的上限是 62 篇，不是红单主因（主因是期刊 482 / 参考文献 303 / 引文句脚注 380）。已登记 `T-20261126-ISSUE-VOLUME`（P3），建议先做 doc id 直补（16 篇立竿见影），账本留到有 GT 的刊上再试。

## 验证

- `unittest discover` → **168 通过（skip 30）**
- `archive.py --selftest` → **36/36**
- `golden.py run --ws main` → **✓11 ≠0 ✗0，6.6s**
- `entview.export_xlsx` 真实 3 篇 → 4×19，可被 openpyxl 回读
- 11 篇 metadata 已两次"备份→判定→重冻结"，最终基线 = 修复后的收敛链输出
