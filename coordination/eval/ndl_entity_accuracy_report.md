# 接入 NDLOCR 能否提升 16 类实体提取准确率

评估日期: 2026-11-25 ｜ 数据源: `eval/ja_gold.json`(11 篇日文 GT) + `out/`(1249 篇 unified)
复现: `python tools/eval_entity_accuracy.py` ｜ `python tools/eval_entity_diagnosis.py`

---

## 一、结论

**按当前接入方式(渲染侧第 4 源，不进 unify)，16 类实体的准确率变化严格为 0，不是"提升很小"，是"没有路径"。**

原因是结构性的，不是调参问题：**这 16 类的抽取器没有一个是读 `merged` 或 `raw` 的，全部只读 `out/<doc>/unified/page_N.json`**；而 `unify.py` 的 `CH` 是硬编码三元组、`len(present)==3` 是硬判据，ndl 的块只存在于 `merged/page_N.json` 的 `channels` 字段里，不进 `merged` 数组。两条路径不相交。

更关键的是第二层证据：**当前所有可量化的准确率损失，0% 能归因于 OCR 漏读**。14 个失败样本的 GT 内容在 unified 里的存在度全部是 **1.00**。瓶颈在规则层，换任何 OCR 源都不动它。

---

## 二、16 类实体基线准确率

口径与 `eval/gold_eval.py` 一致(NFKC+小写+去标点)；`affiliations`/`keywords` 为本脚本补算。

| # | 实体 | 当前准确率 | 可评篇数 | 数据来源 | ndl 接入后 Δ |
| --- | --- | --- | --- | --- | --- |
| 1 | 标题 | **1.000** (11/11) | 11 | `unified` → `front` | 0 |
| 2 | 关键词 | 1.000 (1/1) | 1 | `unified` → `issue` | 0 |
| 3 | 摘要 | **0.749** (6/8 满分) | 8 | `unified` → `abs` | 0 |
| 4 | 作者 | 0.982 (10/11) | 11 | `unified` → `front` | 0 |
| 5 | 机构 | **0.643** (4/11 满分) | 11 | `unified` → `front` | 0 |
| 6 | 期刊 | 1.000 (11/11) | 11 | `unified` → `issue` | 0 |
| 7 | 出版年 | 1.000 (11/11) | 11 | `unified` → `issue` | 0 |
| 8 | 卷 | 1.000 (11/11) | 11 | `unified` → `issue` | 0 |
| 9 | 期 | 1.000 (5/5) | 5 | `unified` → `issue` | 0 |
| 10 | 页码 | 1.000 (11/11) | 11 | `unified` → `issue` | 0 |
| 11 | 正文 | 无 GT | — | `unified` → `body` | 0 |
| 12 | 参考文献 | recall 1.000；title_ok 0.714–0.912 | 3 | `unified` → `refs` | 0 |
| 13 | 引文句 | 无 GT | — | `unified` → `cspan` | 0 |
| 14 | 科学数据集 | 无 GT | — | `unified` → `ner_lite` | 0 |
| 15 | 基金 | 无 GT | — | `unified` → `ner_lite` | 0 |
| 16 | 研究软件 | 无 GT | — | `unified` → `ner_lite` | 0 |

补充口径(同属 GT 可评，非用户所列 16 类)：标题(英) 1.000、摘要(英) 0.917。

**无 GT 的 5 类只能报规模，不伪造准确率**：

| 实体 | 合计产出 | 非零篇数 / 可评篇数 |
| --- | --- | --- |
| 正文 | 101,355 字 | 11 / 11 |
| 引文句 | 371 条 | 11 / 11 |
| 科学数据集 | 2 条 | 1 / 11 |
| 基金 | 2 条 | 2 / 11 |
| 研究软件 | 4 条 | 3 / 11 |

> 数据集/基金/软件数量偏低不等于漏抽：日文人文类论文本就少提这三类。日文语料里 `records=0` 是常态，此前已核实 204 篇补跑产物中 140 篇为空且属正确结果。

逐篇明细见 `coordination/eval/entity_acc.md`。

---

## 三、为什么 Δ = 0：三条结构性证据

**1. 抽取入口全部只读 unified**（逐文件核实）

| 模块 | 读取路径 |
| --- | --- |
| `metapy/front.py` | `udir = doc_dir/unified`，无 unified 直接跳过 |
| `metapy/abs.py` | `udir = doc_dir/unified` |
| `metapy/issue.py` | `udir = doc_dir/unified` |
| `metapy/refs.py` | `unified/page_N.json` |
| `metapy/cspan.py` | `unified/page_N.json` + `metadata.json` |
| `ner_lite.load_blocks` | `unified/page_*.json`，只取 `Text/Footnote`、剔文献页 |

**2. unify 看不见 ndl**：`unify.py` 的 `CH = ("mineru","dots","paddle")` 未改（两个提交的 blob 相同 `43d33a8f`）；取块时 `if b.get("ch") == ch`，行高统计用 `j0["merged"]`——ndl 两者都不在。

**3. 实测 A/B 逐字节相同**（唯一变量 = `raw/ndl` 有无）：7 个 `page_N.json` sha256 全等，`_unified_summary.json` 仅 `generated` 差 1 分钟；`metrics`/`levels`/`kinds`/`ch_defects`/`orphans` 全同。

---

## 四、决定性证据：准确率损失不在 OCR 层

对全部失败样本做"存在度"诊断：GT 文本按 16 字滑窗（机构用 8 字）切分，统计能在 unified 全文中精确命中的窗比例。

| 字段 | 文档 | pred 分 | 存在度 | 判读 |
| --- | --- | --- | --- | --- |
| 摘要 | 40_10588 | 0.000 | **1.000** (46/46) | 规则未选中 |
| 摘要 | 42_103 | 0.000 | **1.000** (27/27) | 规则未选中 |
| 摘要(英) | 42_103 | 0.082 | **1.000** (109/109) | 规则未选中 |
| 机构 | 2025_1 ×3 | — | **1.000** | 规则未选中 |
| 机构 | 40_10588 ×3 | — | **1.000** | 规则未选中 |
| 机构 | 42_103 / 42_185 / 42_93 / 52_230302 / 52_230725 | — | **1.000** | 规则未选中 |

**14 个失败案例，存在度全部 1.00，OCR 缺失 0 例。**

诊断过程中修掉两次假阳性，都记在这里以免被误读：
- GT 机构写作 `1)`，正文是上标 `$^*1$`，整串 fold 比对假报"缺失" → 改滑窗；
- 传参时 corpus 未 fold，英文大小写不匹配假报缺失 → 补 fold；
- 剥掉行首序号后，2025_1 那 3 条也归零为"规则未选中"。

结论：**规则层(段落归属、类别判定、页首区识别)是唯一瓶颈。** 换/加 OCR 源不会改变"文本已在、规则没选中"这件事。

---

## 五、ndl 侧的文本质量：两篇，方向相反，样本不足

| | 52_230725 | 40_10569 |
| --- | --- | --- |
| ndl 字符 / unified 字符 | 11,400 / 15,716 (72.5%) | 12,316 / 14,406 (85.5%) |
| unified 中表格标记占比 | 88 字 | 3,423 字 |
| 去掉标记后 | 15,628 → ndl 少 27% | 10,983 → **ndl 多 12%** |
| 行→块覆盖 | 0.922 | 0.787 |
| 与 unified char_dice | 0.838 | 0.822 |

两篇方向相反，且**都不是竖排**（NDLOCR 自报 `isVertical` 全篇仅 1 行）。样本只有 2 篇，恰好还都不在失败案例里（40_10569 全 1.000、52_230725 机构 0.5/refs title 0.714）——**现有数据既不能证明它能提升，也不能证明它会变差**。

唯一确定的负面证据：把 ndl 直接塞进 `merged` 数组会让 `unify` 的行高 P20 被行级窄框拉小，实测 `unified` 块数 11→13、`parts` 索引整体偏移。即"盲目让它参与"是劣化，不是改善。

---

## 六、若真要验证增益，需要什么

**先筛选，再投入**。把评估成本花在"存在度确实低"的文档上：

1. **筛选器**：跑 `tools/eval_entity_diagnosis.py` 的口径，筛 `existence < 0.8` 的文档；或从 `_layout_ja.json` 筛 `ncols=1` 且行框高>宽的竖排页。当前 11 篇 GT 里 **0 篇**满足前者。
2. **单篇对照**(不改冻结文件)：对筛出的文档，用 ndl 文本替换 `unified` 的 `main_text`（保留块结构），重跑对应 stage，比 GT 分。这是最小代价的"上界估计"。
3. **正式接入**：改 `unify.py` 的 `CH` 与 `len(present)==3`、重算 1249 篇。这是唯一能让 ndl 真正投票的路径，代价与风险都最高。

预期收益范围(基于代码路径推断，非实测)：只有**正文 / 参考文献 / 引文句**可能受益(依赖阅读序与正文完整度)；**标题/作者/机构/期刊/年卷期页**靠版式规则定位，ndl 不提供语义类别，收益≈0；**NER 三类**靠 LLM 提名+锚点回原文，ndl 的行级框可能提高 anchor 命中率，但当前基线的空结果多为"本来就没有"，可提升空间也有限。

---

## 七、数据文件

| 文件 | 内容 |
| --- | --- |
| `coordination/eval/entity_acc.json` | 逐篇 × 逐字段的 gold/pred/分值 |
| `coordination/eval/entity_acc.md` | 上表的完整 markdown 版(含逐篇明细) |
| `coordination/eval/diagnosis.json` | 失败归因逐条记录(存在度/窗命中/判读) |
| `tools/eval_entity_accuracy.py` | 准确率评估(复用 `gold_eval` 口径) |
| `tools/eval_entity_diagnosis.py` | 失败归因(OCR 缺失 vs 规则未选中) |

两份脚本均只读 `out/`，不写任何产出。
