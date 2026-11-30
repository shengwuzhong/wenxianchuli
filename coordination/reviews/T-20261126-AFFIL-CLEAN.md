# Review — T-20261126-AFFIL-CLEAN（approve）

- 分支：`agent/workbuddy/T-20261126-BODY-GOLDEN` @ `4eedf94`（本任务提交 `bc972df`）
- 基线：`main` @ `2becf60`；`bc972df` 的 `Base: 74d4431`
- 结论：**Approve**（判据保守、零误杀证据、三处共用一份实现）

## 改动范围

| 文件 | 角色 |
| --- | --- |
| `metapy/common.py` | 判据唯一实现：`clean_affiliation_text` / `is_fake_affiliation` / `clean_affiliations`，写入 `__all__` |
| `metapy/front.py`（+3 行） | 抽取时清洗 → 重跑即干净 |
| `metapy/doc_quality.py`（+17 行） | 存量清洗，`affiliations` 与 `authors[].affiliation` 同步 |
| `viewer.py`（+40 行） | 展示层兜底：只改当次渲染副本，旧产物不重跑也能立刻看到干净值 |

## 三类脏值的处理

1. **LaTeX 上标前缀**（241 篇）：旧正则只认 `^{数字}`，`$ ^{*} $` / `$ ^{†} $` / `$ ^{A} $` 全漏。`_AFFIL_MARK_PREFIX` 循环剥两层，覆盖多级上标 `$ ^{1} $^{2} $`。
2. **投稿历程尾巴**（19 篇）：`_AFFIL_HISTORY_TAIL` 匹配 `(Received …)/accepted/revised` 到行尾。
3. **整条是摘要/正文/参考文献**（100 篇）：`is_fake_affiliation` 只认 4 类明显信号 —— 散文开头词（`あらまし`/`要旨`/`キーワード`/`[n]`）、`$` 计数 ≥4、`>120 字且含句号`、`>100 字且含英文句界`。

`clean_affiliations` 同时接受 `str` 与 `{value: …}` 两种形态 —— 这是必要的，因为 `metadata.json` 里 `affiliations` 与 `authors[].affiliation` 的形态并不统一。

## 我的独立验证

| 项 | 方法 | 结果 |
| --- | --- | --- |
| 误杀率 | 用分支代码的 `is_fake_affiliation` 跑 **rebase 前的 15 篇 golden**（33 条人工核对过的真实机构串） | **判假 0 条**，清洗改动 1 条（`00170` 尾分号，与提交自述一致） |
| 实现同源 | 检查三处调用点 | `front` / `doc_quality` / `viewer` 均 `from .common import clean_affiliations`，无各自复制正则 |
| 单测 | 隔离副本 `discover` | Ran 222 tests — OK (skipped 30) |
| 冻结/生成物 | `git diff --stat` | 未触碰 `metapy/m3.py`、`out/`、`unify.py`（`unify.py` 冻结例外未触发） |

> 说明：当前 `out/` 已被重跑洗过，3128 条 affiliations 里 0 条判假、0 条需清洗 —— 这既说明清洗已生效，也说明**无法用当前产物测召回**。误杀面只能用 golden 样本测，结果为零误杀。

## 残余风险

`>100 字且含英文句界` 与 `$ ≥4` 两条对「超长多机构并列串」理论上可能误判。当前 1785 篇语料未出现，但这是新语料（尤其英文/俄法文献）接入时需要盯的点。建议后续在 `doc_quality` 侧对「被判假且原文含 University/Institute 强机构词」的条目单独计数，便于监控。

## 结论

判据集中、形态兼容、零误杀、展示层兜底不写盘。**Approve**。
