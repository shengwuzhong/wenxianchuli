# J-STAGE 刊代码 → 刊名权威字典（T-20261130-JSTAGE-DICT）

生成时间：2026-11-30 11:05（UTC+8）
状态：**字典已产出，尚未接入抽取流程**

## 一、为什么抓

全库 1790 篇里 874 篇 `journal` 为空。页眉抽取是「从纸面猜」，老刊页眉只印缩写
（`日消誌`/`IEEJ Trans. PE`），或把文章标题、栏目标签（`Review Article`、
`Received November 22`）印在刊名位置，规则层再修也只能部分缓解。文件名里的刊代码
`<seq>_<刊代码>_<卷>_<期>_<文章ID>` 是唯一稳定键，而 J-STAGE 官方登记了每个代码对应的
刊名 —— 这是外部权威来源，可以补抽不出的、也能反过来校验抽出来的。

## 二、取数方式

J-STAGE 的期刊页 `/browse/<code>` 当时返回 **502 维护中**，但 Web API 正常：

```
GET https://api.jstage.jst.go.jp/searchapi/do?service=3&cdjournal=<code>&count=1
```

`service=3` 是文章检索，每条记录带 `cdjournal`、`material_title{ja,en}`、ISSN/eISSN。
整刊动辄上万篇（`jpsgaiyo` 182170 篇），用 `count=1` 只取一条即可拿到刊名，
单次响应约 2 KB。返回码：`0`/`WARN_002` 正常，`ERR_001` 代码不存在。

**守卫**：返回的 `<cdjournal>` 必须与请求代码逐字相等。API 对近似代码会返回邻近期刊，
不校验就会把 A 刊的名字按到 B 刊头上。实测 3 个伪代码（`body`/`metadata`/`supplement2`，
来自 `..._body_...`、`..._supplement2_...` 这类畸形目录名）被此守卫挡下。

## 三、规模与完整性

| 项 | 数 |
|---|---|
| 请求代码 | 2119（语料 808 + jp.xlsx 2116，并集） |
| 解析成功 | **2116**（99.86%） |
| 未解析 | 3（全部是伪代码，非 J-STAGE 刊） |
| 有日文名 / 英文名 | 2116 / 2111 |
| 有 ISSN | 1686 |
| 日英同名（英文刊） | 376 |

`manifest.json` 记录 sha256 = `9a535ee653a7eda0…`，逐请求日志在 `fetch_log.jsonl`
（含每条记录的完整 `rec`，可回放续传）。

## 四、对现有语料的价值（`tools/jstage_dict_check.py`）

| 状态 | 篇数 | 说明 |
|---|---|---|
| fill | **764** | 现在空刊名，字典能补 —— 占空刊名 874 篇的 **87.4%** |
| agree | 333 | 与官方完全一致 |
| agree_via_en | 5 | 经英文名对上 |
| agree_partial | 142 | 一方包含另一方（页眉截短/加后缀） |
| abbrev | 112 | 页眉缩写但字符按序包含于官方名（`日消誌`⊂`日本消化器病学会雑誌`） |
| disagree | 168 | 与官方名对不上 |
| no_dict | 156 | 非 J-STAGE 语料（目录名第二段本身是刊名，如 `文藝言語研究`） |
| still_empty | 110 | 空刊名且目录名缺刊代码（如 `105_4_105_4_494`），字典无法覆盖 |

有刊名的 916 篇中，592 篇（64.6%）与官方一致或只是缩写，**168 篇（18.3%）对不上**。

764 篇可补的刊名集中在集会予稿集/概要集：`jpsgaiyo`（62，日本物理学会講演概要集）、
`jsapmeeting`（36，応用物理学会学術講演会講演予稿集）、`jsmermd`（16）、`pscjspe`（14）、
`geosocabst`（11）…… 涉及 378 个刊代码。

## 五、168 篇对不上的成因（机器粗分，逐篇见 `check_detail.csv`）

| 成因 | 篇数 | 例子 |
|---|---|---|
| 缩写下还带卷期页码残留 | 51 | `Biol. Pharm. Bull. 43, 1481–14`、`日消外会誌 41巻`、`Chem. Pharm. Bull. 68, 1069` |
| 栏目标签/日期/版式词占了刊名位 | 26 | `Memorandum`、`Original Research Article`、`Received March 15`、`ショートプレゼンテーション】9月11日(水)` |
| 其余（文章标题占位、会议名、缩写无残留） | 91 | `情報空間論`（实为社会学評論）、`篆隷文体`（实为書学書道史研究）、`ワインの常識`（实为生活協同組合研究） |

前两类不是「抽错刊名」，是**页眉清洗没做完**（`_BOUNDARY`/`_clean_jname` 没剥掉尾部的卷期
与版式词），属于既有缺陷，字典只是把它照出来了。第三类才是真错，字典能直接纠。

## 六、两个必须写进结论的坑

1. **官方名是"登记名"，不随年份变化。** `jjsidre` 登记为 `農業農村工学会誌`，而 2016 年后
   纸面誌名是 `水土の知`；`jpsgaiyo` 登记为 `日本物理学会講演概要集`，早年纸面是
   `日本物理学会年会講演予稿集`。**有页眉值时不要用字典覆盖**，只在空值兜底。
2. **字典带旧字规范化，是正向收益。** `dojo` 官方 `日本土壌肥料学雑誌` 修正了库里的
   `土壤`；`spinalsurg` 官方 `脊髄外科` 修正 `脊髓外科`；`藥剂学`→`薬剤学`。

## 七、复现

```bash
PY=C:/Users/zj/AppData/Local/Programs/Python/Python311/python.exe
# 抓取（幂等，中断自动续传；--refresh 强制重抓）
$PY tools/jstage_dict.py --scan-corpus \
    --codes-file <jp.xlsx 提取的代码.json> --workers 3 --interval 0.30
# 核对（只读，不改 metadata）
$PY tools/jstage_dict_check.py --root <语料根> --csv check_detail.csv
```

## 八、过程事故（留档）

首次全量跑在 1243/2119 处崩：`HTTPError`（429/5xx）分支只 `continue` 重试、没重置
`body`，落回解析时 `UnboundLocalError`；且当时结果只在结尾落盘，1243 条全丢。
已修：`body` 置空 + 只在读到内容后解析 + 单代码异常隔离（`work()` 包 try）+ 每 50 条
原子落盘 + 日志带 `rec` 可回放。失败日志留为 `fetch_log.run1_aborted.jsonl`。
