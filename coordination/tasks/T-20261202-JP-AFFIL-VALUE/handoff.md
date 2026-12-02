# T-20261202-JP-AFFIL-VALUE — 机构值级 36.0% → 37.3%（未达 55%，附上限证据）

## 结论（先说做不到）

| 指标 | 前 | 后 | 验收 |
|---|---|---|---|
| 机构 value-strict | 36.0%（82/228） | **37.3%（85/228）** | ≥55 ❌ |
| 机构 P | 98.3% | 98.3% | 降幅 ≤1pp ✅ |
| 机构 R | 85.7% | 85.7% | 降幅 ≤1pp ✅ |
| 作者 value-strict | 61.1% | 61.1% | 未动 ✅ |
| golden / unittest | 15/15 / 545 OK | 15/15 / 550 OK | ✅ |

**55% 不可达，且不是「没使劲」，是值级清洗这条路的天花板只有 46.9%**（见 §3）。
按工单要求：交分桶数字与上限证据，不改指标冲数；不删真机构换分。

## 1. 分桶（228 个 TP 逐条对比，回刷前后）

| 桶 | 前 | 后 | 判据 |
|---|---|---|---|
| ok | 82 | 85 | 折叠后多重集全等 |
| address（pred 带地址/邮编而 gold 没有） | 16 | 16 | `〒`/`123-4567` |
| merged（一条 pred 含 ≥2 条 gold） | 13 | 12 | 子串包含 |
| truncated（gold ⊂ pred，pred 多尾巴） | 41 | 37 | 子串包含 |
| writing（条数同、逐条不同） | 25 | 25 | 计数相等 |
| count（条数不同） | 51 | 53 | 44 篇 pred 更多 / 41 篇更少 |

复现：`python coordination/tasks/T-20261202-JP-AFFIL-VALUE/bucket_report.py`

## 2. 改了什么（`metapy/common.py`，不动召回）

1. `affil_unit_body()`：日文/韩文机构后面粘着的**同义英译**砍掉
   （`東京農工大学 Tokyo University of Agriculture and Technology` → `東京農工大学`，00141）；
   英文机构一律不动（00054 的金标本身就是英文整行）。
   同时剥「人名/职称 + 逗号」前缀（`Atsushi Yoshida, 南山大学国際教養学部` → `南山大学国際教養学部`，00461；
   `Professor, Tsukuba University of Technology` → `Tsukuba University of Technology`）。
2. `is_affil_noise()`：剔明显不是机构的条 —— 纯标点（`.`）、纯人名行
   （`Yusuke TAKAHASHI, Takashi NAKAZAWA`，00052）、`論文別刷請求先`、长正文句。
3. `clean_affiliations()` 接上这两步（提取与回刷共用同一套判断）。

**没做的（都是实测负收益或会删真数据）**：
- **不按「有没有机构词」剔条**：那样能到 38.6%，但会把 `CEAサクレー`、`レフライト`、`TOA`
  这些没有大学/センター后缀的真机构一起删掉 —— 拿真实数据换指标，不做。
- **不按作者名删条**：authors 侧本身被机构名污染（03092 的 authors 里有 `大日本印刷`/`岩谷産業`），
  按作者名删会把真机构删掉（已实测踩到并回退）。
- **不剥地址**：gold 里 36/497（7.2%）条自带 `〒`/邮编，剥地址净收益 +5/−5，等于零。
- **不按「最后一个机构头词截尾」**：−40 篇，金标普遍保留地址/英文。

## 3. 上限证据

对 146 篇失败逐篇做「删除可行性」判定：pred 的每条元素能否通过**只删尾巴**变成一条未被占用的 gold 元素，
且 gold 全部被覆盖。

- 可修 **25 篇**（17.1%）→ 天花板 **(82+25)/228 = 46.9%**；
- 其余 121 篇里，**102 篇**至少有一条 pred 元素既不等、也不以任何 gold 元素开头
  —— 即 pred **缺内容或取错了行**，不是「形态不对」。

三条旁证（都是同一批 228 篇上实测）：

| 做法 | 值级 |
|---|---|
| 存量 pred（基线） | 36.0% |
| 存量 + 本次清洗（回刷后） | 37.3% |
| **重跑 front 复算**（隔离目录，只跑首页抽取） | 19.5% |
| **重跑 front+normalize 全链** | 32.7% |
| 重跑全链且**不剥地址** | 30.0%（前 60 篇） |

即：重新抽取并不比存量好，改抽取政策（保留地址）也没变好 —— 差距不在「清洗」和「抽取」，
而在**取哪一行**（pred 常把作者行/单位行/英文行拼成一条，或只取了其中一半）以及
**金标口径本身不统一**（同一批金标里既有 `法政大学` 这种本体，也有整行带地址的写法，36/497 带 `〒`）。

结论：**55% 需要重做机构抽取的行选择（source-level）并复核金标口径**，不是值级归一能到的。
建议另开卡（见 §8）。

## 4. 回刷（AGENTS §5.1）

```bash
python coordination/tasks/T-20261202-JP-AFFIL-VALUE/backfill_affil.py            # dry-run
python coordination/tasks/T-20261202-JP-AFFIL-VALUE/backfill_affil.py --apply --csv .../affil_flush.csv
python coordination/tasks/T-20261202-JP-AFFIL-VALUE/backfill_affil.py --restore
```

- 规模：**163 篇**；`divergent`（凭空造串）/`leak`（越界字段）全 0；
  14 篇整份都是噪声 → 保留原表（清空会掉召回，8 篇实证 R 会掉 3pp）。
- 三条不变量逐篇断言：只改 `affiliations`/`fields.affiliations`/`generated`；新串必须是旧串的清洗结果；
  不许清空。
- 幂等：连跑两次 `--apply` 后 `would_write=0`（首版有 4 篇不收敛，已改成迭代到不动点）。
- 备份：`coordination/backups/T-20261202-JP-AFFIL-VALUE/` 326 文件 + MANIFEST + RESTORE。
- 写前确认无写者：`tasklist` 无 python/pythonw。

## 5. 20 篇人工抽检

`coordination/tasks/T-20261202-JP-AFFIL-VALUE/spotcheck20.md`
（每篇给被删/被截条目在首页原文里的出处行）

- 删除项分两类，都是对的：① 「人名 + 逗号」前缀被剥（`Ryohei Ogawa, Osaka University` → `Osaka University`）；
  ② 整条是噪声（作者名、`論文別刷請求先`、正文句）。
- 截断项：日文机构后面的同义英译（`高エネルギー加速器研究機構 KEK, High Energy Accelerator …` → `高エネルギー加速器研究機構`）。
- 抽检过程中抓到并修掉两处误伤：`Dental School, University of Padova` 被当人名前缀截掉（已加机构词护栏）；
  `株式会社 IHI フォイトペーパーテクノロジー` 被当英译截成 `株式会社`（已要求尾巴必须是纯拉丁）。

## 6. 回归

- `python golden.py run --ws main`：**15/15**。
- `python -m unittest discover -p "test_*.py"`：**550 OK / 33 skip**（新增 5 例 `AffilUnitBodyTest`；本次全绿，包括上次那条 runner 用例）。
- `metapy/common.py` 里 `clean_affiliations` 是全库共用（三国），改动经 golden + 全量单测覆盖；
  `unify.py`/`m3.py` 未动。

## 7. 改了什么文件

- `metapy/common.py`：新增 `_AFFIL_UNIT_HEAD`/`_AFFIL_NAME_ROW`/`_AFFIL_LABEL_ROW`/`_AFFIL_LEAD_PERSON`、
  `is_affil_noise`、`affil_unit_body`；`clean_affiliations` 接入。
- `coordination/tasks/T-20261202-JP-AFFIL-VALUE/`：分桶/模拟/回刷/抽检脚本与产物。
- `coordination/eval/eval16_report.{json,md}`：重算（机构栏变化，作者栏不变）。
- `coordination/backups/T-20261202-JP-AFFIL-VALUE/`：MANIFEST + RESTORE（`git add -f`）。

## 8. 建议（需人类裁决）

1. **另开 source-level 卡**：机构「取哪一行」——现在 pred 常把作者行、单位行、英文行拼成一条，
   或同一单位拆成多条。这条能解释 102/146 的失败，是唯一能到 55% 的路。
2. **金标口径复核**：同一批金标里「本体」与「整行（含 〒/英文）」混用（36/497 带地址）。
   建议定一条：**照原文该行记**或**只记单位本体**，否则任何抽取策略都会被另一半判错。
3. `authors` 侧被机构名污染（03092 `大日本印刷`/`岩谷産業`、00569 罗马字重复）——
   属 AUTHOR-VALUE 的召回/精化残留，可并入下一轮。
