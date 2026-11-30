# 同事压缩包 `multidoc-ocr-compare-share.zip` 评估报告

- 评估时间：2026-11-30 14:40–15:05（Asia/Shanghai）
- 评估对象：`D:\处理工具\2\multidoc-ocr-compare-main\multidoc-ocr-compare-share.zip`（648,299 字节，119 个文件，单根目录 `multidoc-ocr-compare/`）
- 对照基线：`main` @ `130d847`（2026-11-30）
- 解压位置：`_tmp_extract/multidoc-ocr-compare/`（未改动仓库任何文件）

---

## 结论（一句话）

**有值得用的东西，但不是「整包升级」——这份包是「11-19～11-23 旧基线 + 同事的日文分词/评测改造」，只应挑模块做三方合并；其中 `metapy/ja_tokenize.py` 重写已实测可安全替换，是明确收益项。**

---

## 一、先定位：这个包到底是什么

拿包内文件的 blob 去比对主库历史，**没有任何一个提交能对上全部 119 个文件**（最高 46/119），说明它不是某个提交的快照。继续验证年代：

| 证据 | 主库 main | 压缩包 | 判定 |
| --- | --- | --- | --- |
| `metapy/issue.py` 的「第113巻 第 2 号」页脚规则、`第N・N号`合期、IEICE `VOL.E105–B` 等（注释标 2026-11-30） | 有 | **无** | 包早于 11-30 |
| `workspaces.py` 的 `resolve_ws_root()`（2026-11-26 移植） | 有 | **无** | 包早于 11-26 |
| 引用 `2026-11-30` 的 .py 文件数 | 9 | **0** | — |
| 引用 `2026-11-26..29` 的 .py 文件数 | 27 | **0** | — |

**结论：包基线约在 2026-11-19～11-23，不含主库 11-26～11-30 的全部修复。**

因此那 69 个「有差异」的共享文件，绝大多数是**旧版本**，而不是「改良」。这是本次评估最重要的前提——直接覆盖会回退主库近一周的修复（日语医学页眉卷期、工作区根解析、NDL 渠道等）。

同时，包内确实有主库完全没有的东西（19 个新文件），以及部分文件在旧基线之上**又叠加了同事的新代码**（如 `ja_search.py` 仍有 +203 行主库没有的内容）。

---

## 二、内容与改动点清单

### 2.1 文件层面总览（字节级比对）

| 类别 | 数量 | 说明 |
| --- | --- | --- |
| 与主库逐字节相同 | 30 | 未受影响的模块 |
| 内容不同 | 69 | 其中主体是旧版本；少数叠加了同事新增代码 |
| 仅换行符差异 | 1 | 无需处理 |
| **主库没有的新文件** | **19** | 本次真正的增量 |

主库 632 个受控文件中有 532 个不在包内（`coordination/**`、`.worktrees/**`、`out/`、`uploads/`、样本、部分 `tools/`），属于「share 导出」的正常裁剪。

### 2.2 新文件清单（19 个，真正的增量）

| 文件 | 规模 | 定位（含关键位置） |
| --- | --- | --- |
| `metapy/ja_tokenize.py`（重写，非新增文件） | 14,203 B / 345 行 / 22 个函数 | `configure()`、`diagnostics()`、`_chunk_spans()`、`_aligned()`、`_token()`；主库同名文件只有 12 个函数 |
| `metapy/ja_matching.py` | 3,524 B | `normalize_for_match()`、`content_terms()`：只造比较键，不改原文/偏移 |
| `metapy/reading_order.py` | 2,862 B | `column_boundary()`、`order_units()`：横向阅读序的单一真源 |
| `run_state.py` | 28,288 B / 704 行 | `DocBusy`、`document_lock()`、`read_lock_info()`、`write_stage()`：文档锁 + 缓存身份 + 阶段新鲜度 |
| `eval/tokenize_eval.py` | 7,719 B | 带标注的分词边界 P/R/F1、偏移对齐率 |
| `eval/run_manifest.py` | 8,592 B | 源码哈希、Git 版本/脏状态、环境、PDF 哈希；凭据脱敏 |
| `eval/benchmark.py`、`eval/downstream_eval.py`、`eval/field_exact.py` | 5.6–7.1 KB 各 | 基准/下游/字段精确率评测 |
| `eval/token_gold.example.jsonl`、`downstream_gold.example.jsonl` | 小 | 标注格式样例 |
| `test_ja_tokenize.py`、`test_ja_evaluation.py`、`test_japanese_pipeline.py` | 7.6/13.0/15.1 KB | 17 + 30 项契约测试 |
| `test_run_state.py`、`test_metadata_entry.py`、`test_ner_semantics.py`、`test_workbench_preferences.py` | 1.1–17.4 KB | 基础设施测试 |
| `requirements.lock.txt`、`requirements-ja-fallback.txt` | 小 | 固定版本清单 |
| `日文分词器/首轮实施报告.md` | 7.2 KB | 同事自述的范围与数字声明 |

### 2.3 共享文件里值得单独看的改动点（旧基线之上叠加的新代码）

| 文件 | 差异 | 改动点 |
| --- | --- | --- |
| `metapy/ja_search.py` | +203 / −56 | 引入 `diagnostics()`、`tokenize()`；检索命中用原始 surface 做片段 |
| `metapy/ja_keywords.py` | +2 / −13 | 走降级判定，避免正则产出伪关键词 |
| `pipeline.py` | +324 / −187 | 第 60、97 行起接入 `run_state`：渲染清单校验、PDF sha256、阶段新鲜度 |
| `metadata.py` | +44 / −4 | 入口参数与后端配置 |
| `webapp.py`、`workbench_state.py`、`local_task_window.py`、`viewer.py` | 大 | **未逐一判定**（同时含旧基线回退与新增，必须三方 diff） |

---

## 三、逐项实测结果与证据

> 环境：主库 `.venv`（Python **3.11.9**）+ SudachiPy 0.7.0 + sudachidict_core 20261015；Janome 0.5.2 装在隔离目录 `_tmp_extract/lab/site`（**未改动 `.venv`**）。
> 所有测试都在 `_tmp_extract/` 内进行，未写 `out/`、`uploads/`，未改仓库文件。

### 3.1 分词器：契约与缺陷（实测，非读码）

| 测试项 | 主库现版 | 改造版 | 结论 |
| --- | --- | --- | --- |
| 「文献」×5000 的词频 | 5000 | 5000 | **同事报告称「9000→5000」未复现**；同一输入两版都是 5000 |
| 12,000 个补充平面字符 `content_words()` | **RecursionError** | `[]`，85 ms | 主库缺陷确认（`_chunks` 按 12000 **字符**切块、判据却是 40000 **字节** → 无限递归） |
| 单段 30,000 汉字（90,000 字节）`tokenize()` | **SudachiError: Input is too long (max 49149)** | 30,000 token，4 处 `boundary_forced` | 主库 `tokenize()` 无长度保护，超限直接抛错 |
| Janome 路径的 `start/end` | **全部为 `null`** | 整数区间，且 `_aligned()` 强校验 | 主库缺陷确认 |
| `"  前後空白  あり  "` 的原文还原 | `"".join(surface)` **≠ 原文**（首尾空格丢失） | **完全等于原文** | 主库缺陷确认 |
| 纯正则降级下 `content_words()` | `["本稿では日本語の文献を処理する手法を提案する", "文献の処理は重要である"]` | `[]` | 主库把**整句当名词**，直接污染关键词与引文消歧 |
| 纯正则降级下 `extract_keywords(meta)` | 3 条整句当关键词 | `[]` + `RuntimeWarning` 标 DEGRADED | 语义差异见 §5 |
| `diagnostics()` | 不存在 | 完整证据链（backend、requested、dictionary、包版本、errors、max_input_bytes） | 可审计性提升 |

### 3.2 同事自带测试套件（在解压树内跑）

| 套件 | 结果 |
| --- | --- |
| `test_ja_tokenize` | 16 项：13 通过；3 跳过（首次因我 `PYTHONPATH` 拼错，修正后 Janome 契约测试通过） |
| `test_ja_tokenize` + `test_ja_evaluation` + `test_japanese_pipeline` | **47 项全部通过**，1.58 s |
| `test_metadata_entry` | 14 项通过 |
| `test_ner_semantics` | 4 项通过 |
| `test_run_state` | 9 项中 **2 项失败**（见下） |
| `eval/vertical_eval.py --selfcheck` | PASS |

`test_run_state` 的两个失败：

1. `test_lock_is_nested_for_owner_and_busy_for_other_threads`：`read_lock_info()` 返回 `None`，测试却按 dict 取值 → **交付快照内 API 与测试自相矛盾**（单独跑同样失败，非并发干扰）。
2. `test_lock_is_exclusive_across_processes`：`PermissionError: [WinError 5] 拒绝访问`。本机存在工作区权限异常（本次已修复一处 ACL），**不排除是环境导致**，不下「代码缺陷」的判定。

### 3.3 替换兼容性：主库调用方 + 新分词器（关键）

用主库现有的 `ja_keywords.py` / `cite_resolve.py` / `ja_search.py`（不动），只换分词器，做 2×2 矩阵：

| 组合 | `ja_keywords._selftest` | `cite_resolve._selftest` | `ja_search._selftest` | `ensure_keywords()` |
| --- | --- | --- | --- | --- |
| 新分词器 + Sudachi | PASS | PASS | PASS | 通过 |
| 新分词器 + Janome | PASS | PASS | PASS | 通过 |
| 主库分词器 + Sudachi | PASS | PASS | PASS | 通过 |
| 主库分词器 + Janome | PASS | PASS | PASS | 通过 |

**四个组合全绿 → `ja_tokenize.py` 可单独替换，现有调用方无需同步改动。**

### 3.4 未实测的项目（诚实标注）

| 项目 | 原因 |
| --- | --- |
| `webapp.py` / `gui.py` / `viewer.py` / `local_task_window.py` | 需起服务、按 AGENTS.md 与 `_server.lock` 协调；且这些文件同时含旧基线回退，先做三方 diff 更有意义 |
| 端到端 OCR 管线（`pipeline.py` + 真实 PDF） | 需 OCR 服务与写 `out/`，会与 WorkBuddy 抢写；本轮不做 |
| `eval/benchmark.py` 真实语料 | 需要 PDF 与已复核标注；包内只有 example |

---

## 四、值得采用的点（按优先级）

### P0：`metapy/ja_tokenize.py` 整体替换 —— 强烈建议

- **收益**：修掉 3 个已实证缺陷（补充平面字符递归崩溃、超长段抛错、Janome 偏移全 `null`、首尾空白丢失），把「静默给出错误结果」改成「偏移契约不符立即报错」，并让正则降级不再伪造语义词。
- **代价**：单文件替换 + 新增 `test_ja_tokenize.py`（7.6 KB）。**已实测四个组合全绿，现有调用方零改动。**
- **风险**：
  1. 纯正则环境（既无 Sudachi 也无 Janome）下，`content_words()` 从「整句伪词」变成 `[]` → 关键词变空。这是**语义取舍**，若产品要求关键词非空，需在 UI 侧显示「已降级、无关键词」而不是静默空。
  2. `tokenize()` 在所有后端都失败时抛 `TokenizerUnavailable`（主库永远回退正则）。`ja_keywords`/`cite_resolve`/`ja_search` 未捕获该异常——实测未触发，但建议在三个调用点补 `except TokenizerUnavailable`。
  3. `mode` 现在强校验 A/B/C 并 `upper()`，非字符串入参会 `ValueError`。扫描主库调用点均为常量 `"C"`，安全。
- **落法**：`agent/deepseek/main` 切任务分支，按 AGENTS.md 领 `T-20261130-*`，只改 `metapy/ja_tokenize.py` + 新增测试；**不要**连带替换 `ja_keywords.py`/`ja_search.py`（那两份含旧基线回退）。

### P1：`metapy/ja_matching.py` + `metapy/reading_order.py` —— 建议评估后采用

- **收益**：`reading_order` 把「横向阅读序」抽成单一真源，正好对上 `merge_out.py` 与 `layout_ja.py` 各自实现一份的重复；`ja_matching` 统一比较键，避免各处自己 `casefold`。
- **代价**：需要把 `merge_out.py`（DeepSeek owner）/`layout_ja.py`（WorkBuddy owner）的调用改过来 → **跨 owner 改动，必须开 task 协调**。
- **风险**：阅读序改动会直接影响版面结果，需用 `52_230725`、`40_10569` 等日文样本抽检（与 `unify.py` 同级别的验收要求）。

### P2：评测工具（`eval/tokenize_eval.py`、`run_manifest.py`、`field_exact.py`）—— 建议吸收

- **收益**：`run_manifest` 的「源码哈希 + Git 脏状态 + PDF 哈希 + 凭据脱敏」正好补上主库评测缺的可复现性；`tokenize_eval` 的「未复核标注默认拒跑」是防止自欺的关键闸门。
- **代价**：新增 `eval/` 文件，不侵入主流程。
- **风险**：`run_manifest.py` 第 19 行 `from coordination._util import get_git` —— 依赖 `coordination/` 内部模块，而 share 导出通常不带 `coordination/`。主库有该文件，能跑；但这是耦合，建议改成 `os.environ["GIT_EXE"]` 或 `shutil.which`。

### P3：`run_state.py`（文档锁 + 阶段新鲜度）—— 先修再用

- **收益**：主库现在的并发保护靠 `_server.lock` 与人工协调；`run_state` 提供按文档的排他锁、缓存身份（PDF sha256）、阶段新鲜度，能防「拿旧产物算新结果」。
- **代价 / 风险**：704 行新基础设施 + 要改 `pipeline.py` 接入（包内已接，主库没有）。自带测试 **2/9 失败**，其中 `read_lock_info()` 与测试契约不一致是硬伤；且 Windows 下 `msvcrt.locking` 在本机出现 `WinError 5`，平台适配需复测。
- **结论**：不急于采用；如果要，先在 `_tmp_extract/` 里修好那 2 项测试再谈接入。

---

## 五、不值得采用的点

| 项 | 原因 |
| --- | --- |
| **把 69 个共享文件按包内版本覆盖** | 包基线早于 11-26，会回退主库：日语医学页眉 `第113巻 第 2 号`、合期 `第1・2号`、IEICE `VOL.E105–B`、英文「卷, 页」边界、`workspaces.resolve_ws_root()` 等全部丢失。这是**最危险的操作**。 |
| **`requirements.lock.txt` 直接采用** | 锁定 Python 3.12.14 / pypdfium2 5.13.0 / Pillow 13.0.0，本机 `.venv` 是 3.11.9；且同事报告用的是 `.venv/bin/python`（Linux/macOS 路径），平台不一致。要采用必须先确认目标运行时。 |
| **同事报告的「Sudachi 9000→5000 / Janome 9000→5000」** | **未复现**：同一输入（`"文献"*5000`）两版均返回 5000。该数字可能来自另一种输入构造（例如带空白/重复词拼接），但报告没给可复现脚本，**不能作为收益依据**。 |
| **`run_state.py` 直接接入 pipeline** | 自带测试 2/9 失败（API 契约不一致 + Windows 权限），且需要改主编排；在修好并跨平台验证前不接。 |
| **包内的 `channels.json`** | 与主库有 3 增 9 删差异，且主库此文件是「只有 Integrator 能改」的共享文件。已核查**无凭据**（token 为空、密钥走 `KCI_LLM_KEY`/`KCI_ZJLAB_KEY` 环境变量），但内容口径以主库为准。 |
| **`日文分词器/首轮实施报告.md` 当作事实** | 其中「127 项 97 通过」等数字无法复现（其测试环境与本机不同）；本报告只采信实测。 |

---

## 六、建议的下一步

1. **立刻可做（低风险、已实测）**：把 `metapy/ja_tokenize.py` + `test_ja_tokenize.py` 作为独立 task 合入。
   - 开 `T-20261130-JATOKENIZE-REWRITE`，`--files metapy/ja_tokenize.py,test_ja_tokenize.py`
   - 加锁 → 只替换这两个文件 → 跑 `python -m unittest test_ja_tokenize test_pipeline` + `ner_lite.selfcheck()`
   - 验收补一条：`content_words()` 在纯正则下返回 `[]`，需同步确认 `webapp` 的关键词字段是「空」还是「已降级」的展示口径

2. **本周内**：把「旧基线 + 同事新增」的文件做三方 diff，而不是猜。
   - 用 blob 匹配定出基线提交（包内 `issue.py` 精确匹配 `6a730ca4`、`common.py` 匹配 `e417c995`、`front.py` 匹配 `fa827b56`），取这些提交的公共最新点作为 `BASE`
   - `git diff $BASE -- metapy/ja_search.py` = 同事改动；`git diff $BASE main -- metapy/ja_search.py` = 主库改动；只看两边都动过的 hunk
   - 优先看 `ja_search.py`、`metapy/__init__.py`、`metadata.py`（小巧、与分词器配套）

3. **需要协调的**：`reading_order.py` 落地要同时改 `merge_out.py`（DeepSeek）与 `layout_ja.py`（WorkBuddy），按 AGENTS.md 开跨 owner 的 task，验收用 `52_230725`、`40_10569` 抽检。

4. **不建议做**：整包 `git apply`/覆盖、直接跑包内 `pipeline.py`（会写 `out/` 且带旧基线）、把包内 `requirements.lock.txt` 套到现有 `.venv`。

5. **清理**：确认无需回看后删除临时目录
   ```powershell
   Remove-Item 'D:\处理工具\2\multidoc-ocr-compare-main\_tmp_extract' -Recurse -Force
   ```
   （`_tmp_extract/` 内含解压树、`lab/probe1..5.py`、`lab/site`（Janome）、两个影子包、`_diff.txt`）

---

## 附录：本次评估做了什么

- **修复了命令执行**：会话开始 pwsh 因 `windows-acl workspace grant failed (Win32 5)` 无法启动。经你确认后跑了诊断修复，给 `D:\处理工具\2\multidoc-ocr-compare-main` 补了当前账号的完全控制（`writeOwner: false → true`，已验证）。备份与回滚命令在 `D:\处理工具\2\_sandbox_acl_report\`：
  ```powershell
  pwsh -NoProfile -File 'D:\处理工具\2\_sandbox_acl_report\acl-backup-68dc90a293964609bbae57a013e3b5ec.json.ps1' -Path 'D:\处理工具\2\multidoc-ocr-compare-main' -AllowRoot 'D:\处理工具\2\multidoc-ocr-compare-main' -Restore 'D:\处理工具\2\_sandbox_acl_report\acl-backup-68dc90a293964609bbae57a013e3b5ec.json'
  ```
- **未做**：未修改仓库任何受控文件；未进入 `.worktrees/workbuddy`；未运行会写 `out/`/`uploads/` 的脚本；未安装任何包到 `.venv`（Janome 装在隔离目录）。

---

## 附录二：合入后的真实产物回归（2026-11-30 15:35）

用主库 `out/` 下 **1131 篇已有产物**（34.1 万个字符串）对比「合并前分词器 vs 合并后分词器」，
两边均使用 Sudachi，仅读 `metadata.json`，不写任何产物。

### 关键词（`ja_keywords.extract_keywords`，top 8）

| 情形 | 文档数 | 占比 |
| --- | --- | --- |
| 完全一致 | 1049 | 92.8% |
| 集合相同、仅顺序不同 | 32 | 2.8% |
| 集合不同（尾部换词） | 50 | 4.4% |
| 从「有」变「空」或反之 | **0** | 0% |

### 引文解析（`cite_resolve.resolve_citations`）

`total`/`unresolved`/`ambiguous`/`spans` 四项 **1131 篇全部相同，0 处变化**。

### 过程中发现的合并回归（已修）

首轮对比时新版本**中途降级为 regex**，追查得：SudachiPy 对部分日文会产出**零宽 token**
（`begin()==end()`、`surface()` 为空），被新 `_aligned()` 判为契约违约并抛错；`auto` 模式下
整进程随即永久降级，regex 的 `content_words()` 返回 `[]`，导致**该文档及之后所有文档关键词全丢**。

- 命中面：**38 / 1131（3.4%）**，最小案例仅 138 字符（`00184_jalps_49_1_49_59` 偏移 134）
- 修复：`_tokenize_sudachi()` 丢弃零宽 token、`_aligned()` 容忍零宽行 + 新增回归测试
- 修后重扫：**1131 篇 0 失败**
- 提交：`d320a8b`（`T-20261130-JATOKENIZE-ZW`）

### 结论

在「已装 Sudachi」的正常路径上，本次合并对关键词与引文**没有可测量的提升**：92.8% 完全一致，
4.4% 是尾部一词替换（同分词器不同计数导致，无优劣方向），引文 0 变化。收益集中在**边缘情形**
（不再崩溃/不再整句伪关键词），而不是准确率。这一点与同事报告「本轮不报告字段准确率」一致。

---

## 附录三：30 篇端到端重跑（2026-11-30 16:40）

真实产物、真实代码路径，不重跑 OCR：把 30 篇的 JSON 输入复制到隔离目录，清掉
`keywords_auto`/`citation_spans`，再跑 `metapy.normalize_meta`（分词器唯一介入的阶段），
同一份输入分别用**旧分词器**（blob `774f440`）和**新分词器**（当前 `main`）各跑一遍。

样本构成（30 篇）：10 篇曾触发零宽 token 的高风险文档、10 篇长正文文档、10 篇对照。

### 新旧分词器之间的差异（可归因于本次合并）

| 指标 | 结果 |
| --- | --- |
| `keywords_auto` 变化 | **8 / 30（26.7%）**：3 篇仅排序不同，5 篇换 1–2 个词 |
| 变成空 / 从空变有 | **0 / 0** |
| `citation_spans` + `citation_resolve` | **0 / 30 变化** |
| 其他所有字段（题名/作者/机构/刊/年/卷/期/页/摘要/参考文献） | **0 处变化** |

### 与线上现有产物的差异（既有漂移，与本次合并无关）

| 指标 | 新分词器重跑 vs 现有产物 | 旧分词器重跑 vs 现有产物 |
| --- | --- | --- |
| `keywords_auto` 变化 | 21 / 30 | **21 / 30** |
| `citation_resolve` 变化 | 13 / 30 | **13 / 30** |

两列完全相同 → 这些差异来自**代码在产物生成之后又演进了**（11-26 起的关键词主项口径、
引用解析规则等），不是本次分词器替换造成的。

### 副作用发现

线上 `out/` 里的元数据相对当前代码**已有明显漂移**：重跑一遍，70% 的文档自动关键词会变、
43% 的文档引文解析会变——这与分词器无关。若要刷新存量产物的关键词/引文，需要另立一次
批量重跑任务，并先把口径与金标对齐，否则无法区分「刷新的收益」和「漂移」。


