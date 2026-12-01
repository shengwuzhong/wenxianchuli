# T-20261201-JP-METRICS-FIX 交付说明（handoff）

- 任务：`T-20261201-JP-METRICS-FIX`（P2，工单 §6，`REWORK-20261201-JP-FIX.md`）
- 分支：`agent/workbuddy/T-20261130-JP-FIX` ｜ 执行：WorkBuddy ｜ 提交对象：deepseek
- 改动文件：`coordination/eval/jp_metrics_snapshot.py`、`test_jp_metrics.py`（+ 本目录 handoff + 审计台账）
- 未写 `out/`，本轮**不需要备份**

> 工单 §6 的 `allowed_files` 只列了两个代码文件，没列 `coordination/tasks/T-20261201-JP-METRICS-FIX/`。
> 前五项任务都带任务目录（脚本 + handoff + 运行台账），本项只有 handoff，仍放在同一位置以保持结构一致；
> 若合并闸门按白名单卡这一条，请把这个目录并入集成任务的并集白名单。

---

## 1. 三项整改逐条

| 工单要求 | 做法 | 结果 |
|---|---|---|
| `pages_year_span` 排除「原文可证为页码」，口径与 `JP-PAGES-2` 一致 | 新增 `pages_provable()`，与 `verify_pages.provable()` **同一套两条证据**：① 目录名末段首页码 == `audit.issue.pages_derived.first`；② `support ≥ 2`（≥2 页对同一 offset 同票）。指标里同时给 `docs`（原始）/ `source_proven`（可证）/ `docs_net`（扣减后） | 当前语料：原始 **6 → 可证 6 → 净 0** |
| `journal_residue` 改名或补全库口径 | 两件都做：块内键改名 `journal_residue_in_bug_block`（+ `_tail`），另加独立 `journal_vol_residue` 跑全库 | 块内 0/4（保留原义）；**全库 92 篇（任意位置）/ 65 篇（行尾）** |
| 回归断言改「相对基线 + 绝对上限」双判 | 模块级 `GUARD`（abs / base / k）+ 纯函数 `guard_fail(name, rate)`；测试改调它 | 回退到 9.48% **必红**（有单测直接验证） |

---

## 2. `pages_year_span` 的扣减规则与工单预期的「20 篇」

```
指标定义:
  docs       = pages 形如 `YYYY-YYYY` 的篇数（原口径，未扣减）
  source_proven = 上述之中经 pages_provable() 判定为「原文可证真页码」的篇数
  docs_net   = docs - source_proven      ← 新口径, 防退化断言用这个
```

**工单写「新口径应为 20 篇」是在 `PAGES-2` 动手之前的语料上算的**。我用主工作区备份把 334 篇的 `pages` 还原成 PAGES-2 之前的值，同一套代码数了两遍，正好复现 20：

| 语料状态 | docs（原始） | source_proven | docs_net |
|---|---|---|---|
| PAGES-2 之前（由备份还原 `coordination/backups/T-20261201-JP-PAGES-2/`） | **24** | 4 | **20** ← 工单预期 |
| 当前（PAGES-2 回填之后） | 6 | 6 | **0** |

- 之前 24 = 工单点名的 24 篇（4 真页码 + 20 假区间/年号）；扣掉 4 篇可证 → **20**，与工单逐位一致。
- 之后只剩 6 篇，且 6 篇全部可证（`00485` / `02355` / `30_11` / `00267` / `00715` / `00927`），净 0 —— 这正是工单说的「否则 `JP-PAGES-2` 的 0 不可达」。

---

## 3. 断言：从「一个宽上限」改成「双判」

```python
GUARD = {
    "volume_is_issue":      {"abs": 0.020, "base": 0.0029, "k": 3.0},  # 修复前 0.0948
    "pages_year_span":      {"abs": 0.010, "base": 0.0,    "k": 3.0},  # 净口径, 现在是 0
    "cite_foot_both_empty": {"abs": 0.460, "base": 0.4271, "k": 1.05}, # 修复前 0.4744
}
```

- **绝对上限**：硬顶，回退必红。`volume_is_issue` 旧阈值是 `≤ 0.15`，比修复前的 9.48% 还宽 1.6 倍 —— 现在 `≤ 0.02`。
- **相对上限**：`base × k`，抓「没到大红但不该有的漂移」。`volume_is_issue` 的 0.012 低于绝对上限但超过 0.0087，只有相对判据能抓住（有单测钉住这个差别）。
- `pages_year_span` 净值为 0 时相对判据无意义，只有绝对上限 0.01 生效；另在语料侧加了一条「原始篇数 ≤ 30」的绝对计数闸，防止有人放宽 `pages_provable()` 把真缺陷洗成扣减项。

单测（`GuardTest`）：

| 输入 | 期望 |
|---|---|
| `volume_is_issue = 0.0948`（修复前基线） | **红**（绝对上限） |
| `volume_is_issue = 0.0029`（当前） | 绿 |
| `volume_is_issue = 0.012` | **红**（只触发相对上限） |
| `cite_foot_both_empty = 0.4744`（修复前） | **红** |
| `cite_foot_both_empty = 0.4271`（当前） | 绿 |
| `pages_year_span = 0.0` / `0.02` | 绿 / 红 |

---

## 4. 数字（同一脚本、同一分母 n=1990）

| 指标 | 整改前口径 | 整改后口径 |
|---|---|---|
| pages 年份区间 | 24（PAGES-2 前）/ 6（后） | 原始 6 / 可证 6 / **净 0** |
| journal 残留 `N巻` | 块内 0/4（易被误读为全库 0） | 块内 0/4 **+ 全库 92 篇（行尾 65 篇）** |
| 把期当卷 | 4/1392 = 0.29%，阈值 0.15 拦不住回退 | 0.29%，双判（abs 0.02 / rel 0.0087） |

> 全库行尾 65 篇与评审记录里的「实测仍有 65 篇」逐位一致，可作为口径正确的交叉验证。

---

## 5. 闸门

| 闸门 | 结果 |
|---|---|
| `golden.py run --ws main` | ✓15 ≠0 ✗0（4.7s） |
| `unittest discover -p "test_*.py"` | `Ran 423 tests · OK (skipped=33)`（其中 `test_jp_metrics` 36 例） |
| `compileall -q metapy *.py` | exit=0 |

回归闸门**没有写 `out/`**：`golden run` 会重写 15 篇样本 metadata（脚本自带 `_metadata_pre_golden.json` 备份），与本次整改无关，已在审计台账登记。

**回滚命令已实测**：`git checkout 2b56d26 -- coordination/eval/jp_metrics_snapshot.py test_jp_metrics.py`（`2b56d26` = 本任务开工前的 HEAD）执行一次，两个文件确实回到整改前状态（`GUARD` / `pages_provable` / `GuardTest` 全消失）；随后重新应用同一改动，重做后三闸门与全部数字与首次逐位一致。

---

## 6. 复现

```bash
PY="C:/Users/zj/AppData/Local/Programs/Python/Python311/python.exe"
cd D:/处理工具/2/multidoc-ocr-compare-main/.worktrees/workbuddy

"$PY" coordination/eval/jp_metrics_snapshot.py            # 打印 16 类 + 12 项 bug
"$PY" coordination/eval/jp_metrics_snapshot.py --json /tmp/m.json --label after-metrics-fix
"$PY" -m unittest test_jp_metrics -v                      # 36 例, 含 GuardTest 红/绿
"$PY" golden.py run --ws main
"$PY" -m unittest discover -p "test_*.py"
```
