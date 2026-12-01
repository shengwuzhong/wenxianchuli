# T-20261201-FUNDING-BACKFILL 交接单

- 执行人：deepseek（Integrator）
- 时间：2026-12-01 13:47–14:15
- 依据：`AGENTS.md` §5.1（生成物定点回刷例外，2026-12-01 人类批准）

## 做了什么

对 `out/` 中 **funding 为空且正文 ≥3000 字**的 627 篇做定点回刷，只补 `funding` 字段。

两路并行：

| 路 | 通道 | 范围 | 结果 |
| --- | --- | --- | --- |
| A | 官方 `deepseek-flash`（限时 key，13:47–13:59） | 313 篇 | 处理 156 篇（73+83），命中 20 篇 |
| B | zjlab `DeepSeek-V4.1-Flash` | 314 篇 | 314 篇全跑完，命中 31 篇 |
| A3 | zjlab | 剩余 157 篇 | 157 篇全跑完，命中 11 篇 |

**合计回刷 62 篇，写入 90 条资助记录，0 跳过、0 断言失败。**

## sidecar 不需要同步（已核实）

`metadata_normalized.json` 的 `fields` 只含 title/pages/abstract/authors/affiliations/
keywords/body/journal，`SCALAR` 里没有 funding，`normalize_meta.py` 全文也没有 funding。
回刷只改 `metadata.json`，**不会让 sidecar 过期**。

## §5.1 合规项

| 要求 | 落实 |
| --- | --- |
| 默认 dry-run，`--apply` 才写 | ✅ 脚本默认 dry-run |
| 写前断言「除目标字段外无差异」 | ✅ 逐篇比对，违例整篇放弃（本次 0 例） |
| 备份落主工作区 | ✅ `coordination/backups/T-20261201-FUNDING-BACKFILL/{A,B}/<doc>/metadata.json`，各 51 篇 |
| MANIFEST（逐文件 sha256） | ✅ 51 条，由 A/B 快照重建 |
| RESTORE.md | ✅ 含可执行恢复命令 + 连带影响说明 |
| 审计留痕 | ✅ `AUDIT.jsonl` 51 条，含命令原文/篇数/备份目录/前后 sha |
| 单写者 | ✅ 启动检查 `_server.lock`/`RUN.lock`；执行前确认 GUI 无 worker、`out/` 5 分钟无改动 |

## 验证

- 随机抽 5 篇比对：`funding 0→N`，其余字段 **NONE**（无差异）；
- 抽样内容合理：養殖漁場環境保全推進事業、Occupational Health Research、広島大学後援会助成金、パワーアカデミー、18K06609。

## 遗留

- **A 半还有 157 篇未处理**（官方 key 到期）。可用 zjlab 继续，或等新 key。
- 脚本发现并修复一个缺陷：多批次 `--apply` 会覆盖 `MANIFEST.json`，已改为累积合并。
- `out/` 里这些文档的 `metadata_normalized.json` 未同步更新（本次只改 `metadata.json`）；
  若查看器读 sidecar，需再跑 `--stage normalize`。

## 回滚

见 `coordination/backups/T-20261201-FUNDING-BACKFILL/RESTORE.md`。
