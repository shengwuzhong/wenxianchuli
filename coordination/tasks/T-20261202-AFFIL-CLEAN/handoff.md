# T-20261202-AFFIL-CLEAN 交接单

- 执行人：deepseek（Integrator）
- 依据：机构失败台账前三类信号（`coordination/eval/affiliation_signals/LEDGER.md`）
- 时间：2026-12-02 10:40–10:50

## 做了什么

新增机构串清洗模块 `affil_clean.py`（只删/截，不改写），对本库存量 metadata 做 §5.1 定点回刷。

| 规则 | 内容 |
| --- | --- |
| R1 `latin_duplicate` | 有日文机构时，纯拉丁条目视为英文重复并删除；整篇只有拉丁则不动 |
| R2 `unbalanced_paren` | 括号不闭合截到配平处，不补字符；顺带清掉截断后遗留的尾部编号 |
| R3 `author_leak` | 「人名（机构」只剥前缀，且前缀不像机构名才剥 |

## 效果

### 人工金标（ja_blind30，20 篇有机构标签）

| 指标 | 改前 | 改后 |
| --- | --- | --- |
| 精确率 | 15.8% | **31.7%** |
| 召回 | 29.6% | 29.6%（未降） |
| F1 | 19.8% | **30.4%** |

### 台账信号

| 信号 | 改前 | 改后 |
| --- | --- | --- |
| `latin_duplicate` | 270 | **3** |
| `unbalanced_paren` | 141 | **0** |
| `author_leak` | 74 | **21** |
| `member_marker` | 53 | 22 |
| 合计 | 1195 | **697** |

## 回刷合规（§5.1）

- dry-run 先行（`affil_dry_run.json`，427 篇待改）；
- 写前逐篇断言「除 affiliations 外无字段差异」，0 例违例；
- 备份 `coordination/backups/T-20261202-AFFIL-CLEAN/{A,B}/<doc>/` 各 427 篇；
- MANIFEST 427 条（sha256 前后）、AUDIT 427 条、RESTORE.md 可执行。

## ⚠️ 必须补的一步（交 WorkBuddy）

本次只改**存量数据**，`metapy/front.py` 未改（该文件属 WorkBuddy，且今天正在被
`T-20261202-JP-AFFIL-RECALL` 修改）。**下次任何文档重跑 front 阶段，机构会按旧代码重算，
自动退回清洗前的形态。**

建议把 `coordination/eval/affiliation_signals/affil_clean.py` 的 `clean()` 接到
`front.py` 的最终 `affiliations` 赋值处（现有 `clean_affiliations(_clean_a)` 之后），
并补三条单元测试（英文重复 / 括号截断 / 作者前缀）。

## 剩余信号（下一步）

| 信号 | 篇数 | 说明 |
| --- | --- | --- |
| `empty_with_authors` | 200 | 需新增候选源，非清洗可解 |
| `latin_only` | 299 | 多为英文论文，确认后 `resolve` 即可 |
| `title_noise` | 53 | 职称/学位残片 |
| `too_long` | 41 | 需按分隔符拆分 |
| `address_noise` | 38 | 残余地址 |
