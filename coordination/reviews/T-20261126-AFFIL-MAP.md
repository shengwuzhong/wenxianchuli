# Review — T-20261126-AFFIL-MAP（approve，附 3 条前置条件）

- 分支：`agent/workbuddy/T-20261126-BODY-GOLDEN` @ `4eedf94`
- 基线：`main` @ `2becf60`；merge-base `29ad9de`
- 本任务提交：`5070a75`（按编号配对）、`4eedf94`（会员身份行算机构行）
- 结论：**Approve**（实现与证据均成立），合并前须满足「前置条件」三条

## 独立性验证（Integrator 复跑，非采信 handoff）

审查方式：`git archive 4eedf94` 抽隔离副本，**不进入 WorkBuddy worktree、不写 `out/`**。

| 验收项 | handoff 自述 | 我的复跑 | 差 |
| --- | --- | --- | --- |
| 挂错机构（E 类） | 31 篇/92 人 → 6 篇/10 人 | `wrong_marker_docs 6 / wrong_marker_authors 10` | 一致 |
| 有编号却留空（F 类） | 48 篇/142 人 → 19 篇/44 人 | `missing_with_raw_docs 19 / missing_with_raw_authors 44` | 一致 |
| 审计覆盖面 | 1772 篇 | `docs_total 1775 / docs_ok 1775 / docs_error 0` | 差 3 篇（A 1027+B 748） |
| 单测 | 222 OK / 30 skipped | `discover`：**Ran 222 tests — OK (skipped 30)** | 一致 |
| 新增用例 | `test_affil_map.py` 10 例 | 逐例通过，含 00256/01277 端到端仿页 | 一致 |

复跑命令（只读，可重现）：

```bash
python coordination/eval/affil_map_audit.py     # 输出 E/F/A/B/C/D 六类计数
```

### 端到端抽样（虚拟页实际输出）

```
00256  石川 浩康  sup=1,*  affil=独日本原子力研究開発機構 次世代原子力システム研究開発部門
       宫原 信哉  sup=2    affil=独日本原子力研究開発機構 次世代原子力システム研究開発部門
       吉澤 善男  sup=3    affil=東京工業大学 原子炉工学研究所
01277  岡田 仁   sup=1    affil=正会員 工修 東京電力(株) 工務部…
       中村益美  sup=2    affil=正会員 東京都 下水道局 建設部…
       山本 稔    sup=3    affil=正会員 工博 東京都立大学 名誉教授…
```

旧行为是「三人全挂第 3 作者单位」，新行为按 `1,`/`2`/`3` 各自配对，正确。

## 代码审查要点

1. `_nums_of_key` 逐编号配对取代整串比对 —— `$ ^{1,*} $`（通讯星号后置）与 `2,3)`（多单位）现在都能命中，这是 E 类的根因修复。
2. `_affil_pieces` 处理 5 种写法：LaTeX 上标、裸 `^{1)}`、HTML `<sup>`、Unicode 上标 `⁴`、无分隔符会员行 `7正会員…`。
3. `affils_zone` 由 `list[str]` 改为 `list[{markers, text}]` —— 这是跨文件契约变更，`front.py` 内 3 处消费点（作者配对、目录收录、兜底）同步改到位，无残留按字符串遍历的代码。
4. **兜底语义收紧（本任务最有价值的改动）**：旧代码 `affiliation = affils_zone[0]`，多机构时把第 1 作者单位发给所有人；新代码「编号命中 > 全篇唯一机构 > 无标记作者按首条 > 否则留空」，留空时写 `metadata_audit.json` 的 `front_notes.affil_ambiguous`。**不再静默产出错答案**，这比赛后的准确率提升更重要。
5. 注释规范：每处改动都带实证文档号（00256/01026/01398/01277/00856/01543/00167/02145/01529 等）与失败机制，符合本库「守卫改动必须留证」的既有风格。

## 前置条件（合并前必须满足）

| # | 条件 | 现状 | 处理 |
| --- | --- | --- | --- |
| 1 | `T-20261126-AFFIL-MAP.json` 的 `allowed_files` 为空 | 空数组 | 补 `metapy/front.py, metapy/common.py, test_affil_map.py, coordination/eval/`，否则 `merge_check.py` 必拒 |
| 2 | 分支落后 main 2 个提交（`1500216`/`2becf60`，NDL 清理 + 防复活闸门） | 未 rebase | rebase 到 main 后重跑 222 单测 + `affil_map_audit.py`，两者数字需保持不变 |
| 3 | 全库回刷脚本未入库（handoff 记 `%TEMP%\rerun_meta3.py`、`rerender3.py`） | 不可复现 | 至少把调用参数完整写入 handoff，或把脚本收进 `tools/`；1692 篇的回刷不应只存在于某台机器的临时目录 |

## 已知残留（不阻塞，handoff 已如实登记）

- E 类 6 篇里 5 篇为诊断误报（同一实验室多条机构串高度相似），实际映射正确。
- 真残留 1 篇：01634（会议摘要页，一个括号内 8 家机构），该页无结构化作者块。
- F 类 19 篇：地址续行、`同` 省略写法等超出当前判据。
- 00167「同放射線科」未展开为全称，语义正确但字面不完整。

## 结论

实现成立、证据可复现、语义方向正确（宁可留空也不给错值）。**Approve**，待 3 条前置条件满足后由人类决定是否合并。
