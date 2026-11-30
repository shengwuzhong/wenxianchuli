# Review — T-20261130-JNAME-STACK（request_changes，不建议合并）

- 分支：`agent/workbuddy/T-20261126-BODY-GOLDEN` @ `2a1a836`
- 本次范围：`da130cb..2a1a836`（新增 5 个提交）
  - `b5c6a00` ISSUE-KANJI ｜ `28fb225` JNAME-GUARD ｜ `e43024b` JSTAGE-DICT ｜ `6e83ce2` JSTAGE-FILL ｜ `2a1a836` JNAME-RESIDUE
- 前 8 个提交（`4ff01d1..da130cb`）已由 `T-20261130-AFFIL-INTEG` 合入 main，本次不重复审
- 对照基线：`main` @ `9e21d51`
- 结论：**Request changes**。核心规则方向正确、闸门全绿，但**合并面有 4 处冲突、流程面一个任务都过不了 merge_check、并有 1 处已落盘的数据不一致**。修完再审。

## 一、我实际跑了什么（不是转述 WorkBuddy 的结论）

| 项 | 命令 | 结果 |
| --- | --- | --- |
| 全量单测 | `python -m unittest discover -p "test_*.py"` | Ran 289 — OK（skipped 30） |
| issue 专项 | `python -m unittest test_issue_header_year -v` | Ran 41 — OK |
| golden | `python golden.py run --ws main` | ✓15 ≠0 ✗0（复跑确认，非引用） |
| 编译 | `python -m compileall -q metapy tools …` | exit 0 |
| 实体自检 | `ner_lite.selfcheck()` | 0 |
| 合并预演 | `git merge-tree --write-tree main 2a1a836` | exit 1，4 处冲突 |
| 数据面 | 扫 `out/` + `zones/zone_b/out/` 的 metadata | 见下文 |

> 注：`golden.py run` 会重写这 15 篇的 `out/*/metadata.json`（生成物，已在 `.gitignore` 内），这是闸门本身的行为。

## 二、问题清单

### P0-1 `coordination/eval/affil_map_audit.py` 冲突：按分支侧解决会**回退 main 上别人的修复**

- 位置：合并冲突文件之首；分支侧版本来自 `5070a75`，main 侧已被 `9e21d51` 更新。
- 证据（`git diff main 2a1a836 -- coordination/eval/affil_map_audit.py`）：分支版把两处写入的 `newline="\n"` 去掉，并删掉 `--no-write` 分支。
- 为什么是问题：main 的 `9e21d51` 加 `--no-write` 和 `newline="\n"` 正是为了解决「Windows 默认换行把工作树写脏 → `merge_check` 的 clean-tree 闸门自锁」，`T-20261130-AFFIL-INTEG` 的 review 已把它记为"顺带修掉的真缺陷"。这条冲突若接受分支侧，等于把已修好的缺陷带回来。
- 建议：解决冲突时**整文件取 main 版**（ours），不要 cherry-pick 分支侧该文件；rebase 后确认 `--no-write` 与 `newline="\n"` 仍在。

### P0-2 分支基线错了：实际 merge-base `29ad9de`，落后 main 21 个提交

- 位置：全分支。`5` 个提交的 message 都写 `Base: 2becf60`，但 `git merge-base main 2a1a836` = `29ad9de`；`2becf60` 并不在分支历史里。
- 为什么是问题：
  1. 审计链断——按 commit message 无法复现分支起点；
  2. `merge_check.py` 用 `git diff --name-only base...HEAD`，在当前基线上会列出 **35 个文件**（其中 `metapy/common.py`、`entity.py`、`front.py`、`qc.py`、`viewer.py`、`test_affil_map.py`、`test_ner_p2.py` 等与 main 内容完全相同，属于 3-dot 基底差异），任何单任务的 `allowed_files` 都必然报越界；
  3. 真正的代码增量其实只有 11 个文件、+18,680 行（其中 16,930 行是字典数据），被 35 个文件的假象淹没。
- 建议：先 `git rebase main`（或用独立集成分支 cherry-pick `da130cb..2a1a836`，沿用 AFFIL-INTEG 的做法，避免重写 WorkBuddy 常驻分支的 SHA），rebase 后再跑闸门；commit message 的 `Base:` 改成实际基点。

### P0-3 流程面：5 个任务一个都过不了 `merge_check`

- 位置：`coordination/tasks/T-20261130-{ISSUE-KANJI,JNAME-GUARD,JSTAGE-DICT,JSTAGE-FILL,JNAME-RESIDUE}.json`、`coordination/reviews/`。
- 证据：
  - 5 个任务都没有 `reviews/<task>.json`。实跑 `merge_check.py T-20261130-JNAME-RESIDUE --base main --no-tests` → `exit 2, review not found`；
  - `JSTAGE-DICT`、`JSTAGE-FILL` 状态仍是 `claimed`（代码却已提交），闸门第一关就挡；
  - 5 个任务的 `branch` 字段写着 `agent/workbuddy/T-20261130-*`，这些分支**不存在**，实际全部堆在 `T-20261126-BODY-GOLDEN` 上，而该任务是 11-26 的、已随 AFFIL-INTEG 合过；
  - 任务/评审/backup 记录都还是未跟踪文件（`git status` 里 `?? coordination/tasks/T-20261130-*`）。
- 建议：要么给 5 个任务各补 review 并改 `branch`/`status`；要么（更贴合现状）立一个集成任务（如 `T-20261130-JNAME-INTEG`，owner deepseek），用 5 任务 `allowed_files` 的**并集**承载整体闸门——这正是 AFFIL-INTEG 用过的办法，且其 review 里已经写明"建议后续把 merge_check 基准改为分支上全部任务白名单并集"。

### P0-4 越界文件：两个任务改了 `allowed_files` 之外的东西

- 位置与证据：
  - `2a1a836`（JNAME-RESIDUE，allowed 只有 `metapy/issue.py`、`test_issue_header_year.py`、`golden/main/`）新增了 `tools/jname_diag.py`、`tools/jname_impact.py`、`tools/jname_rerun.py`，还改了 `tools/jstage_backfill.py`（+15/-3）；
  - `e43024b`（JSTAGE-DICT，allowed 只有 `metapy/data/`、`tools/jstage_dict.py`）新增了 `tools/jstage_dict_check.py`。
- 为什么是问题：`merge_check` 的 `allowed_files` 是硬闸门；这也让"这个工具归谁维护"说不清（`tools/**` 在 AGENTS.md 里是 Integrator 范围）。
- 建议：把 4 个工具补进对应任务的 `allowed_files`（或单开一个"工具"任务），在 handoff 里补归属说明；不要靠集成任务白名单"顺带放行"。

### P0-5 数据一致性：`quality_flags` 与 `quality.flags` 在 25 篇里不一致

- 位置：`tools/jname_rerun.py:72-113` `_merge_journal_only()`，关键在 `81-91` 行：
  - 循环里 `quality`、`quality_flags` 都在 `ALLOW` 内被跳过（保留 normalize 的新值）；
  - 随后只用**备份 + 新值**重算了顶层 `after["quality_flags"]`（第 91 行），**没有同步回写 `after["quality"]["flags"]`**。
- 证据（实测，非推测）：
  - 扫全库 1059 篇，`quality_flags != quality.flags` 共 **25 篇**；
  - 与 `coordination/tasks/T-20261130-JNAME-RESIDUE/rerun_detail.csv` 的 70 篇 `status=ok` 清单求交：**交集 25/25，清单外 0 篇**；
  - 典型：`00108_jie_97_7_97_171` 顶层有 `authors_from_raw`，`quality.flags` 没有；`00095_scej_…` 顶层有 `title_repaired`，`quality.flags` 没有。
- 为什么是问题：同一份 metadata 里两个"质检结论"互相矛盾。下游（GUI 筛选、审计脚本）读哪个都可能，读法不同结论就不同；而这正是该工具自己声称"只留刊名与质检结论"的破口。
- 对比：`tools/jstage_backfill.py:103-105` 是正确写法（`q["flags"] = sorted(flags)` 一起写回），说明 jname_rerun 是漏了。
- 建议：`_merge_journal_only` 里同步 `after["quality"]["flags"] = after["quality_flags"]`；然后对 25 篇重跑一次（或按备份回滚后重跑该批），确认全库 0 处不一致。**这条不修，数据面过不了。**

### P1-6 golden "rebase" 混入无关漂移，且丢了上一轮 rebase 的审计标记

- 位置：`golden/main/00170_…json`、`00619_…json`（`b5c6a00`）、`00580_…json`（`6e83ce2`）。
- 现象（`git diff main 2a1a836`）：
  - 三篇都被整篇重生成：新增 `body`（00170 约 8KB）、`normalized_body`、`funding`、`software`、`datasets`；
  - 00170 的 `abstract.confidence.source` 从 `abstract_en` 变成 `source_lang_en`、`fallback` 由 `true` 变 `false`（**值 1363 字完全相同**，只是出处标注变了，与 issue.py 无关）；
  - 三篇都丢掉了 `rebased_at` / `rebased_note`（`T-20261126-GOLDEN-REBASE` 的痕迹）。
- 已核实不算回归：`keywords` 三篇仍是 `null`，main 上"keywords 不参与比对"的决定**没有**被回退；`journal/volume/issue` 的改动方向正确（00170 56/3、00619 87/12、00580→物語研究）。
- 为什么仍是问题：commit 说明只写"golden rebase 2 篇，差异均经文件名与页眉佐证"，但这些差异里有一大半不能由文件名/页眉佐证；`golden.py` 只比值不比出处（其 docstring 明说），所以"golden 15/15"对这些漂移完全没有约束力，属于"用新代码重冻结、再拿它证明新代码"的自证。
- 建议：把 golden 变更拆成两个提交——① 只改 `journal/volume/issue` 三项；② 单独的"golden schema 同步"（body/funding/abstract 出处），并在 note 里写清来源；`rebased_at/rebased_note` 不要丢。

### P1-7 16,930 行数据字典的来源证据没入库

- 位置：`metapy/data/jstage_journals.json`（465KB，2116 条）；`tools/jstage_dict.py:271-283` 的 `manifest.json` + `fetch_log.jsonl` 落在 `coordination/tasks/T-20261130-JSTAGE-DICT/`。
- 现象：字典每条只有 `fetched` 时间戳；sha256、请求数、未解析清单都在 manifest 里，而**这些记录现在还是未跟踪文件**，不会随分支进 main。
- 为什么是问题：数据是外部抓来的（J-STAGE Web API），没有入库的 provenance（抓取脚本版本、时间、sha256、API 条款依据），以后无法证明这份表对应哪次抓取，也无法复现。
- 建议：把 `manifest.json` 一并提交（或写 `metapy/data/README.md` 记来源 URL、抓取日期、sha256、条数、缺失代码数），并在 review/merge 记录中引用。

### P1-8 回刷顺序导致"合并后代码"与"当前 out/"对不上

- 现象（实测）：全库 1835 篇，`journal` 为空 127 篇；其中 **15 篇**的刊代码在字典里可解析（如 `00560_jspehss`→日本体育学会大会予稿集、`02252_naika1913`→日本内科学会雑誌、`02277_jjspm`→粉体および粉末冶金…）。
- 原因推断：`JSTAGE-FILL` 的回刷跑在 `JNAME-RESIDUE` 收紧闸门**之前**；后者把这些假值判否转空后，没有第二次兜底。
- 为什么是问题：合并后按新代码重跑，这 15 篇会被填上，说明当前 `out/` 不是"合并后代码的产物"；`JSTAGE-FILL` 声称的"111 篇空刊名/93.9% 覆盖"也对不上（现 127 篇 / 93.1%）。
- 建议：合并后补跑一次 `tools/jstage_backfill.py --apply`（带备份与副作用校验），再出一次一致口径的覆盖率；handoff 里把"111/93.9%"更新成最终值。

### P1-9 新规则没限定行类型，正文里的「第N巻」也能投票

- 位置：`metapy/issue.py:470-481`（`_JP_VOL_KANJI` / `_JP_ISSUE_KANJI` / `_JP_ISSUE_RANGE` 的投票），位于 `extract()` 主循环内。
- 现象：该循环对 `source` 里所有行生效，只按"折叠后长度 >130 跳过"过滤；`kind`（header/footer/text）只被 `_header_year` 用到。日文正文里"『万葉集』第2巻"这类短句会进卷票。
- 为什么是问题：新增的 `第N巻/第N号` 比原 `_JP_GO` 的「N号」更容易在正文出现；一旦某页正文出现"第2巻"，会和页脚真卷号抢票。现阶段多数篇有 2-3 页页脚能压住，但页数少、页脚缺的篇会翻车。
- 建议：给 `_JP_VOL_KANJI` 加 `kind in ("header","footer")` 的门（或与"同行有刊名/年"共现才收）；至少补一条 `kind="text"` 的反例测试。

### P1-10 `jname_rerun.py` 没有副作用守卫（P0-5 没被自己发现的原因）

- 位置：`tools/jname_rerun.py:155-175`。
- 现象：只写 csv，不做"改动字段是否都在 ALLOW 内"的校验，也没有自动回滚（`jstage_backfill.py:199-209` 有）。
- 建议：照搬 `jstage_backfill` 的 `_diff` + `extra` 守卫；不一致就整篇回滚并记 `side_effect`。这正是 P0-5 这类问题该被工具自己抓出来的地方。

### P1-11 测试缺口：handoff 点名的两个最危险过切案例没有回归测试

- 位置：`test_issue_header_year.py`。
- 现象：handoff"关键教训 5"写了 `Number 2, 2020` 的 `2, 2020`、`〔'07－3.16,17,宇都宮市〕` 的 `16,17` 会被「卷, 页」误命中，`_BOUNDARY` 注释也引了 00665/02208 实证——但测试只覆盖正例（`Biol. Pharm. Bull. 43, 1481–1489` 等），**没有这两条反例**。英文侧闸门对 `… Annual Meeting …` 这类合法刊名会不会误杀，也无反例。
- 建议：补 3 条断言（两条过切反例 + 一条英文侧闸门反例）。没有反例的规则，下一次调参很可能悄悄改回去。

### P2-12 宽判据"宁可留空"的误杀面

- 位置：`metapy/issue.py:194` `re.compile(u"^.{0,20}[】〕]")` 等。
- 现象：任何前 20 字含 `】/〕` 的候选直接判否；`日目|Day\s*\d`（`:172`）也是裸 search。
- 影响：已有 3 篇官名退化为页眉缩写、3 篇假值转空（handoff 承认）。属可接受取舍，但建议给这类闸门加"仅当行内没有刊名关键词"的二段判据，降低误杀。

### P2-13 兜底填的 `journal` 缺 `normalized` / `normalized_map`

- 位置：`metapy/doc_quality.py:911-923`。
- 现象：`jstage_code` 来源的 journal 只有 `value/confidence/fallback`（实扫 790 篇全为此形状），而 regex 路径的 journal 带 `normalized` 与 `normalized_map`。
- 影响：目前没找到消费方依赖（grep 无命中），但字段形状分裂，未来做字段级 diff / 归一化回填时会踩。
- 建议：要么补齐 `normalized`，要么在字段注释里写明"兜底值无原文映射"。

### P2-14 `jstage_code()` 只凭目录名第二段形似代码

- 位置：`metapy/doc_quality.py:584-592`（`jstage_code()`，代码形判据在 `:561` 的 `_JCODE`）。
- 现象：任何 `<seq>_<形似代码>_…` 的目录都会被当 J-STAGE 篇处理；非 J-STAGE 语料若第二段恰好撞上真实刊代码，会填错刊名（低概率，但一旦发生是"权威错值"）。
- 建议：填之前做一次轻校验（如 ISSN 与首页信息比对，或要求代码在字典内且至少 2 段匹配）；或在文档里声明该语料约定。

### P2-15 数字口径不统一，审计时对不上

- 现象：不同提交/交接里出现 1775 / 1790 / 1809 / 1820 / 1835 篇；空刊名 874 → 111 → 127；有刊名 564 → 548。分母不同、时点不同，但都写成"全库"。
- 建议：handoff 里固定写"分母 + 时点 + 统计脚本"，或直接贴一次统计命令的输出。

### P2-16 小问题

- `tools/jstage_dict.py:268`、`tools/jstage_backfill.py:226`：`hashlib.sha256(open(...))` 未关闭句柄。
- `tools/jstage_backfill.py:124-127`、`tools/jstage_dict.py:194-195`：默认 `--backup` / `--log-dir` 写死任务名，换个批次会串目录。
- `coordination/backups/` 的 ignore 规则是分支之后才加进 main 的：分支 HEAD 的 `.gitignore` 里**没有** `coordination/backups/*/A|B|main/`（对比 `git diff 2a1a836 main -- .gitignore`），所以 WorkBuddy 工作树现在有大量 `?? coordination/backups/T-20261130-*/A/…` 未跟踪文件，`merge_check` 的 clean-tree 闸门会直接挡（当前第一关是 review 缺失，修完就会撞上这一关）。rebase 后规则会带进来；另外 main 上 `coordination/backups/T-20261126-META-LATIN-NAME/*.json` 这类**平铺**备份仍不在 ignore 里，建议补成 `coordination/backups/**` 或至少 `coordination/backups/*/`。

## 三、做得对、建议保留的部分

- `第N巻/第N号` 与合期 `第1・2 号` 的语义拆分有清晰注释与实证编号（00023/00541/87_1-2），`_JP_GO` 守卫按"同行是否有第N巻"分流，方向正确。
- `_jname_reject` 从只判 ko 扩到 en 侧，补上了"纯拉丁假值绕过闸门"的真漏洞。
- J-STAGE 字典的抓取脚本质量高：全局 pacer、退避重试、`cdjournal` 逐字校验（挡住近似代码误配）、原子落盘、断点续传、单代码异常隔离、manifest 带 sha256——这部分不需要改。
- `jstage_backfill.py` 的"只填 journal 相关字段 + 逐字段副作用回滚 + 备份"是本批里最稳的设计，建议 `jname_rerun` 向它看齐。
- handoff 把"没做的 58 篇页眉是文章标题""3 篇官名退化"写清楚了，边界诚实。

## 四、合并建议

**不合并。** 按下面顺序整改后重审：

1. **rebase 到 main**（或按 AFFIL-INTEG 的做法切集成分支 cherry-pick `da130cb..2a1a836`），解决 4 处冲突；`affil_map_audit.py` 取 main 版；golden 三篇保留分支侧的 journal/vol/issue，但补回 `rebased_at/rebased_note`。
2. **修 P0-5**：`jname_rerun._merge_journal_only` 同步 `quality.flags`；重刷受影响 25 篇，全库复扫 0 处不一致。
3. **补流程**：立集成任务（或给 5 任务补 review/status/branch），`allowed_files` 覆盖 4 个新工具；`coordination/backups/` 加进 ignore。
4. **补测试**：P1-11 的 3 条反例；P1-9 的 `kind="text"` 反例。
5. **补 provenance**：提交 `manifest.json` 或 `metapy/data/README.md`。
6. **重跑全闸门**：`unittest discover`（应为 289+3=292）、`golden.py run`、`merge_check`（集成任务，`--base main`），并附一次统一口径的覆盖率统计。
7. **合并后**补跑 `jstage_backfill --apply`，清掉那 15 篇"代码可解析但仍为空"的篇，更新 handoff 的覆盖率数字。

第 1、2、3 条是硬阻塞；4、5 建议同批完成；6、7 是合并前后各一次的收尾。

## 五、整改进度（2026-11-30 12:28，人类授权后）

- 已建任务：`T-20261130-JNAME-INTEG`（owner deepseek：rebase/冲突/闸门/合并）、`T-20261130-JNAME-FIX`（owner workbuddy：代码与数据整改，base = INTEG@`2388a08`）。
- 集成分支：`agent/deepseek/T-20261130-JNAME-INTEG`，从 `main@9e21d51` 切出，`cherry-pick da130cb..2a1a836`（5 个提交）——**零冲突**。
  - 与预演的差异：`merge-tree` 的 4 处冲突里有 3 处来自已合入 main 的旧 8 个提交（含 `affil_map_audit.py`），只 pick 新 5 个提交后这些重叠自然消失；`affil_map_audit.py` 保持 main 版（`--no-write` 与 `newline="\n"` 都在）。
- 闸门（集成分支）：`unittest discover` **296 OK**（skipped 30）、`test_issue_header_year` 41 OK、`golden 15/15`、`compileall 0`、`ner_lite selfcheck 0`；`diff vs main` 恰为 14 个文件（11 代码/数据 + 3 golden）。
- 仍未解决：`rebased_at` / `rebased_note` 随分支提交内容丢失（`00170` / `00580` / `00619`）——归入 FIX 的 P1-6，不在 rebase 阶段做内容改写。
- 下一步：WorkBuddy 领 `T-20261130-JNAME-FIX`；修完由 Integrator 重跑 `merge_check` 并出最终 review，合并权仍在人类。
