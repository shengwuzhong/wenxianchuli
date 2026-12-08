# T-20261208-VIEWER-REBUILD 交接单

- 执行人：deepseek（Integrator）
- 时间：2026-12-08 13:50–14:05
- 触发：用户反馈「compare.html 好多切出来的却没写出来」

## 一、结论：不是丢块，是页面过期

| 检查 | 结果 |
| --- | --- |
| HTML 块 div 数 vs `merged` 块数 | 2137 篇全部 1:1，**0 篇不一致** |
| 每列 vs `merged` 各渠道 | 例 `00004` 126/110/152 完全相等 |
| 块文本为空 | 546,086 块中 4.8%（多为图片/页眉类，非丢失） |
| **html 比 metadata 旧** | **1883 / 2143（87.9%）** |

原因：`viewer_compare.html` 只在 `viewer` 阶段重建，吃的是**构建当时**的 metadata；
字段级回刷（journal 100 篇、机构清洗 427 篇）和多次 metadata 重写都不会触发重建。

## 二、已执行

`rebuild_viewers.py` 对 1883 篇重跑 viewer 阶段（不碰 OCR、不改 metadata）：

- 结果：**1883 成功 / 0 失败 / 491 秒**；
- 重建后「html 早于 metadata」= **0**；
- 报告：`viewer_rebuild_report.json`。

## 三、用户给的例子（`76_11_76_2674`）

- metadata `references` = **18 条**，OCR 第 3 页「文 献」区编号 **1–18**，数量一致；
- 面板按页过滤：`refs = [r for r in meta.references if r.page == pno]`（viewer.py:2005）；
- **但 18 条全标 `page=4`，而文献实际印在第 3 页** → 在第 3 页看面板时「本页参考文献」是空的，
  到第 4 页才出现 18 条。这是「切出来了却看不到」的直接机制。

## 四、新发现：refs 页号偏差

抽查 101 篇有文献头的文档：**6 篇页号不符**（多为偏一页）：

```
00023_nisshoshi  文献头 p8  refs.page=9
00026_ieejpes    文献头 p7  refs.page=8
00167_endocrine  文献头 p4  refs.page=7
00549_ijerd      文献头 p5  refs.page=6
00574_jjpm       文献头 p7  refs.page=8
76_11_76_2674    文献头 p3  refs.page=4
```

`metapy/refs.py` 属 WorkBuddy；修复应在 refs 阶段（文献条目的 `page` 应取「文献头所在页」）。

## 五、另外两个非 bug 的观感

1. 对照页每条文献前的 `noquote` 是 **grammar 标签**（`viewer.py:1949` 渲染 `<span class="mftag">`），
   不是文本污染。
2. `(未抽出)` 表示该条 references 的 `title` 为空（本例 17/18 有 title），是抽取缺字段，
   不是页面没写。

## 六、建议下一步

1. 把「refs.page 应等于文献头所在页」作为 WorkBuddy 的修复任务（影响 6% 文档的面板可见性）；
2. 若要在修复前立刻缓解，可在 viewer 侧放宽为「本页 + 下一页的 refs（带页号标注）」，
   但这会掩盖真实页号错误，建议等 refs 修好。
3. 定期巡检：`html 早于 metadata` 计数应保持 0；每次字段回刷后重跑 viewer 或纳入回刷脚本。
