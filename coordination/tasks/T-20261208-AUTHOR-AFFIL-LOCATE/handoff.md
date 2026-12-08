# T-20261208-AUTHOR-AFFIL-LOCATE 交付说明

## 结论：6 类错因分别改 `metapy/front.py` 的哪一段

| 错因 | 篇数 | 应改函数（行号） | 具体缺口 |
|---|---|---|---|
| **漏切** | 23（作者 16 / 机构 7） | `_parse_author_line`（403）日文分支切分式；`_push_affil_line`（819）/`_affil_nomarker`（677）；`front_doc`（569）作者块合并 | 日文行 `re.split` **不含空格**；CJK→ASCII 无边界；机构只取首条、「同」不展开 |
| **粘连截断** | 10（全机构） | `_clean_affil_text`（764）、`_strip_trailing_author`（931） | 未剥 `The authors are with ` / `Member: ` / `a.` `*1` 序号 / `Member,` 英文对照 |
| **机构串含职称** | 6（全机构） | `_clean_affil_text`（764） | 缺职称/学位词表：主任研究員・助教授・准教授・教頭・AUA Secretary・修士/博士 |
| **英文名顺序** | 6（作者 3 / 机构 3） | `front_doc`（569）取值段（约 L1051–L1132）与 `_affil_*` 调用点 | 同块内日英双写时没固定「日文优先」，取了英文行 |
| **上标残留** | 1（机构） | `_clean_affil_text`（764）/ `_clean_marker`（114） | 机构行尾 `1)` `2)` 未剥 |
| **其它** | 5（全作者） | `_clean_author_name`（121）+ 下游 | 异体字 2 条（槇/槙、栄/荣）；模型外 3 条（多出、下游丢名） |

## 三条有实测支撑的判断

1. **「空格分隔」是漏切的最大单一原因**（作者 16 条里 10 条）。实测 `_parse_author_line`：
   - `'吉田 敦 福安 直樹 門田 暁人'` → 1 名
   - `'佐藤 俊樹 間宮 暖子 小池 英樹 福地 健太郎'` → 1 名
   - `'油井 健史 大嶋健三郎 洲崎 春海'` → 1 名
   - `'羽田野 健，菊池 拓男Takeshi Hadano and Takuo Kikuchi'` → `['羽田野 健', '菊池 拓男Takeshi Hadano and Takuo Kikuchi']`

   日文分支的切分式只认 `上标占位符 / ·•․ / ， / ' , '`，空格不在里面（英文分支有 `\s+and\s+`，日文分支没有）。

2. **`_clean_affil_text` 的剥离清单已覆盖地址/会員词/邮箱，但漏了「职称」和「固定前缀」**：
   00032 `主任研究員工学修士。`、00809 `京都大学助教授;`、00873 `AUA Secretary /`、
   00473 `The authors are with `、01282 `** Member: `、00817 `a. ` —— 这些都是可在该函数里加词表/前缀解决的。

3. **00133 我先判错了，已改**：最初按「上标夹在两名之间」记为上标残留；实测
   `_parse_author_line` 与 `filter_author_entries` 都能产出 6 名（`西澤かな枝 markers=['1']` 在列），
   但产物 `authors` 只有 5 名且 `三島 章 markers=['2']` —— 说明丢名在 `front_doc` 的
   作者去重/罗马字对齐段（L1051–L1082），**不是切分问题**。该条已从「上标残留」改到「其它」。

## 交付物

`coordination/eval/tasks_inputs/author_affil_rule_targets.csv`（原地填，51 行 × 13 列）
新增/填充列：

- `block_uid`：一律为该篇 `unified/page_*.json` 里真实存在的块 id
- `page`：1-based 页码
- `offending`：**块原文里的子串**（不是我的转写），直接看出坏在哪
- `cause`：上表六类之一
- `note`：现象 + 为什么

原始输入备份在 `coordination/tasks/T-20261208-AUTHOR-AFFIL-LOCATE/author_affil_rule_targets_orig.csv`。

## 校验方式（脚本硬断言，不过就停机）

`annotate.py` 写盘前对 51 行逐条断言三件事，全部通过才写：

1. `block_uid` 在该篇 unified 里存在；
2. 该块所在页码与填的 `page` 一致；
3. `offending` fold 后是该块 `main_text` 的子串。

```bash
python coordination/tasks/T-20261208-AUTHOR-AFFIL-LOCATE/annotate.py   # 重跑 + 校验
python coordination/tasks/T-20261208-AUTHOR-AFFIL-LOCATE/probe.py      # 重出候选块 review.txt
```

## 未做

- 没改 `metapy/front.py`（任务卡禁止，Integrator 改）
- 没验证「按建议改完能救回多少条」——那要改代码+重跑，属于下一张卡
- 「多出」里 3 条（00054/00461/01597）本质是同一处：作者段没在机构行/正文前截断，
  与「粘连截断」同源，只是表现成多出，建议一起修 `_strip_trailing_author` 的对称逻辑
