# T-20261130-JSTAGE-FILL 交接

**状态**：待 review ｜ 提交 `6e83ce2`（父 `e43024b`）｜ 分支 `agent/workbuddy/T-20261126-BODY-GOLDEN`
**改动**：`metapy/doc_quality.py` +69、`test_jstage_fallback.py` 新增 9 例、`tools/jstage_backfill.py` 新增、`golden/main/00580_*.json` 重冻结

## 结论

journal 覆盖 **916/1790（51.2%）→ 1698/1809（93.9%）**，空刊名 **874 → 111**。
其中填充 775 篇、副作用 0、golden 15/15、单测 274 passed / 30 skipped。

余下 110 篇是目录名缺刊代码（`105_4_105_4_494`、`11_2_11_3` 这类），字典无从查起。

## 改法（一个分支，两条约束）

1. `repair_metadata` 里，`journal` 为空 → 查 `metapy/data/jstage_journals.json`
   （2116 条 J-STAGE 登记名）→ 填 `journal=ja`、`journal_en=en`，
   `source="jstage_code"`、`level="mid"`、`fallback=True`，
   以 `journal_from_code` 替换 `journal_missing`。
2. **只填空值，绝不覆盖**。官方名是"登记名"、不随年份变：`jjsidre` 登记
   `農業農村工学会誌`，而 2016 年后纸面誌名是 `水土の知`；覆盖会把年代错配
   灌进已抽对的篇。置信度取 `mid` 而不是 `high`，就是这个道理。

## 回刷为什么不是直接跑 normalize

存量 `out/` 与当前代码有漂移。抽样 40 篇直接跑 `normalize_doc`，**13 篇的 `title`
会被顺手改掉**（`00022`/`00027`/`00043`/`00088` 等）。那是 RERUN-META 的判定范围，
不能混进本次。

`tools/jstage_backfill.py` 的做法：跑 `normalize_doc` 拿到刊名的规范形态
（含 sidecar 的 `raw/normalized/map`），**其余顶层字段一律取回备份值**，
落盘后再逐字段比对一次，变化不在 `{journal, journal_en, quality, quality_flags}`
里就整篇回滚。实测 775 篇：填充 775、副作用回滚 0。

写入范围（三个文件口径一致）：
| 文件 | 改动 |
|---|---|
| `metadata.json` | `journal`、`journal_en`(空时)、`quality_flags`、`quality.flags` |
| `metadata_normalized.json` | `fields.journal`、`quality_flags` |
| `metadata_audit.json` | `quality.flags` |

## golden 变动

`00580_mgkk_10_0_10_KJ00008993757`：页眉无刊名（原 `journal=null`），现取官方名
`物語研究`。**已用该文章页 `citation_journal_title` 核对**，题名
（花園天皇日記にみる学問のはたらき）与库内一致。note 已写明来源。
其余 14 篇无变化（`00619` 页眉本就给出 `水土の知`，按"不覆盖"原则保留）。

## 回滚方式

`coordination/backups/T-20261130-JSTAGE-FILL/{A,B}/<doc>/` 存了回刷前的
`metadata.json` / `metadata_normalized.json` / `metadata_audit.json`（83 MB，未入库）。
整批回退：按目录整组 `cp` 覆盖回去即可（**不要 `git checkout`**，out/ 不在版本控制里）。

## 遗留（不在本任务）

- 110 篇目录名缺刊代码 —— 只能另找键（DOI/URL 回溯）。
- 169 篇现值与官方名不符：51 篇"缩写下带卷期页码"、26 篇"栏目/日期占位"是
  **既有清洗缺陷**（`_BOUNDARY`/`_clean_jname` 没剥净），字典只是把它们照出来；
  其余是文章标题占位（真错）。要修需扩 `_jname_reject`/`_BAD_JOURNAL` 词表，
  建议单开任务，跑 golden + 抽样双闸。
- 卷/期回填未做（需 provenance，单独立任务）。
