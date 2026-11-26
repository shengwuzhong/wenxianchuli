# T-20261126-TITLE-CONTACT · handoff

## 一句话

`front._pick_title` 英文分支漏了通讯行守卫，导致 `title_en` 被 `$ ^{*} $E-mail: …` 占据，
并连带把 `abstract_en` 起点和 `keywords_lines` 一起带坏。已修，golden 可验。

## 起因（自查发现，不是用户报的）

在回答「目前还有什么问题」时跑 `golden.py run --ws main`，发现 **15/15 篇全有差异**
（配置为 ✓0 ≠15 ✗0）。逐条判定后分出三类，其中一类是真回归：

| 文档 | 旧值（f8e517b 后） | 应为 |
|---|---|---|
| 9_1 | `title_en = "E-mail: ykanemitsu@med.niigata-u.ac.jp, masakim@…"` | `Development and Application of LC-MS/MS Method…` |
| 5_55 | `title_en = "E-mail: i-waga@foneslife.com"` | `Large-scale Disease Proteomics by Aptamer Technology` |
| 9_1 | `abstract_en = "• ATP, GTP, $ \beta $-NAD…"`（正文列表） | `Because cancer has unique plasticity…`（尾页 p11） |
| 9_1 | `keywords_lines = []` | `["Keywords: absolute quantification; cancer; …"]` |

## 根因链

f8e517b 把英文题名从「只取块首行」改成「块内逐行试选」（为 00256 的
「和文著者 + 英文题名同块」形态）。守卫加了 author / address / formula / reference，
**漏了 contact**。

于是：

1. 首页作者块第 2 行 `$ ^{*} $E-mail: …` 纯拉丁、长度 70、不含 CJK/仮名 → 被选成 `title_en`
2. `abs` 以 `t_en` 为锚点定位英文摘要 → 锚到首页作者块，`from_tail` 判定失效，
   `abstract_en` 从正文列表起收（`• ATP, GTP…`）
3. 同一失效路径下尾页 Keywords 行不再被扫到（收集循环 `if p > 2 and not from_tail: break`），
   `keywords_lines` 整段丢失 —— 这同时让 `keywords` 的来源也归零

## 改动

`metapy/front.py`：英文逐行试选加 `is_contact_line(ln)` 拒绝（判据复用 `metapy.common`，
与 `abs` 的摘要起点守卫同一份实现，不另造）。

`test_meta_language.py`：新增 `TitlePickContactLineTest` 2 例
- E-mail 行在作者块里时不进题名
- 作者行之后的真英文题名仍能取到（防"一刀切拒掉整个块"）

## 验证

`golden.py run --ws main`（**工作树代码 × 主库数据**，用工作树跑才会加载本补丁）：

| 文档 | 修复前差异 | 修复后差异 | 归位字段 |
|---|---|---|---|
| 9_1 | 14 处 | 6 处 | title_en / abstract_en / keywords_lines / authors / affiliations |
| 5_55 | 9 处 | 5 处 | title_en / abstract_en / keywords_lines / authors |

剩余差异**不是本提交引入**，分两类：

1. **口径变化（需 `golden add` 更新样本）**：`keywords` 推定词→null（15 篇全中）、
   `abstract` 英文顶替→null（00170 / 2025_1 / 52_230302 / 52_230725）
2. **main 既有漂移**（用 main 原生代码跑同样存在，与本补丁无关）：
   - entity 字段 schema `{kind,name,locations}` → `{kind,name_model,source,locations}`
     （9_1 / 42_93 / 43_10814 / 2025_1 / 52_230302）
   - `body` 内容差异 8 篇（42_103 关键词行混入 body 起点、5_55 body 起点错位、
     52_230725 尾部截断、9_1/2025_1 汉字与括号归一化）

测试：`test_meta_language` 13 OK；`discover` **210 OK / 30 skipped / 0 failed**。

## 遗留（需要人定）

1. **golden 闸门在 main 上就已经红了**（用 main 原生代码跑同样 15/15 有差异）。
   合并过程中没有人处置这批差异，所以它现在不能当"别改坏"的判据。
   建议：按上面两类逐条确认后 `golden add` 更新样本，把闸门恢复成可用状态。
2. **`body` 8 篇差异**未定位到具体提交。若是实体链/vertical 合并引入，需 Integrator 判定
   是可接受漂移还是回归。
3. **主库 `out/` 那 15 篇 metadata 已被 golden 重抽覆盖**（跑 golden 的固有行为，
   每次跑前覆盖 `_metadata_pre_golden.json`）。现在它们是新口径+本补丁的结果，
   与其余 1607 篇（旧口径）不一致。全库重跑前要有心理准备，或先统一重跑。
4. 本次未跑真实 LLM；`ner_lite.py` / `pipeline.py` / `AGENTS.md` / coordination 脚本未改；
   `out/` 只有 golden 那 15 篇被动过。

## 审计信息

- 模型：本任务全程未调用任何模型（纯静态判定 + 单测）。生产对应模型
  `zjlab-maas / DeepSeek-V4.1-Flash`（仅记录，未使用）。
- 工具：WorkBuddy（agent），Python 3.11.9（`C:\Users\zj\AppData\Local\Programs\Python\Python311\python.exe`）
- 分支：`agent/workbuddy/T-20261126-TITLE-CONTACT`，base `29ad9de`，提交 `4ff01d1`
