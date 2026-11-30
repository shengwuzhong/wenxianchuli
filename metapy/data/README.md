# metapy/data —— 外部数据的来源与校验

本目录的 JSON 不是本项目生成的语料，而是从外部服务抓来的**权威对照表**。改它之前先看这里。

## jstage_journals.json

J-STAGE 刊代码 → 官方登记刊名的字典。用途只有一个：`journal` 抽不到（为空）时兜底，
见 `metapy/doc_quality.py` 的 `jstage_journal()` / `jstage_code()`。**有值一律不覆盖**。

| 项 | 值 |
| --- | --- |
| 来源 | J-STAGE Web API，`https://api.jstage.jst.go.jp/searchapi/do?service=3`（公开检索服务，按刊代码取刊名） |
| 抓取时间 | 2026-11-30 10:54:02 – 11:05:13（单条 `fetched` 字段保留各自时刻） |
| 代码来源 | 语料目录名第二段（`<seq>_<code>_…`）去重后的 2119 个候选 |
| 请求 / 命中 / 缺口 | 2119 / **2116** / 3 |
| 缺口代码 | `body`、`metadata`、`supplement2` —— 是 J-STAGE 的**附件路径段**，不是刊代码，本来就没有刊名 |
| 条数 | 2116 |
| 字节数 | 465,048 |
| sha256 | `9a535ee653a7eda0ef1d10020b20e1b3957238641f31a01ff0555e069af1a132` |
| 机读 manifest | `metapy/data/jstage_journals.manifest.json`（与上面 sha256/条数一致） |

记录形态（每条）：

```json
"aaej": {"ja": "美術教育学：美術科教育学会誌",
         "en": "The Journal for Japanese Association of Art Education",
         "issn": "0917-771X", "eissn": "2424-2497",
         "articles": 1725, "fetched": "2026-11-30T10:54:02"}
```

- `ja` 全 2116 条都有；`en` 缺 5 条（该刊在 J-STAGE 无英文名）。
- 刊名是**登记名**，不随年代变化；填进去的值不带年份/卷期，这是设计而非缺失。
- 每条只带抓取时刻，**没有**逐条 sha256；整表校验靠上表的 sha256。

## 复现与校验

```bash
# 重新抓（断点续传、全局限速、单代码失败隔离；产物 manifest 带 sha256）
python tools/jstage_dict.py --out metapy/data/jstage_journals.json \
    --log-dir coordination/tasks/<task>/

# 只校验，不抓
python -c "import hashlib;print(hashlib.sha256(open('metapy/data/jstage_journals.json','rb').read()).hexdigest())"

# 用字典核对存量 metadata 的 journal（只读）：覆盖率 / 一致率 / 缺口代码
python tools/jstage_dict_check.py --root . --csv <明细.csv>
```

抓取明细（每次请求一行）留在任务目录 `coordination/tasks/T-20261130-JSTAGE-DICT/fetch_log.jsonl`，
不入库；manifest 的副本已随本文件一起提交，用于日后对上“这份表是哪次抓的”。
