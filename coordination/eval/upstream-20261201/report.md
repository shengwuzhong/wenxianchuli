# 上游仓库评估：KieranFinn/multidoc-ocr-compare

- 评估时间：2026-12-01 10:25–10:50（Asia/Shanghai）
- 上游：`https://github.com/KieranFinn/multidoc-ocr-compare`，`main` @ `38231fa`
- 本地：`main` @ `072f47f`（评估时点）
- 分叉点：`eaa19a6`；**本地领先 415 个提交，上游领先 68 个**
- 取用方式：`git fetch upstream` + `git archive upstream/main`（逐字节校验通过），未改动本地工作区

---

## 结论（一句话）

**有可复用的，但复用的是「方法与架构」，不是代码。上游这 68 个提交几乎全部为韩文语料服务；本地痛点（日文机构字段 P 38%）拿不到现成规则，只能借它的弃权/证据/逐规则 A/B 机制。**

---

## 一、上游这次到底加了什么

本地完全没有的文件 **72 个**，构成：

| 类别 | 内容 | 对本地价值 |
| --- | --- | --- |
| **layoutx/**（31 个） | 版面画像 → 署名形态分派 → 12 个 parser → 证据 + 弃权 | **高**（架构），低（规则） |
| `metapy/journals.py` | 期刊族登记表（版本/签名/已知缺口） | 中（数据模型） |
| `metapy/langid.py` | 语种识别 ko/zh/ru/pt/fr/en | 低（**不含 ja**） |
| `docs/RULES.md`、`docs/REVIEW*.md` | 上游自家约定与评审记录 | 低（本地已有 AGENTS） |
| `golden/KCI11_17/*` | 826 篇韩文金标 | 低（语料不同） |
| `bench_docs.csv/.sql`、`source_targets.json`、`odps_cmp.py` | 韩文基准与上传设施 | 低 |

### layoutx 是什么

不是"又一个抽取器"，而是**把署名抽取拆成四层**：

1. **画像（profile.py / fingerprint.py）**：从首页版面算确定性特征，得到 `fingerprint_key`，路由到 C01–C08 模板；
2. **分派（signature.dispatch）**：按文本形态（竖线 / 括号 / 星标 / 逐字分写 / 纯韩文…）选 parser，画像只影响优先级、不替代证据；
3. **12 个 parser（signature.py）**：每个带 `RULE` 登记（适用画像 / 证据来源 / 引入原因），支持 `--disable-signature-rules <id>` 单条 A/B；
4. **弃权（abstain）**：字段级 abstain + 原因，可回溯原文框坐标与渠道文本。

### 上游自报的效果（附其自述的限制）

| 指标 | 数字 |
| --- | --- |
| 953 篇韩文，机构字段 | same 622 / new_better 298 / new_worse 0 / unresolved 33 |
| 作者定向回归集（19 篇有效正例） | 召回 100% |

**必须同时引用它的自我否定**（`GENERALIZATION_REPORT.md` 第 1 节）：

- 报告**撤回**了 v10「双库零退化、剩余空作者均为原文无值」的结论，认定为旧版判据掩盖；
- 1124 / KCI11_17 两库**已被多轮调参，不是独立留出集**；
- **没有负样本真值，精确率/误抽率未验**；
- 模板覆盖在 KCI 上只有 20/826，作者自己定性为「已知体例补丁，不构成泛化证据」。

---

## 二、实测：这些规则能不能用在日文上

直接把 `layoutx/signature.py` 的 `dispatch()` 拿来跑本地已知署名形态：

| 输入 | 结果 |
| --- | --- |
| `森 悠一郎(Yuichiro MORI)`（日文） | **None** |
| `山田 太郎†`（日文） | **None** |
| `洪永植(홍영식)`（汉字+韩文） | **None** |
| `김진경(Kim Jin-Kyoung)` | `org_paren` |
| `이용호 국회방송` | `name_space_org` |
| `곽령(郭玲) ^{••}` | `org_paren` |
| `Morris, Robert, and Smith, John` | `roman_star` |

原因在代码里：所有分派正则与 parser 的字符类都是 `[가-힣]`（韩文音节）。**日文假名/汉字署名一律落空。**

---

## 三、可复用的点（按性价比排序）

### P1（强烈建议）：弃权 + 逐规则关闭 + 覆盖率审计 *机制*

本地目前最大的评测盲区是「抽到的对不对」——上一轮体检显示机构精确率 38%，但我们**没有任何负样本真值**，也没有单条规则的 A/B 手段。上游这套恰好补这个洞：

- `RULES` 表（每条规则：适用画像 / 证据来源 / 引入原因）
- `--disable-signature-rules <id>` 做单条 A/B
- `coverage_audit.py` 按定向回归集算覆盖率，而不是拿全库平均糊过去
- 字段级 `abstain` + 原因，避免"抽错"和"没抽"混为一谈

**收益**：让任何抽取改动都能回答「哪条规则、退化了多少、在哪几篇」。**代价**：机制代码可读性移植 ~1–2 天。**风险**：低（纯旁路，不改主流程）。

### P2（建议）：署名「形态分派」架构，替换本地单体解析

本地 `metapy/front.py` 775 行、13 个函数，作者/机构解析是一个大函数 `_parse_author_line`。上游把它拆成「形态识别 → 分派 → 独立 parser」。日文形态（`森 悠一郎(Yuichiro MORI)`、`山田 太郎†`、`林 誠（名古屋大学)`）本地已有测试，正好可以按这个骨架重构成 5–8 个独立 parser。

**收益**：直接对准 P0——本地机构 51.3% 是纯拉丁重复、18.6% 带地址、11.5% 带会员标记，这些都是**可枚举的形态问题**，分派式写法能逐条治。**代价**：重构 `front.py`（WorkBuddy owner 范围，需开 task 协调），2–4 天。**风险**：中，需 `52_230725`/`40_10569` 抽检。

### P3（可选）：期刊族登记表的数据模型

上游把「每一族期刊的版式签名 / 由哪条路径负责 / 已知缺口」登记成显式数据（不执行抽取，只登记事实）。本地期刊准确率只有 47–53%，规则散落在 `issue.py` 各处，难追踪退化。

**建议**：借它的**模型**（族 id / 简称 / DOI 前缀 / 版式签名 / 已知缺口），数据本地重建（上游表里**没有任何日文期刊**）。

### P4（反过来看）：上游刚删掉了联网回填（webfill）

上游最新提交 `38231fa` 是「**移除联网回填(webfill)链路** + 工作台全库扫描提速 + layoutx 接入阶段」。本地仍在做 webfill（`coordination/eval/webfill_jp_probe.*`）。这不能直接照搬，但值得记录为一次**独立决策的反向证据**：上游经过一轮后认为该链路不值得保留。

---

## 四、明确不建议复用

| 项 | 原因 |
| --- | --- |
| 直接合并 `metapy/front.py`、`issue.py`、`refs.py` | 本地领先 415 提交、含大量日文修复；上游 front 与本地**同名函数但不同实现**（本地 775 行 vs 上游 1221+ 行），覆盖即回退 |
| `metapy/langid.py` | 只覆盖 ko/zh/ru/pt/fr/en，**无 ja**；本地已有日文判定 |
| `golden/KCI11_17/*` | 826 篇韩文金标，与本地语料不同 |
| `bench_docs*`、`source_targets.json`、`odps_cmp.py` | 韩文基准与 ODPS 上传设施，本地不适用 |
| layoutx 的 12 个 parser 本体 | 字符类绑定韩文音节，日文实测全部落空（见 §二） |

---

## 五、建议的下一步

1. **本周**：把 P1 的机制（`RULES` 登记 + 单规则开关 + 覆盖率审计 + 弃权字段）以最小实现移植到本地评测链，先用现有 `coordination/eval/ja_blind30_gold.json`（30 篇已人工核对）跑通。
2. **下周**：按 P2 拆分 `front.py` 的机构解析，先只做「噪声清洗」这一批形态（拉丁重复、地址、会员标记、作者行粘连），每类一个独立规则 + 一条 A/B 开关。
3. **配套**：`coordination/eval/blind120_gold_template.json` 已存在但字段多为 `null`，建议补 30–50 篇人工标注，作为 P2 验收的负样本来源（当前完全没有负样本，这是精确率无法提升的根本原因）。

---

## 六、复现

```powershell
$git = $env:GIT_EXE
& $git -C 'D:\处理工具\2\multidoc-ocr-compare-main' fetch upstream --prune
& $git -C 'D:\处理工具\2\multidoc-ocr-compare-main' log upstream/main --oneline -12
& $git -C 'D:\处理工具\2\multidoc-ocr-compare-main' diff --stat main...upstream/main
```

上游完整快照（字节级校验）在 `D:\处理工具\2\_tmp_jatokenize_20261130\upstream\tree\`。
