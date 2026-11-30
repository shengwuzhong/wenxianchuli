# T-20261130-JNAME-RESIDUE 交接

**状态**：待 review ｜ 分支 `agent/workbuddy/T-20261126-BODY-GOLDEN`（未合 main）
**改动**：`metapy/issue.py` +58、`test_issue_header_year.py` +101（14 例）、`tools/` 三个新工具

## 为什么做

上一轮（T-20261130-JNAME-GUARD）把假刊名从 564 收敛到 548，但对着 J-STAGE 官方字典
（T-20261130-JSTAGE-DICT，2116 条）一核，**170 篇的值与官方名不符**。其中两类是纯脏值、
规则能修：刊名后面拖着卷期页码、以及把栏目标签/投稿日期/会期印在刊名位。

## 实测口径（1820 篇 / 1700 有刊名）

| 指标 | 改动前 | 改动后 |
|---|---|---|
| `disagree`（与官方名不符） | 170 | **133** |
| `agree`（一致） | 1112 | **1141** |
| `abbrev`（页眉缩写，合法） | 112 | **128** |
| 一致率 | 65.7% | **67.3%** |

回刷 70 篇，逐篇结论：**28 篇变成官名**、**32 篇去掉卷期页码残留**（`Biol. Pharm. Bull. 43, 1481–1489` → `Biol. Pharm. Bull`）、
4 篇未变、3 篇假值转空（畸形目录名，无刊代码可兜底）、3 篇官名退化为页眉缩写（`日本薬理学雑誌` → `日薬理誌（Folia Pharmacol. Jpn.）`，字面仍合法）。

## 根因与改法

四类形态，全部有原文佐证：

| 类 | 原文 | 旧输出 | 改法 |
|---|---|---|---|
| 卷期页码残留（24 篇） | `Biol. Pharm. Bull. 43, 1481–1489 (2020)`<br>`IEICE TRANS. COMMUN., VOL.E105–B`<br>`Steel Construction EngineeringVol.32`<br>`Tiss. Cult. Res. Commun. 23. 81–90` | 整行原样进刊名 | `_BOUNDARY` 补 5 条：`卷, 页[-页]`（须行尾，允许尾随 `(年)`）、`卷. 页-页`、`VOL.` 后可带单字母卷次、`Vol.` 与刊名紧贴、`Volume/Number/Issue` 表头 |
| 栏目标签/投稿日期（12 篇） | `Received November 22`<br>`Review Article`<br>`Cumulative Article Index of Volume 32` | 原样进刊名 | `_jname_reject` 补：`Received/Accepted/Published` 开头、`Volume N`、`Cumulative/Index of Volume` |
| 会期日付 / 纯卷号（9 篇） | `9月9日(土)` `第1体育館 8月28日`<br>`第26巻` `第64卷` `第55巻 第`<br>`毎月1回1日発行` | 原样进刊名 | 同上：日期行三形态、带「第」的纯卷号、版式词 |
| 英文侧绕过闸门（23 篇） | `J. SCHMELING AND B. O. STRATMANN KODAI MATH. J. 32`<br>`^{1} Dept. of Mat. Sci. …`<br>`ATEM'11, JSME-MMD`<br>`SCEJ 39th Autumn Meeting` | 原样进刊名 | **`_jname_reject` 原来只管 ko（日文侧）**，`_split_ko_en` 把纯拉丁串判成 `ko=None` 后直接绕过闸门。改为 en 侧同样过闸 |

**没做**：`058 篇「页眉印的是文章标题」`（`情報空間論` 实为《社会学評論》）。这类页眉本来就没有刊名，
规则无从下手，正解是判否后由刊代码兜底，但需要「与 title 模糊比对」的新策略，风险高，建议另立任务。

## 关键教训（踩过的坑，勿重犯）

1. **回刷必须跑 `issue` 阶段**。刊名由 `issue_doc` 产出，`normalize` 只做规范化与空值兜底，
   不重抽。第一次回刷只跑了 normalize，70 篇一篇没变。
2. **`normalize_doc(doc, out_root)` 第二个参数是 out 根，不是 doc 目录**。
   传错会打 `skip ...: no metadata.json` 并静默跳过。
3. **A/B 对照不能拿「落盘旧值」当基线**。`out/` 是 11-26 的产物，全库重算本身就有 1195 篇漂移
   （`昆蟲．ニューシリーズ` → `昆蟲（ニューシリーズ）` 之类）。必须 `git stash` 前 / `stash pop` 后各跑一次再 diff，
   否则会把漂移误判成自己的改动（第一次就这么误判成「161 篇变差」）。
4. **`第N期` 不能当边界**：`日本機械学会東海支部第62期総会講演会講演論文集` 会被截成只剩机构名，比原值更差（01751/02208/00966 实证）。
5. **`卷, 页` 规则收得不够紧会误伤**：`Number 2, 2020` 的 `2, 2020`、`〔'07－3.16,17,宇都宮市〕` 的 `16,17`
   都会被当「卷, 页」。最终收紧为「必须行尾 + 第二段不是年份」。
6. **回刷要按字段回滚**。`issue` 重跑会连带改 title（7 篇）、卷期页（5 篇）——那是 RERUN-META 的范围。
   `tools/jname_rerun.py` 的 `_merge_journal_only` 只留 `journal/journal_en/quality/quality_flags`，
   且 `quality_flags` 里只有 journal 类取新值，`authors_from_raw` 等保持原样（否则 42 篇的旧标记会被抹掉）。

## 闸门

| 项 | 结果 |
|---|---|
| `python -m metapy.issue` selftest | 25/25 PASS |
| `test_issue_header_year` | 41/41（新增 14 例） |
| `unittest discover` | 289 passed / 30 skipped |
| `golden.py run --ws main` | ✓15 ≠0 ✗0 |

## 产物

- `coordination/backups/T-20261130-JNAME-RESIDUE/{A,B}/<doc>/`：回刷前三件套（可整组 cp 回退）
- `coordination/tasks/T-20261130-JNAME-RESIDUE/`：
  - `before.csv` / `after.csv`：字典核对逐篇明细（改动前 / 后）
  - `diag.csv`：170 篇按「当前代码重算 vs 旧值 vs 官名」三方对照
  - `impact.csv`：A/B 影响面（HEAD 基线见 `%TEMP%/jname_base.csv`）
  - `rerun_detail.csv`：70 篇回刷明细（变化字段 + 前后刊名）
  - `docs.txt`：回刷清单

## 工具

- `tools/jname_diag.py`：只读，单篇/批量用当前代码重算 journal，三方对照
- `tools/jname_impact.py`：只读，全库影响面（配合 `git stash` 做 A/B）
- `tools/jname_rerun.py`：按清单回刷 `issue+normalize`，只保留刊名字段
- `tools/jstage_backfill.py` 增 `--docs-file`：按清单回刷（原来只挑空刊名）

## 遗留

1. 133 篇仍与官方名不符：58 篇文章标题占位、约 40 篇合法缩写（`日消外会誌`、`脳外誌`，
   `abbrev_like` 判据可再放宽）、其余为期刊改名/英文变体。
2. 3 篇官名退化为页眉缩写（`日本薬理学雑誌` → `日薬理誌（Folia Pharmacol. Jpn.）`）。
   要避免得让「有刊代码时官名优先于页眉」，与现行「不覆盖已有值」口径冲突，待裁决。
3. 3 个畸形目录名（`2014_0_2014_26` 等，第二段不是刊代码）假值转空且无兜底，建议清理目录。
