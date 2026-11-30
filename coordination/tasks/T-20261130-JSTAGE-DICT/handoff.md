# T-20261130-JSTAGE-DICT 交接

**状态**：字典已产出，**未接入抽取流程**（接入需人类确认口径）｜分支 `agent/workbuddy/T-20261126-BODY-GOLDEN`
**新增**：`metapy/data/jstage_journals.json`（455 KB）、`tools/jstage_dict.py`、`tools/jstage_dict_check.py`

## 一句话

用 J-STAGE Web API 抓了 **2116 个刊代码的官方刊名**（日/英/ISSN），语料里 **874 篇空刊名中
764 篇（87.4%）可补**；顺带照出 **168 篇**现值与官方名不符，其中 51 篇是页眉缩写下带卷期残留、
26 篇是栏目标签/日期占了刊名位 —— 这两类属既有清洗缺陷，不是抽错。

## 为什么不做 `/browse/<code>`

该路径当时返回 502 维护页。文章页与 API 都正常。API 用
`service=3&cdjournal=<code>&count=1`，单次约 2 KB 即可拿到
`cdjournal` + `material_title{ja,en}` + ISSN。

## 关键守卫

返回的 `<cdjournal>` 必须与请求代码**逐字相等**。API 对近似代码会返回邻近期刊；
不校验就会张冠李戴。3 个伪代码（`body`/`metadata`/`supplement2`）由此挡下。

## 交付数据

| 项 | 值 |
|---|---|
| 请求 / 成功 | 2119 / 2116（99.86%） |
| 有日/英名 | 2116 / 2111 |
| 有 ISSN / 日英同名 | 1686 / 376 |
| sha256 | `9a535ee653a7eda0ef1d10020b20e1b3957238641f31a01ff0555e069af1a132` |

逐请求日志 `fetch_log.jsonl`（带完整 `rec`，可回放续传）、`manifest.json`、
逐篇核对明细 `check_detail.csv`（1790 行）、分析见 `report.md`。

## 接入建议（待裁决）

1. **只做空值兜底，安全**：`journal` 为空且代码命中字典 → 填 `ja`（无则 `en`），
   `source="jstage_code"`、`level="mid"`；同时补 `journal_en=en`。影响 764 篇。
2. **不要覆盖已有值**。官方名是「登记名」，不随年份变：`jjsidre` 登记 `農業農村工学会誌`，
   而 2016 年后纸面是 `水土の知`；`jpsgaiyo` 早年纸面是 `日本物理学会年会講演予稿集`。
   有页眉值时覆盖会引入「年代错配」。
3. **可选择性纠错**：现值形如文章标题/版式词（`情報空間論`、`Memorandum`、`Received March 15`）
   时用字典替换，但需先有「这不是刊名」的判据 —— 可复用 `_jname_reject()`/`_bad_journal()`，
   二者目前都漏这批，需扩词表。

## 未覆盖

- **110 篇**：目录名缺刊代码（`105_4_105_4_494`、`11_2_11_3` 这类），字典无从查起。
- **156 篇**：非 J-STAGE 语料（目录名第二段本身就是刊名，`漢文學會々報`/`文藝言語研究`）。
- 卷/期回填未做（需 provenance 单独立任务，与本次无关）。
