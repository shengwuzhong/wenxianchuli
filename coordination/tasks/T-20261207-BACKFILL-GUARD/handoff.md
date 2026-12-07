# T-20261207-BACKFILL-GUARD 交接单

- 执行人：deepseek（Integrator）
- 时间：2026-12-07 10:58–11:20
- 目的：根治「字段回刷整份写回旧基底，把别的字段清成 null」的问题
  （2026-12-07 刊名调查的直接结论）

## 一、交付物

`coordination/backfill_guard.py`：

| API / 命令 | 作用 |
| --- | --- |
| `apply_field(doc, field, value, task, apply=False)` | 唯一推荐写入口：读当前文件 → 只改目标字段 → **断言其余字段零差异**（有差异抛 `FieldLeakError`，整篇放弃）→ A/B 备份 + AUDIT + MANIFEST 合并 + RESTORE |
| `apply_many(items, field, task)` | 批量；`items=[{"doc":…, "value":…}]` |
| `verify_manifest(task)` | 用 MANIFEST 里的 sha256 复核 B 快照 |
| `loss_audit()` | 只比 A/B 成对快照的字段丢失（历史备份多为仅 A，实际命中 0） |
| `timeline_audit()` | **按时间线**找「有值 → 空」转场，不要求成对，适合历史数据 |

CLI：

```powershell
python coordination/backfill_guard.py apply --doc 01700_xxx --field journal --value "…" --task T-…        # dry-run
python coordination/backfill_guard.py apply --from-json batch.json --field journal --task T-… --apply
python coordination/backfill_guard.py verify --task T-20261207-JP-JOURNAL-FILL
python coordination/backfill_guard.py timeline-audit --out-json report.json
```

安全：默认 dry-run；`_server.lock`/`RUN.lock`/`WRITER.lock` 存在时拒绝写入（`--allow-locked` 可绕过）。

测试：`test_backfill_guard.py` 7 例全绿（只改目标字段 / dry-run 不写 / unchanged / missing /
泄漏抛错 / MANIFEST 累积 / 丢失审计）。

## 二、时间线审计发现（历史数据）

`timeline-audit` 扫 3952 篇、4229 条「有值→空」转场，最集中的是：

| 转场 | 丢失字段（前几项） |
| --- | --- |
| `T-20261126-RERUN-META → T-20261126-AFFIL-MAP` | `keywords_auto`:567、`keywords_normalized`:567、`affiliations`:35 |
| `T-20261202-JP-KW-RECALL → T-20261202-JP-AFFIL-RECALL` | `keywords_auto`:139、`keywords_source`:139 |
| `T-20261203-JP-REFRESH → T-20261203-JP-REFRESH_post` | `keywords_lines`:48、`funding`:46、`citation_spans`:32、`software`:27、`affiliations`:20 |
| `T-20261203-JP-REFRESH_post → T-20261204-JP-OFFICIAL-FILL` | `quality_flags`:40、`affiliations`:5、`citation_spans`:5、`funding`:4 |

说明：这些是「同篇在不同任务快照间的转场」，**不等同于单任务归因**（中间可能还有别的写者），
但足以证明字段被反复清掉是普遍现象，不只是 journal。

## 三、采用方式（给后续任务）

```python
from coordination.backfill_guard import apply_field, apply_many

# 单篇
apply_field(doc, "journal", {"value": "地質学雑誌"}, "T-20261207-XXX", apply=True)

# 批量（读 JSON 清单）
apply_many([{"doc": d, "value": v} for d, v in pairs], "funding", "T-…", apply=True)
```

**禁止**再出现「读旧快照 → 改一个字段 → 整份 json.dump 回写」的写法。

## 四、遗留

1. 护栏只是「有纪律的写入口」，**不强制**；建议把「字段回刷必须走 backfill_guard」写进
   `AGENTS.md` §5.1（需人类确认后由 Integrator 修改）。
2. 历史字段丢失未回补：`keywords_auto` 等字段在部分文档上可能仍是空；本次只修了 journal（100 篇）。
3. 今天回刷的 100 篇 journal 已复核仍在（`01700`/`01273`/`2020.3` 均保留），全库空刊名 461/2034。
