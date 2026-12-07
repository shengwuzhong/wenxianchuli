# T-20261204-JP-OFFICIAL-FILL — P1 交付（作者/机构填空）

- owner: workbuddy
- 状态: **P1 已写盘；P3 页码已回滚（数据源不可靠）；P2 未做**
- 备份: `coordination/backups/T-20261204-JP-OFFICIAL-FILL/`，3840 篇 / 11520 文件 / 501MB，含 `MANIFEST.json`(sha256) + `RESTORE.md`
- 回滚: `python coordination/tasks/T-20261204-JP-OFFICIAL-FILL/backup_meta.py --restore`

---

## 一、做了什么

| 项 | 结果 |
|---|---|
| 候选池（作者空 ∪ 机构空，可拼 J-STAGE URL） | 1203 篇 |
| HTTP 成功 | 1203 / 1203（100%） |
| 归属通过 | 883 篇 |
| **实际写盘** | **802 篇** |
| 其中 补作者 | **399 篇 / 1218 人** |
| 其中 补机构 | **450 篇 / 670 单位** |
| 放弃（归属不可证） | 320 篇 |
| 降级（官方作者首页命中率 <50%，只留 sidecar） | 29 篇 |
| 写盘错误 / 白名单违例 | **0** |

写盘顺序：`metadata.json`（tmp + `os.replace`）→ `official_fill.json`（sidecar）→ `normalize_doc` 单篇 → `qc.clear_cache`。

---

## 二、P3 页码：已回滚，不要重做

**原因：J-STAGE 的 `citation_firstpage` 对相当一部分文献返回的不是页码，而是文章 ID。**

| 例 | 官方返回 | 原值 |
|---|---|---|
| 00084_jsis | `611_157-611_176` | `157-176` ✅ |
| 01242_jssst | `1_86-1_89` | `86-89` ✅ |
| 02340_pjsai | `3G4GS2i02` | `1-4` ✅ |
| 00845_grass | `Cover3` | — |
| 01507_jpssuppl | `OS-4` | — |

写过 pages 的 268 篇里 **91 篇属此类**（fill 33/105，replace 58/163）。gold 比对：10 篇命中 gold 的 replace 里 **0 篇正确**。

处置：`rollback_pages.py --apply` 已把 268 篇的 pages 从备份逐篇恢复（其余字段不动），复评确认页码回到基线（P 98.1 / R 98.5 / F1 98.3）。

**结论：页码字段不能靠 `citation_firstpage` 回填。** 若将来要做，必须先加格式闸门（`^\d+(-\d+)?$`）且只填空、不替换。

---

## 三、验收

| 项 | 结果 |
|---|---|
| golden | **15 / 15**（Python311） |
| unittest | 580 tests，**3 failures** —— 全部是 `test_qc_affil_absent` 3 例，因 **`qc.py` 有未提交重构**（`_affil_absent_by_source` 已改为读 `scan["text"]`，测试仍在传 `p0/p1`）。**与本卡无关**，见 `git diff --stat qc.py`（+445/−81） |
| compileall | 0 |
| 白名单断言 | 802 篇全部通过（除 authors/affiliations 外无由本脚本产生的差异） |
| 内容字段 | 121 篇有差异，全部来自 `normalize_doc`：57 篇题名修复（抽错→正确）、68 处 `confidence.source` 标记、3 篇 `document_type`。无一处是回填脚本所改 |
| sidecar | 802 篇全部有 `official_fill.json`，含 url / official 原值 / applied / anchor |

### 准确率（eval16，283 篇 gold）

| 字段 | 回填前 | 回填后 | 变化 |
|---|---|---|---|
| 作者 Recall | 82.8% | **93.0%** | **+10.2pp** |
| 作者 F1 | 90.2% | **96.0%** | +5.8pp |
| 作者值级 | 61.1% | **63.8%** | +2.7pp |
| 机构 Recall | 85.3% | **94.7%** | **+9.4pp** |
| 机构 F1 | 91.5% | **96.2%** | +4.7pp |
| 机构值级 | 41.4% | **43.7%** | +2.3pp |
| 页码 | 98.5 | 98.3 | 基本持平（FN 3→4） |
| 宏 P/R/F1 | 95.1 / 87.3 / 90.8 | 95.0 / **88.3** / **91.3** | P −0.1，R +1.0，F1 +0.5 |

值级只涨 2.3–2.7pp 而未达 72/55 目标，原因：gold 那 283 篇里「作者/机构为空」的篇本来就少，P1 只填空、不替换错值。要达到 72/55 需要 P2。

---

## 四、遗留

1. **P2（可疑值替换）未做** —— 作者含机构词/HTML 残片、机构含 `<td` 的篇仍是脏值。这也是值级只到 63.8/43.7 的主因。
2. **320 篇放弃**：243 篇真错配（URL 落到邻篇/合辑页）、67 篇非论文页（表紙/目次，题名本身无意义）、10 篇可通过"非首页命中"救回但收益太小。
3. **29 篇降级**：官方作者在首页命中率 <50%，只写了 sidecar，未写 metadata。
4. **机构粒度**：官方值比本地短的情况占 43%（`東北大学大学院工学研究科` → 官方仍给全称，但 `大学院生` 这类身份词会丢）。P1 只填空故未受影响；P2 必须加 0.8 倍长度保护。
5. **角色词闸门实测 0 命中**：`02544` 那种"本地 1 人 / 官方 8 人（企画者+司会者+…）"的篇不在 P1 范围（本地作者非空），属 P2 风险。

---

## 五、文件

| 文件 | 作用 |
|---|---|
| `fill_p1.py` | 正式回填（默认 dry-run，`--apply` 才写；含白名单断言、sidecar、normalize） |
| `backup_meta.py` | 写前备份 / `--verify` / `--restore` |
| `rollback_pages.py` | 回滚 pages 字段（本次已用） |
| `verify_p1.py` | 内容字段零差异校验 |
| `dryrun_p1.py` | 最初的 120 篇影响预估 |
| `p1_plan.json` | 最后一次运行的逐篇明细 |
| `apply_full.log` / `dryrun_full.log` | 原始日志 |

代码改动：**无**。未碰 `metapy/**`、`pipeline.py`、`qc.py`、`gui.py`、`channels*.json`。

---

## 六、下一步建议

1. 人工抽检 100 篇（分层：作者补入 / 机构补入 / 降级 / 放弃），重点看官方值是否有错；
2. 若抽检通过，再决定是否做 P2（替换脏值），P2 才可能把作者值级推到 72、机构推到 55；
3. `qc.py` 的 3 个测试失败需由 Integrator 修（测试要跟着 `_affil_absent_by_source` 的新签名改）。
