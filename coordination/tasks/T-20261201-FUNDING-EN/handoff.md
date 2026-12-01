# T-20261201-FUNDING-EN 交接单

- Owner：deepseek（人类直接指派；`metapy/entity.py` 名义属 WorkBuddy 辖域，本次按人类指令由 Integrator 修改）
- 分支：`agent/deepseek/T-20261201-FUNDING-EN`
- Base：`main` @ `c81aed5`
- 性质：召回修复（英文致谢资助漏抽）

## 问题

全库 45 篇含英文致谢句式的文档中，**20 篇 funding 为空**。根因在 `metapy/entity.py`：
`_FUNDING_TRIGGER` 只认「本研究/이 논문 … 助成」等韩日句式与 JSPS/科研費等关键词；
英文 `Grant-in-Aid`、`Ministry of Education`、`supported by a grant from` 都不在词典里，
整句被当普通正文丢弃。

## 改了什么（均在 `metapy/entity.py`）

| 位置 | 改动 |
| --- | --- |
| `_FUNDING_PROGRAM` | 加 `Grant-in-Aid (for Scientific Research)`、`JSPS KAKENHI (Grant Number)`、`(Research|Science) Fellowship` |
| `_FUNDING_AGENCY` | 加 `Ministry of Education[, Culture, Sports, Science and Technology]`、`MEXT`、`National Science Council`、`NSC`、`DFG`、`ANR`、`EPSRC`、`BBSRC`、`国家自然科学基金`、`National Natural Science Foundation of China`、`NSFC`、`国家重点研发计划` |
| `_FUNDING_NO` | 第二支允许字母前缀（`No. C20590829`）；**排除纯年份括号** `(1979)`/`(2013)`（修新引入的误报） |
| `_split_sents` | 切句前把常见缩写（`No.` `Inc.` `et al.` `e.g.` …）的句点换成 U+2024 暂存，避免 `(No. 2022YQ058)` 被切断 |
| `_extract_funding` | 编号去掉外层 `(No. …)` 包装，名字只留编号 |

## 验证（A/B，隔离目录 `out_agent/deepseek/neg50`）

| 指标 | 改前 | 改后 |
| --- | --- | --- |
| 45 篇英文致谢中 funding 非空 | 25 | **42（+17）** |
| 仍为空 | 20 | 3（`00201`/`53_7` 同一篇重复名、`51_3+4`） |
| 50 篇负例上的误报 | 0 | **0**（`25_8` 那条经核对原文是真实资助，属我的负例池标注错误） |
| 42 篇疑似漏抽中被规则捞回 | 0 | 1（`00054`，及其重复名） |

单元测试：新增 `test_funding_en.py` 7 项全过；`test_pipeline` 122 项 OK（skip 30）。

## 风险与遗留

- `NSC`/`DFG` 等短缩写是单词边界匹配，理论上可能与正文里的同名缩写撞车；因只作用于已通过
  `_ACK`（supported/funded/grant）的句子，实测未出现误报。
- 仍有 3 篇空：`00201`/`53_7` 是「supported by the "…"（项目名）」无机构无编号；
  `51_3+4` 是「supported by the budget for …」。这类需要「引号内项目名」的通用规则，未做（怕误报）。
- 未验证 LLM 路径（本轮仍为 `rules_only`）。
- 全库 1147 篇未整体重跑；本次只对 45 篇英文致谢 + 50 篇负例做了 A/B。
