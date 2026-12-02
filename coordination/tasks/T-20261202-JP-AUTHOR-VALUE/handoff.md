# T-20261202-JP-AUTHOR-VALUE — 作者值级 44.7% → 61.1%

## 结论

| 指标 | 前 | 后 | 验收 |
|---|---|---|---|
| 作者 value-strict | 44.7%（101/226） | **61.1%（138/226）** | ≥60 ✅ |
| 作者 P | 99.1% | 99.1% | 降幅 ≤1pp ✅ |
| 作者 R | 82.8% | 82.8% | 降幅 ≤1pp ✅ |
| 机构 value-strict | 36.0% | 36.0% | 未动（下一张卡） |
| golden | 15/15 | 15/15 | ✅ |
| unittest | 545 例 | 544 OK + 1 预存失败 | 见 §6 |

分母口径与 `coordination/eval/eval16_report.md` 同源：作者 gold present=273、pred 非空=228、
TP=226、FP=2、FN=47（与开工时逐项一致，说明分母没有漂移）。

## 1. 先分桶（226 个 TP 逐条对比）

| 桶 | 篇数（前） | 篇数（后） | 说明 |
|---|---|---|---|
| ok | 101 | 138 | 多重集全等 |
| extra_only（全命中+多出） | 52 | 19 | 多出的是关键词/机构/地名/正文碎片 |
| missing_only（只缺人） | 15 | 22 | 召回侧 |
| both（既缺人又多余条） | 58 | 47 | 主要是作者区整体错位 |

复现：`python coordination/tasks/T-20261202-JP-AUTHOR-VALUE/bucket_report.py`

分桶时确认的关键事实：**值级 strict 对列表是按折叠多重集比，顺序无关**。
所以「顺序」桶实测 0 篇——真正吃亏的只有「多一条 / 少一条 / 一条里粘两个」。
六类原始分桶（我按现象归的）与篇数：

| 现象 | 篇数 | 典型 |
|---|---|---|
| 多出（关键词/正文/小节词/机构碎片/地名） | 110 | 00005 `本報告は`、00539 `多糖類/カンテン`、00621 `Kyotanabe/Japan` |
| 缺失 | 73 | 00043 金标 16 人、pred 1 人（作者区完全没定位到） |
| 串内角色前缀 | 17 | 00052 `非 高橋 有亮`、00064 `院長 野村良彦` |
| 拉丁名拆分 | 2 | 00536 `KANAZAWA, Yu` 被逗号拆成两条 |
| gold 含机构/上标 | 2 | 00054 `Ltd`、01927 `槇原由文` |
| 姓名写法差异（异体字） | 3 | 00796 `槙/槇`、01274 `荣/栄`、00660 `寬/寛` |

## 2. 改了什么（只 `metapy/front.py`，不碰召回）

1. `_author_entry_clean()`：**条目形态闸**
   - 剥角色/头衔前缀：`非/正/学/員/○/◎/院長/教授/准教授/講師/助教/部長/課長/主任/Dr./Prof.`
     （日本机械学会作者行的 `非会員/正員/学生会員` 缩写，全库 83 条）
   - 剔机构碎片：`大学/大学院/研究科/学科/講座/教室/事業部/開発課/内科学/外科学/大医/大工/大理/大院/工院…`
   - 剔地名：国名 + 城市 + `〜-ku/〜-shi` 行政区（英文机构行按逗号切分后的尾巴）
   - 剔小节/结构词：`要旨/緒言/目的/結果/考察/結言/謝辞/参考文献/Summary/Methods/Senior Members…`（折叠后比）
   - 剔句子片段：实词 + 助词/动词收尾（`本報告は/屋久島は/香港政府は/解体し`）、无实义字符（`ー ー`）
   - 「大学简称 + 姓名」粘成一条时取尾段姓名而不是整条丢（`岐阜大工 久米徹二` → `久米徹二`，00151）
2. `collect_keyword_set()` + `filter_author_entries()`：**关键词闸**
   本文自己的关键词不可能是作者。关键词取 `keywords / keywords_auto / keywords_en / keywords_lines`，
   `keywords_lines` 从 `キーワード：` 之后取起（00222 该行前面粘着作者行）。
3. `_parse_author_line()`：整行是「全大写姓 + 首字母大写名」时不再按逗号拆（`KANAZAWA, Yu`）。
4. `front_doc()` 首页行循环：含 `。`/`．` 的整行、或行首是关键词/小节标签的行直接跳过。

**没有做的事（有证据的负收益）**：
- 题名闸（作者名出现在题名里就删）：只多修 1 篇，但 01541 题名本身把作者名吞进去
  （`東北大大学院・消化外科学 海野 倫明`），会把真作者删掉 → 弃用。
- 异体字映射（荣→栄/黑→黒/贵→貴/寬→寛）：只值 3 篇，而全库 18 条命中里有中国作者姓名，
  硬映射会改错人名 → 不做，留在残留桶。
- 罗马字重复条目（00569 `鯨井俊宏` + `Toshihiro Kujirai`）：需要读音对齐才能判重，超出本卡。

## 3. 上限证据

回刷后仍不等 88 篇，其中 **69 篇（78.4%）有金标作者缺失** —— 属召回侧（作者区没定位到），
本卡明确不动召回。剩下 **19 篇是「全命中但仍有残留条目」**，逐条看过：

- 00277 `三本木 光/新井 智之/…`：**金标本身不全**（这 5 人是真作者，删了就是删真名）→ 不该修；
- 35_12 `黑川淳一/林 贵一`：异体字重复 → 见上；
- 01297 `紫外蛍光体/剥離層/成長温度`、02115 `ー ー`、02193 `Bombyrin`、01197 `糖鎖工学`、
  01819 `割程度`、02180 `貿易業`、01242 `知識発見/東岸`、00032 `亜熱帯/照葉樹林帯`：
  正文/关键词里的实词，与姓名同形，靠词表判不出来（判了就会误杀真名）。

即「只多不少」这一桶的天花板是 138 + 19 = 157/226 = **69.5%**，但那 19 篇里至少 1 篇是删真名，
且大部分需要语义判断而非形态判断。**本卡不为此改指标**。

## 4. 回刷（AGENTS §5.1）

```bash
python coordination/tasks/T-20261202-JP-AUTHOR-VALUE/backfill_author.py            # dry-run
python coordination/tasks/T-20261202-JP-AUTHOR-VALUE/backfill_author.py --apply --csv .../author_flush.csv
python coordination/tasks/T-20261202-JP-AUTHOR-VALUE/backfill_author.py --restore  # 盖回
```

- 写法：把生产同一个 `filter_author_entries` 作用在**存量**作者列表上。
  **不重跑 front** —— 实测单跑 `front_doc` 复算不出存量作者（存量是 front+normalize 两阶段的合成，
  重跑会把 199 篇的作者区改错、甚至清空），所以只做纯字符串收敛。
- 规模：**429 篇 / 删 595 条**；`divergent`（想新增名字）/`would_empty`/`leak`（越界字段）全为 0。
- 三条不变量逐篇断言：①除 `authors`/`fields.authors`/`generated` 外无字段差异；
  ②只减不增（每个新名字必须是某旧名字经 `_author_entry_clean` 的结果）；③不许把非空名单清空。
- 幂等：二次运行 `would_write=0`。
- 备份：`coordination/backups/T-20261202-JP-AUTHOR-VALUE/{A,B}/<doc>/` 858 文件 + `MANIFEST.json` + `RESTORE.md`。
- 写前确认无写者：`tasklist` 无 python/pythonw；`out/` 最近写入停在 16:18（本会话开工前）。

## 5. 20 篇人工抽检

`coordination/tasks/T-20261202-JP-AUTHOR-VALUE/spotcheck20.md`（每篇附「被删条目在首页原文里的出处行」）

- 20/20 篇的删除项都能在原文里对上：正文句、关键词行、机构地址、小节标题、角色前缀；
- 3 篇仍有**残留**（不是误删）：`Hachioji`、`電子`、`Public Oral Health` 这类与姓名同形的实词；
- 0 篇删掉了金标里的真作者。

## 6. 回归

- `python golden.py run --ws main`：**15/15 通过**（Python 3.11）。
- `python -m unittest discover -p "test_*.py"`：**544 OK / 33 skip / 1 fail**。
  失败的是 `test_pipeline.RunnerStopTest.test_stop_cancels_only_queued_documents`，
  **与本卡无关**：把 `metapy/front.py` 退回 HEAD 后跑全量，同一例照样失败；单跑该例通过
  （全量跑时的用例间状态污染，属预存问题）。本卡没有动 `pipeline.py` / `test_pipeline.py`。
- `python -m py_compile metapy/front.py test_front_roles.py`：通过。
- 新增单测 9 例（`test_front_roles.AuthorEntryFilterTest`）：角色前缀、机构碎片、地名/结构词、
  句子片段、关键词闸、关键词行只取标记之后、never-empty、真名保留、姓在前单作者。

## 7. 改了什么文件

- `metapy/front.py`：新增 `_author_entry_clean/_AUTHOR_*`、`filter_author_entries`、`collect_keyword_set`、
  `_AUTHOR_SKIP_LINE`；`_parse_author_line` 加「姓, 名」合并；`front_doc` 加行级跳过与最终闸门。
- `test_front_roles.py`：+9 例。
- `coordination/tasks/T-20261202-JP-AUTHOR-VALUE/`：分桶/模拟/回刷/抽检脚本与产物。
- `coordination/eval/eval16_report.{json,md}`：重算（只有作者栏变化）。
- `coordination/backups/T-20261202-JP-AUTHOR-VALUE/`：MANIFEST + RESTORE（产物在 .gitignore 内，用 `git add -f`）。

## 8. 留给下一张卡 / 待裁决

1. **召回侧 69 篇**：作者区定位（标题块压到作者行、年会予稿集无标题块）——这是本卡不动的那一半。
2. **异体字口径**：是否允许把 荣/黑/贵/寬 归一到日文新字体（值 3 篇，风险 18 条，需人类定）。
3. **罗马字重复条目**：同一人日文名 + 罗马名各占一条（00569 形态），需读音对齐判重。
4. `test_pipeline.RunnerStopTest` 的全量态污染是预存缺陷，建议单独开卡。
