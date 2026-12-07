# T-20261206-WB-MINERU-PENDING · handoff

- owner: workbuddy
- 状态: **已实施，待 review**
- 触发：2026-12-06 19:27 人类要求「停掉 GUI，并且检查问题所在」→ 定位到 mineru 无限 pending 导致每篇 acquire 烧 2600-3600s

## 事故经过（实测证据）

| 时间 | 事件 |
|---|---|
| 12-05 20:00 起 | dots 服务端返回 **HTTP 500**（`/config` 亦 500，curl 同，size=0） |
| 12-06 15:31 起 | mineru 批次长时间停在 **`pending`**（上传成功但未开始解析） |
| 12-06 14 时起 | CC 区产量从 80 篇/小时掉到 **4-5 篇/小时** |

关键对照证据：同一 PDF `05718_jacsurg_19_3_19_KJ00004027188`（3.6KB，本身有效）

- 12-05 11:21 跑过：`channels={mineru:true,dots:true,paddle:true}`，**21 秒**完成
- 12-06 19:29 复测：mineru 申请 URL **1.4s 成功、code=0、token 有效**；上传后 `pending` **111 秒不动**

→ 排除文件问题、token 问题、本机 TLS 问题（python 与 curl 结果一致），**判定为平台侧排队拥堵**。

## 根因

`fetch_mineru_api` 轮询只认四个状态：

```python
running / waiting-file / done / failed
```

**`pending` 不在任何分支**，因此只能一路空转到 `queue_cap`（本机配置 1200s）。
4 路并发下，每篇白烧 20 分钟，直接把产量压到 1/16。

## 改了什么（只动 `pipeline_io.fetch_mineru_api`，一处）

1. **新增 pending 独立计时**：`pending_timeout`（默认 180s），超时抛
   `RuntimeError("mineru 长期排队(pending>180s 仍未开始解析): 平台拥堵, 快速失败(降并发/稍后重试)")`
2. **pending 日志降频**：30s 一条（原每 6s 一条，长排队会把输出淹掉），并显示「已排队 Ns」
3. 其他状态（running/waiting-file/done/failed）行为**完全不变**；`queue_cap` 默认值保持 7200 不变

未改动：`channels.json` / `channels.local.json`（新项走 `.get()` 默认值，配置里可不写）。

## 实测效果

```
20:08:13 上传
20:08:21 pending 6s
20:09:35 pending 66s
20:11:57 pending 180s
→ RuntimeError，总耗时 233.4s
```

**修复前 1200s 才放弃，修复后 233s，快 5 倍**。日志确认降频生效（30s 一条）。

## 回归

| 项 | 结果 |
|---|---|
| `test_mineru_pending`（新增 7 例） | **7/7 OK** |
| `test_nowindow`（静态闸扫全仓 subprocess） | **7/7 OK** |
| `golden run --ws main` | **15/15 全部通过**（59s） |
| 全量 `unittest discover` | **587 tests / 3 failures** |
| 3 个失败 | 全部 `test_qc_affil_absent`，因 `qc.py` 有**他人未提交的重构**（`_affil_absent_by_source` 改读 `scan["text"]`），与本卡无关；本卡改动前即为 3 个 |
| `compileall` | 0 错误 |

## 遗留（不在本卡范围）

1. **dots 仍是 500**，只能等平台恢复，代码侧无法修。
2. **mineru 20:11 复测仍 pending**，平台尚未恢复。
3. CC 区剩 **134 篇**未跑 + **56 篇单路**需重跑 + **1087 篇缺 dots** 需补一路。
   等两个服务恢复后再动，建议并发从 4 降到 2。
4. 已清理 4 个残留 `.run.lock`（07054–07057，进程已死）。

## 复现方式

```bash
python -m unittest test_mineru_pending -v
```
