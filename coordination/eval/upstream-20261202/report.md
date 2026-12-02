# 上游评估（2026-12-02）：`9ddc5cd`

- 上次评估点：`38231fa`（2026-12-01）
- 本次上游 HEAD：`9ddc5cd`（2026-12-02 09:13）
- 增量：**1 个提交**，41 文件、约 2200 行新增
- 方法：`git fetch` + `git archive` 取树 → 直接跑上游模块打本地真实产物 → 与本地结果/人工资标对比

---

## 结论（一句话）

**这一版是 layoutx 的「字段扩张 + 主链路切换」，但实测在日文语料上完全不可用（刊名 0/19、引文 0/8），不值得移植；可复用的是它的两个工程机制：适配信号池、以及标记文件式的灰度切换 + 旧结果留存。**

---

## 一、这个提交做了什么

| 类别 | 内容 |
| --- | --- |
| 新增抽取模块 | `layoutx/masthead.py`（刊头/页眉页脚/DOI/页码序列）、`references.py`（861 行）、`abstracts.py`（490 行）、`citations.py`（142 行）、`extended.py`（391 行，扩展字段汇总） |
| 新机制 | `adaptation_signals.py`（版面适配信号池，CLI `show/resolve`） |
| 架构切换 | `.layoutx-active` 标记文件决定主链路；存在即走 layoutx_live，否则走原链；原链保留在 `LEGACY_META_IDS`；首次发布把旧 metadata/audit 存进每篇 `_legacy_metadata/` |
| 测试 | 拆成 35 个用例文件共 179 例，与 test_layoutx.py 57 例零重名 |

---

## 二、实测：能不能用在日文上

### 2.1 刊名（本地最弱字段之一，人工金标 19 篇）

| 方案 | 命中 |
| --- | --- |
| 本地现有 `issue.py` | **9 / 19** |
| 上游 `masthead.extract_masthead` | **0 / 19** |

上游新增命中 0，丢失 9。原因：刊头语法（`_LATE_MAST`、`_DOI_YIV`、`_apply_journal_registry`）是围绕韩文版面和英文 DOI 行调的，日文页眉（`日緑工誌, J. Jpn. Soc. Reveget. Tech., 46(4)` 这类）不触发。

### 2.2 引文（本地 citation_spans 缺失 22.2%）

| 文档 | 本地 citation_spans | 上游 `citations.extract_citations` |
| --- | --- | --- |
| 00002 | 4 | **0** |
| 00004 | 22 | **0** |
| 00005 | 22 | **0** |
| 00006 | 49 | **0** |
| 00009 | 4 | **0** |
| 00010 | 8 | **0** |
| 00011 | 1 | **0** |
| 00014 | 9 | **0** |

**8/8 全为 0**。它依赖上游自己的参考文献区结构，本地语料上不成立。

### 2.3 依赖落差（若真要移植）

| 依赖 | 本地状态 |
| --- | --- |
| `metapy.issue` 的 `_CH_LINE_MAX` `_DOI_YIV` `_FN_ENTRY_HEAD` `_LATE_MAST` `_apply_doi_series` `_apply_journal_registry` | **缺 6 个** |
| `metapy.common.read_unified` / `channel_lines` | **缺 2 个** |
| `metapy.langid`（上游新增，且不含 ja） | **无** |
| 数据源 `unified/page_*.json` + `merged.json` | ✅ 结构一致 |

即：移植需要先补 9 个函数 + 语言判定适配，约 1–2 天，然后仍然只能在韩文上见效。

---

## 三、值得复用的（按性价比）

### P1：适配信号池（`adaptation_signals.py`，语言无关）

做法：每次重跑后，把「可疑结构」写成工作区级 `layout_adaptation_signals.json`；信号下次不再出现即自动核销；支持 `show` / `resolve`；带相似特征聚合，便于直接拿去问 LLM。

**对本地直接有用**：目前机构字段精确率 38%，但我们没有系统化的「哪些文档、哪种形态在失败」的台账。用同一套思路可以把失败样本沉淀成可核销的信号池，而不是散落在临时脚本里。
**代价**：约半天，纯旁路，不影响抽取。

### P2：标记文件灰度切换 + 旧结果留存

`.layoutx-active` 决定走新链还是原链；切换首跑把旧 metadata/audit 存进 `_legacy_metadata/`，随归档一起走，回滚只需删标记。

**对本地有用**：本地任何抽取器替换（例如将来重写机构解析）都可以照这个模式做灰度——单篇级回滚，不用整库回刷。
**代价**：低，属于流程约定 + 少量代码。

### P3：测试拆分实践

179 个用例拆成 35 个按任务命名的文件（`test_layoutx_t01…t30`），与主测试文件零重名。本地 `test_pipeline.py` 有 3000+ 行，可借鉴拆分方式。

### 不推荐

- `masthead.py` / `references.py` / `abstracts.py` / `citations.py` / `extended.py`：**实测日文无效**，见 §2。
- `signature.py` 的 12 个 parser：上一轮已实测，字符类绑定 `[가-힣]`。
- 直接切换 layoutx 主链路：本地连 layoutx 都未接入。

---

## 四、建议

1. **不移植**本提交的字段抽取模块（有实测反证）。
2. **借 P1 信号池**：把机构字段的失败样本（本地已知：51.3% 纯拉丁重复、18.6% 带地址、11.5% 带会员标记）沉淀成信号池，作为下一步机构清洗的输入。
3. **借 P2 灰度模式**：机构清洗上线时用标记文件控制，新旧结果并存，单篇回滚。

---

## 五、复现

```powershell
$git = $env:GIT_EXE
& $git -C 'D:\处理工具\2\multidoc-ocr-compare-main' fetch upstream --prune
& $git -C 'D:\处理工具\2\multidoc-ocr-compare-main' log upstream/main --oneline -5
```

上游快照：`D:\处理工具\2\_tmp_upstream_20261202\tree\`（`git archive` 导出，字节校验通过）。
实测脚本：`D:\处理工具\2\_tmp_jatokenize_20261130\cmp\gold_mast.py`、`cites.py`。
