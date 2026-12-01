# T-20261202-JP-KW-RECALL 交接（2026-12-01T17:5x+0800）

> 分支 `agent/workbuddy/T-20261202-JP-KW-RECALL`（从 `main@e0f111d` 切出，未 rebase；任务卡 base_commit 写的 1165344 是它的父提交，两者之间只差 eval 口径与 5 张任务卡）。
> 只动关键词这一条链：`metapy/issue.py`、`test_meta_language.py`、`golden/main/`、`out/` 的 704 篇。

## 一、先说结论（验收口径 = 存在性 P/R/F1）

| 指标 | 前（1165344 基线） | 后 | 目标 | 判定 |
|---|---|---|---|---|
| 关键词 Precision | 100.0% | **100.0%** | 不新增 FP | PASS（FP 仍 0） |
| 关键词 Recall | 38.5%（72/187） | **98.4%（184/187）** | ≥70% | PASS |
| 关键词 F1 | 55.6% | **99.2%** | — | — |
| `keywords` 非空率（分母 2270，同口径） | 448 = **19.74%** | 1162 = **51.19%** | ≥32% | PASS |
| 16 类宏平均 P/R/F1 | 92.1 / 80.2 / 84.6 | 92.1 / **84.0** / **87.3** | 只升不降 | PASS |
| 16 类微平均 P/R/F1 | 93.5 / 82.3 / 87.5 | **93.8 / 85.6 / 89.5** | 只升不降 | PASS |
| golden | 10/15（5 处存量漂移，见 §五） | **10/15（同一批 5 处，未新增）** | 15/15 | 见 §五 |
| 单测 / 自检 / 编译 | — | **465 OK（33 skip）· issue selftest 25/25 · compileall 0** | 全绿 | PASS |

评估产物：`eval16_after.json` / `eval16_after.md`（本任务目录，`coordination/eval/` 未改）。

## 二、归因：115 个 FN 里 **109 个不是「没抽到」，是字段落位错了**

任务卡的备注写「115/115 全部为规则未选中（存在度 ≥0.8）」。逐篇拆开后是两类：

| 类 | 篇数 | 说明 |
|---|---|---|
| ① 英文关键词进了 `keywords_en`，`keywords` 留空 | **109** | 抽取本身没问题，是双字段分语言设计的副作用：只读 `keywords` 的评估/查看器把它当成「原文没关键词」 |
| ② 真规则漏抽 | 6 | 连字符头词 2（`Key-words` / `＜Key-words＞`）、行内标记 1、机构行夹层 1、英文空格连写 1、词条粘连正文 1 |
| ③ 原文确实没有标记行 | 3 | `00038`（未标 Key words 的英文摘要体）、`02303`（日心外会誌体例：无标签词条表贴在首页底部）、`00530`（词条行未带标记，且文末参考文献里含「キーワード」字样） |

gold 是按**语种无关**口径标的（`00006`/`00011`/`00038` 的英文词都在 `gold.keywords` 里），所以 ① 属于本任务要修的真缺陷，不是改口径。

**修法**（与 `abs.py` 的 `source_lang_en` 同一条原则：原文语种为主线）：

```python
# scan_keywords 末尾
if not kws and kws_en:            # 英文文献的关键词列表就是英文, 不让 keywords 归零
    kws, kw_raw, kw_loc = list(kws_en), list(kw_raw_en), kw_loc_en
```

`keywords_en` 原样保留，双语刊仍是 ja/en 两套。

## 三、六类形态的具体改动（`metapy/issue.py`）

| # | 形态 | 实证 | 改法 |
|---|---|---|---|
| 1 | 连字符头词 `Key-words` / `Key‐Words` / `＜Key-words＞` | 00106 / 02191 | `Key[\s\-‐‑–]*words?` 合并三写法；补全角 `＜＞` 括号 |
| 2 | 行内标记（标记前粘作者行） | 00222 `Masaki IWAFUNE （Kagoshima Univ.）キーワード：…Keywords: …` | 新增 `_kw_inline_match()`：标记不在行首 + 前缀 ≤60 字且以 `）`/`大学`/`Univ.` 结尾 + **紧跟冒号**；仅前两页放行；`rest` 截到下一个头词（日/英两组连写不混） |
| 3 | 标记与词条之间夹机构行 | 01675 `key words` → `3) 介護老人保健施設とよさと` → 真词条 | `_kw_skip_like()`：≤40 字无句末标点的编号项/机构行跳过（≤2 行），正文句仍 break |
| 4 | 英文关键词整行空格连写 | 02284 `Cow mastitis Small parlour Electrical conductivity …` | 仅当单条 **>60 字且纯拉丁**时按 Title-case 词首切开（正常多词术语不受影响） |
| 5 | 词条粘连正文 | 00106 `特別支援教育, 病弱児, 自立活動, HRQOL 2011 年、中央教育審議会…` | 要求首句前有 ≥2 个逗号/分号、前两条各 ≤20 字、遇括注/超长即停 |
| 6 | AMS 体例 `Key Words and Phrases.` | 00825 | 剥头词尾巴 `and Phrases.` |

顺带堵了三个**值级**噪声（都由 §二① 的英文表回填暴露出来，属存量解析缺陷，不是本次放宽引入）：

- `_kw_prose_like()`：acc 非空但下一行是整段正文（>60 字且含 `。`）→ 停止续行（02734 曾吞进 14 条正文碎片）；
- `_KW_ITEM_CAPTION`：`Fig.2 …` / `表 3 …` 图表题注不是词条（02091）；
- `_KW_ITEM_PROSE`：CJK 词条 >10 字且以助词/活用收尾（`…を抱えて`/`…存在すると`）视为正文碎片（00214/01209/02176/00452/00948）。

## 四、回刷（AGENTS §5.1）

- 干跑默认：`python coordination/tasks/T-20261202-JP-KW-RECALL/backfill_kw.py`
- 落盘：`--apply`（**只补空，不覆盖任何已有非空值**）；备份 = 主工作区 `coordination/backups/T-20261202-JP-KW-RECALL/`，三文件字节副本 + `MANIFEST.json`（逐文件 sha256，704 篇）；恢复见 `RESTORE.md`。
- 范围：候选 2270 篇 → `written 704 / scan_empty 1109 / unchanged 457`。
- 二次校正（规则收紧后重算，仅对本次写过的篇）：`--docs <名单> --apply`，共 8 + 4 + 6 = 18 篇，逐篇 diff 见 `junk_audit.json` / 提交说明。
- 越界自查：脚本内置——除 keywords 相关 7 键外任何字段变化即整篇回滚（本轮 0 篇触发）。
- 审计：`coordination/audit/20261201-workbuddy.jsonl` 前后两条。

**值级抽检**：`spotcheck20.json`（从 MANIFEST 等距取 20 篇，带原文命中行）——20/20 词条即原文关键词行；2 篇是切分形态瑕疵（`01274` 的 `Vibration, noise, and ride comfort` 按逗号拆成 3 条），非假阳性。
**全量去噪**：`junk_audit.py` 扫 704 篇 3341 条词条 → 命中疑似假词条 **17 条（0.51%）**，逐条看后 13 条是真长词条（`反復性経頭蓋磁気刺激（…）`、`大腸 ESD/Flush knife/…`），4 条为 OCR 同行粘连残留（00214/00978/01051×2），已在 `junk_audit.json` 登记未改判。

## 五、golden：10/15，剩下的 5 处**不是本任务引入的**（有对照实验）

`golden run` 用的是当前链（含 `entity`），而 `entity_doc` 会把存量 `ner_lite.json` 的 LLM 记录并进 `datasets/software`；冻结快照仍是 11-26 的规则版 → 重跑必现 5 处漂移。**对照实验**：`git stash` 掉本任务的 `issue.py` 改动后重跑，同样这 5 篇、同样这 5 处（00074 `datasets` / 00170 `datasets` / 2025_1 `funding+software` / 42_103 `software` / 5_55 `datasets`）。带改动重跑：这 5 篇仍只差这几处，另 8 篇只差 keywords 三键。

keywords 相关的 13 篇快照用 `golden_patch.py` **逐键**同步（只允许 `keywords / keywords_normalized / keywords_auto / keywords_source`，其余字段一律不动），因此存量漂移留在快照里当基线、没有被掩盖。同步内容都是同一形状：`keywords: null → 英文原表`、`keywords_auto: [推定词] → null`（原文关键词一旦有值，`ja_keywords.ensure_keywords` 的推定词按既定规则退场）。

> 建议：这 5 处存量漂移单独立卡核账（属 entity/LLM 合并口径，不在本任务 allowed_files）。

## 六、未做 / 风险

1. **3 篇原文无标记**（00038/02303/00530）没救：它们的词条在版面上没有 `キーワード/Key words` 之类的标签，靠规则硬猜等于造假词条。要救需版式级证据（如「首页底部长条、空格分隔、≥3 个 CJK 短语」），建议另立卡。
2. **`keywords_en` 有 63 篇与重算结果不一致**：这些是更早版本产物，本任务按「只补空」原则**未覆盖**（`--replace` 仅对 `--docs` 显式名单生效）。若要统一，需单独评估。
3. `metapy/issue.py` 的 `_kw_parse` 现在多了 3 个新守卫，全部只在关键词行上下文里生效，不碰 title/journal/volume 链路。
