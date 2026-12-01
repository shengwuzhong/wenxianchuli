# Review — T-20261201-JP-EVAL-GOLD（request_changes）

- 分支：`agent/workbuddy/T-20261130-JP-FIX` @ `77b8e32`（3 个提交：`c4c1538` gold / `6e9a918` 工具链 / `77b8e32` 台账+review）
- 结论：**不通过**。抽样与 gold 结构达标，但双标一致率未达 90%，且 gold 对 60 篇双标文档的分歧未裁决就入库；另有两处会让 gold 不可复现/不可信的问题。

## 我独立复核到的（与它自报一致/不一致）

| 项 | 自报 | 我复核 |
| --- | --- | --- |
| gold sha256 | `380516f1…` / 295 篇 | ✅ 一致（5,256,066B） |
| 16 类正例 | 全 ≥60（最低 数据集 69） | ✅ `short_of_60` 全空 |
| 抽样可复现 | sample.csv sha256 一致 | ✅ `648c46f2…` 一致 |
| 证据 | 6603 条，缺 page/uid 0 | ✅ 随机 8 篇 8/8 quote 可在 `page_N.json` 逐字定位 |
| 双标 | 75.21%（722/960） | ✅ 数字对；但这是 **FAIL**，不是通过 |
| untagged | 408 篇 | ✅ 411 行 = 3 行头 + 408 篇 |
| 未改代码 | 0 文件 | ✅ 三个提交只动 `coordination/**` |
| 未入库 | blind/annot/annot_dual 均未提交 | ✅ `ls-files` 确认；但 annot/annot_dual **应当入库** |
| verify_gold | 5/6 | ❌ 我在本机实跑 **4/6**：`c6` 直接调 `git`，本机 git 不在 PATH → `FileNotFoundError` |

## 问题清单

### P0-1 双标 75.21%，按 §7 应先改规范再复算
- 位置：`ANNOTATION.md` §4「值级规范」与 §7「双标与仲裁」
- 现状：§4 只有"原文原样/写 normalized/数字字段/null"四条，缺 ①长列表截断（`references` 38 条：A 记 10 条、B 记 4 条）②截断文本（`abstract` 28 条：整段 vs 前 271 字）③上标归一（`citation_spans` 37 条：`^{1}` vs `¹`）④`absent_in_source` vs `unknown` 的边界。
- 影响：238 条分歧里 **190 条（19.8%）是规范缺口**，48 条（5.0%）是真判断分歧（A=unknown/B=absent 22、absent vs present 20、其余 6；按类：期 10 / 期刊 7 / 出版年 7 / 卷 7 占 31 条）。
- 建议：按 §7 修订 `ANNOTATION.md`（记版本号），补上述四类规则；**不重新标注**，只按新规则归一后复算一致率，目标状态一致 ≥90%。

### P0-2 238 条仲裁全部 `verdict=null`，但 gold 已经"冻结"
- 位置：`adjudication.jsonl`（238 行，全部未裁）；`eval16_gold.json`
- 实测：60 篇双标集的 gold **直接取 A 侧**——`00125_jpsgaiyo…` A 判 `journal=absent` → gold `journal=null`，而 B 判 `present`（`The Physical Society of Japan`）。这类分歧没有裁决就进了 ground truth。
- 建议：按新规则逐条重判；仍判不了的写 `escalation.jsonl` 升级给人类，**不要自裁**；裁决结果回写 gold 对应字段。

### P0-3 `verify_gold.py` 的 git 调用无兜底
- 位置：`coordination/tasks/T-20261201-JP-EVAL-GOLD/verify_gold.py:135-138`
- 现状：`subprocess.run(["git", ...])`，本机（AGENTS §9：git 不在 PATH）必 `FileNotFoundError`；换机器/CI 同样红。
- 建议：按 `coordination/_util.get_git()` 或 `GIT_EXE` 兜底，找不到 git 时降级为"跳过并告警"。

### P0-4 `annot/` 与 `annot_dual/` 未入库，gold 不可复现
- 位置：任务目录；`gold_build.py` 依赖 `annot/`
- 现状：`annot/` 3.8MB + `annot_dual/` 0.3MB 仍是未跟踪；只提交了 gold 与 counts，别人拿到仓库无法重建 gold。
- 建议：补一个提交入库（白名单已覆盖任务目录）；`blind/` 继续忽略（46.6MB，可重建）。

### P1-5 `document_type` 4 篇与内容不符，仍写入 gold
- 位置：`02284_eaef_9_3_9_201`(toc)、`01681_jsmemsd_2011_0_2011_35`(program)、`01233_worksrev_4_3_4_1`(toc)、`54_2_54_JJID.2001.47`(toc)
- 影响：dt 是分层维度，也是 QC/指标分母；错误 dt 会让后续按类型统计失真。
- 建议：按证据改正并复算受影响指标；无法确定的标 `needs_review` 而不是保留错值。

### P1-6 两篇异常文档未处理
- `00057_jjca1963_43_2`：文件名与内容不符（实为国土地理院单幅灾害地图，OCR 421 字）——建议在 gold 标 `anomaly: filename_mismatch`，并给 QC 提"首页文本与 doc 名刊名/卷期互证"的建议。
- `00207_jfsc`：整页空白 → 16 类应判 `unknown` 而非 `absent_in_source`，或整篇剔除并在 untagged 说明。

## 做得对的部分（保留）

- 抽样 703 篇、种子写死、csv sha256 可复现，分层器口径（rare 配额）在 handoff 里写清了；
- gold 结构：`docs[].presence` + `evidence{类:{page,uid,kind,quote}}` + `*_normalized`，符合"逐篇逐字段 + 逐条 evidence"；
- 盲评执行到位（只看 blind/ 与页图），证据 anchor 抽查全中；
- 发现并如实上报 4 个连带问题（含分层器 q 差 2.4 倍、文件名不符），没有掩盖。

## 合并建议

**不合并。** 先完成 P0-1～P0-4（硬阻塞）+ P1-5/P1-6（ground truth 正确性），再置 review 复审：

1. 改 `ANNOTATION.md`（§4 四类规则 + absent/unknown 边界，记版本）；
2. 按新规则复算 60 篇一致率，写新的 `dual_result.json`；
3. 238 条逐条重判，能判的回写 gold，判不了的写 `escalation.jsonl`；
4. 修 `verify_gold.py` 的 git 兜底，重跑 **6/6 全绿**；
5. 提交 `annot/` + `annot_dual/`；
6. 处理 4 篇 dt 与 2 篇异常文档，复算受影响 counts；
7. 重新生成 gold（记新 sha256）、更新 handoff、置 review。

human 可裁决点：双标口径是否接受"状态一致 ≥90%"（当前 95.00%）作为验收，而把值级粒度差异归入 §4 规范缺口——我倾向接受，但必须先补规范并复算，否则 90% 是事后口径。
